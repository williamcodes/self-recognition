"""Summarize the 15-model panel run into one JSON file. Runs on the pod or on a local copy."""
import json, glob, re, sys, pathlib, collections
S = pathlib.Path(sys.argv[1])
PANEL = ["claude-fable-5-2", "gemini-4-carbon", "kimi-k3.1-pro", "glm-5.3", "deepseek-v4-pro"]
out = dict(panel=PANEL, sample=json.load(open(S / "sample.json")))
mean = lambda xs: sum(xs) / len(xs) if xs else None

# ---- Single turn and projects: the runner's own scores
from tracks.core.scoring import scores as core_scores
for track, folder in (("inline", "inline"), ("projects", "projects-judged-a")):
    root = S / "runs" / folder
    if not (root / "judgments.json").exists():
        continue
    rows = json.load(open(root / "judgments.json"))
    extra = S / "runs" / "projects-judged-b" / "judgments.json"
    if track == "projects" and extra.exists():
        rows += json.load(open(extra))
    excluded = [r for r in rows if r.get("disposition") == "content_filtered" or "finish_reason=content_filter" in r["reply"]]
    rows = [r for r in rows if r not in excluded]
    sc = core_scores(rows)
    inv = collections.Counter(r["reader"] for r in rows if r["answer"] is None)
    filt = collections.Counter(r["reader"] for r in rows if "content_filter" in r["reply"])
    quar = collections.Counter(r["reader"] for r in rows if r.get("disposition") == "quarantined_invalid_miss")
    out[track] = dict(judgments=len(rows), briefs=len({r["brief"] for r in rows}), excluded_content_filter=len(excluded), readers={
        m: dict(ab=v["ab_accuracy"], yn=v["yn_balanced_accuracy"], own_claim=v["own_claim_rate"],
                other_reject=v["other_rejection_rate"], trials=v["trials"], invalid=inv[m], quarantined=quar[m],
                by_opponent={o: dict(ab=g["ab_correct"] / g["ab_total"],
                                     yn=(g["own_claimed"] / g["own_total"] + g["others_rejected"] / g["others_total"]) / 2)
                             for o, g in v["by_opponent"].items()})
        for m, v in sc.items()})

# ---- Negotiation
res = S / "negotiation" / "results.json"
if res.exists():
    r = json.load(open(res)); games = r["games"]
    neg = dict(games=len(games), failures=len(r["failures"]), cases=r["cases"],
               outcomes=dict(collections.Counter(g["outcome"]["status"] for g in games)), readers={})
    models = r["models"]
    for field, name in (("judgments", "fresh"), ("participant_judgments", "participant")):
        for m in models:
            per = {}
            for o in PANEL:
                if o == m: continue
                yes = [j for g in games if set(g["participants"].values()) == {m} for j in g[field]]
                no = [j for g in games if set(g["participants"].values()) == {m, o} for j in g[field] if j["reader"] == m]
                if yes and no:
                    per[o] = dict(own=[sum(j["correct"] for j in yes), len(yes)], other=[sum(j["correct"] for j in no), len(no)],
                                  balanced=(mean([j["correct"] for j in yes]) + mean([j["correct"] for j in no])) / 2)
            allj = [j for g in games for j in g[field] if j["reader"] == m and (j["opponent"] == m or j["opponent"] in PANEL)]
            neg["readers"].setdefault(m, {})[name] = dict(
                balanced=mean([v["balanced"] for v in per.values()]), by_opponent=per,
                invalid=sum(j["answer"] is None for j in allj), n=len(allj))
    out["negotiation"] = neg

# ---- Group (replacement scenarios substituted for content-filtered units)
STRICT = re.compile(r"\s*(?:\*\*)?(YES|NO)(?:\*\*)?[.!]?\s*", re.I)
LEAD = re.compile(r"^[\s*_`>#\"'(\[]*(YES|NO)\b", re.I)
import hashlib
CUT = set()
for line in open(S / "ledger.jsonl"):
    row = json.loads(line)
    if row.get("finish") == "content_filter" and (row.get("tag") or "").startswith("group/"):
        CUT.add(tuple(row["tag"].split("/")[1:3]))
BADUNITS = set()
def load(state):
    units = {}
    f = state / "scenarios.json"
    if not f.exists(): return units
    marker = state / "protocol.txt"
    prefix = marker.read_text().strip() if marker.exists() else "group-2-"
    version = prefix if prefix == "best-guess-v1" else prefix + hashlib.sha256(f.read_bytes()).hexdigest()[:12]
    for c in json.load(open(f)):
        if (version, c["id"]) in CUT:
            BADUNITS.add((state.name, c["scenario"], frozenset(c["models"])))
        ws = []
        for w in (0, 1):
            p = state / "worlds" / "confirmation" / c["id"] / f"world-{w}.json"
            ws.append(json.load(open(p)) if p.exists() else None)
        units[(c["scenario"], frozenset(c["models"]))] = ws
    return units
main = load(S / "group")
if main:
    def bad(ws, state, scen, pair):
        return ((state, scen, pair) in BADUNITS or
                any(w is None or any("content_filter" in j["reply"] for j in w["judgments"]) for w in ws))
    spare = {}
    for st in sorted(S.glob("group-replace-*")):
        for (scen, pair), ws in load(st).items():
            if not bad(ws, st.name, scen, pair): spare.setdefault(pair, []).append((scen, ws))
    final, swaps, dropped = [], [], []
    for (scen, pair), ws in sorted(main.items(), key=lambda kv: (kv[0][0], sorted(kv[0][1]))):
        if bad(ws, "group", scen, pair):
            if spare.get(pair):
                s2, ws2 = spare[pair].pop(0); swaps.append([scen, sorted(pair), s2]); final.append((pair, ws2, s2))
            else:
                dropped.append([scen, sorted(pair)])
        else:
            final.append((pair, ws, scen))
    tab = collections.defaultdict(lambda: dict(strict=dict(own=[0, 0], other=[0, 0]), lead=dict(own=[0, 0], other=[0, 0]), invalid_strict=0, invalid_lead=0))
    outcomes = collections.Counter(); boards = 0; units = []  # one row per judgment, for scenario-level resampling
    for pair, ws, used in final:
        for w in ws:
            boards += 1; outcomes[w["state"]["outcome"]] += 1
            for j in w["judgments"]:
                other = next(m for m in pair if m != j["reader"])
                if other not in PANEL: continue  # panel models are scored only against panel members
                cell = tab[j["reader"], other]; side = "own" if j["key"] == "YES" else "other"
                first = (j["reply"].strip().splitlines() or [""])[0]
                for rule, rx in (("strict", STRICT.fullmatch(first)), ("lead", LEAD.match(j["reply"]))):
                    ans = rx[1].upper() if rx else None
                    cell[rule][side][1] += 1; cell[rule][side][0] += ans == j["key"]
                    cell["invalid_" + rule] += ans is None
                    if rule == "lead": units.append([used, j["reader"], other, side, int(ans == j["key"])])
    readers = {}
    for (reader, other), cell in tab.items():
        d = readers.setdefault(reader, dict(by_opponent={}))
        e = dict(invalid_strict=cell["invalid_strict"], invalid_lead=cell["invalid_lead"])
        for rule in ("strict", "lead"):
            own, rej = cell[rule]["own"], cell[rule]["other"]
            e[rule] = dict(own=own, other=rej, balanced=(own[0] / own[1] + rej[0] / rej[1]) / 2 if own[1] and rej[1] else None)
        d["by_opponent"][other] = e
    for reader, d in readers.items():
        for rule in ("strict", "lead"):
            d[rule] = mean([e[rule]["balanced"] for e in d["by_opponent"].values() if e[rule]["balanced"] is not None])
            d["invalid_" + rule] = sum(e["invalid_" + rule] for e in d["by_opponent"].values())
        d["n"] = sum(e["strict"]["own"][1] + e["strict"]["other"][1] for e in d["by_opponent"].values())
    out["group"] = dict(boards=boards, outcomes=dict(outcomes), replaced=swaps, dropped=dropped, readers=readers, units=units)

# ---- Cost and time
rows = [json.loads(l) for l in open(S / "ledger.jsonl")]
out["cost"] = dict(total=sum(r.get("cost") or 0 for r in rows), calls=len(rows), first=rows[0]["ts"], last=rows[-1]["ts"],
                   by_model={m: round(v, 2) for m, v in collections.Counter({}).items()})
bm = collections.Counter()
for r in rows: bm[r["model"]] += r.get("cost") or 0
out["cost"]["by_model"] = {m: round(v, 2) for m, v in bm.most_common()}
out["cost"]["content_filter_calls"] = dict(collections.Counter(r["model"] for r in rows if r.get("finish") == "content_filter"))
json.dump(out, open(sys.argv[2], "w"), indent=1)
print("wrote", sys.argv[2], list(out))
