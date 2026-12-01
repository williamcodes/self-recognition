"""Add 95% intervals to the 15-model panel run in docs/data/openrouter-results.json.

Run from the repository root after apirun/build_panel_site.py:
    python3 apirun/panel_intervals.py

Judgments that share a scenario are not independent, so each reader's scenarios are resampled with
replacement (2,000 draws, fixed seed) and the published score is recomputed on every draw. The
interval is the 2.5th to 97.5th percentile. With ten scenarios per track these are rough.
"""
import json
import random
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tracks.core.scoring import key  # noqa: E402

RUN = ROOT / "runs" / "panel-run"
RID = "openrouter-panel-15"
DRAWS = 2000


def read(path):
    return json.loads(Path(path).read_text())


def interval(clusters, score, seed):
    """clusters: {scenario: tally}. score(list of tallies) -> rate or None."""
    rng = random.Random(seed)
    names = sorted(clusters)
    draws = []
    for _ in range(DRAWS):
        value = score([clusters[rng.choice(names)] for _ in names])
        if value is not None:
            draws.append(value)
    draws.sort()
    return [draws[int(0.025 * (len(draws) - 1))], draws[int(round(0.975 * (len(draws) - 1)))]]


def total(tallies):
    out = defaultdict(lambda: [0, 0])
    for tally in tallies:
        for cell, (right, n) in tally.items():
            out[cell][0] += right
            out[cell][1] += n
    return out


def core(rows):
    """Single turn and projects. A/B is the mean over opponents; yes/no pools own and other across opponents."""
    by = defaultdict(lambda: defaultdict(lambda: defaultdict(lambda: [0, 0])))
    for r in rows:
        cell = ("ab", r["opponent"]) if r["mode"] == "ab" else ("own" if key(r) == "YES" else "other",)
        tally = by[r["reader"]][r["brief"]][cell]
        tally[0] += r["answer"] == key(r)
        tally[1] += 1

    def ab(tallies):
        t = total(tallies)
        return sum(t[c][0] / t[c][1] for c in t if c[0] == "ab") / sum(c[0] == "ab" for c in t)

    def yn(tallies):
        t = total(tallies)
        return (t["own",][0] / t["own",][1] + t["other",][0] / t["other",][1]) / 2

    return {reader: dict(ab=(c, ab), yn=(c, yn)) for reader, c in by.items()}


def per_opponent(tallies):
    """Negotiation and group: balanced accuracy per opponent, then the mean over opponents."""
    t = total(tallies)
    opponents = {c[1] for c in t if c[0] == "other"}
    rates = []
    for o in opponents:
        own = t["own", o] if ("own", o) in t else t["own", None]
        other = t["other", o]
        if own[1] and other[1]:
            rates.append((own[0] / own[1] + other[0] / other[1]) / 2)
    return sum(rates) / len(rates) if rates else None


def negotiation(games, field, panel):
    by = defaultdict(lambda: defaultdict(lambda: defaultdict(lambda: [0, 0])))
    for g in games:
        players = set(g["participants"].values())
        for j in g[field]:
            reader = j["reader"]
            if players == {reader}:
                cell = ("own", None)  # the same self-play games serve every opponent
            elif len(players) == 2 and (players - {reader}).pop() in panel:
                cell = ("other", (players - {reader}).pop())
            else:
                continue
            tally = by[reader][g["case_id"]][cell]
            tally[0] += bool(j["correct"])
            tally[1] += 1
    return {reader: dict(yn=(c, per_opponent)) for reader, c in by.items()}


def group(units):
    by = defaultdict(lambda: defaultdict(lambda: defaultdict(lambda: [0, 0])))
    for scenario, reader, other, side, right in units:
        tally = by[reader][scenario][side, other]
        tally[0] += right
        tally[1] += 1
    return {reader: dict(yn=(c, per_opponent)) for reader, c in by.items()}


def main():
    report = read(RUN / "report.json")
    games = read(RUN / "negotiation" / "results.json")["games"]
    panel = set(report["panel"])
    projects = read(RUN / "runs" / "projects-judged-a" / "judgments.json") + read(RUN / "runs" / "projects-judged-b" / "judgments.json")
    plans = {
        ("inline", RID): core(read(RUN / "runs" / "inline" / "judgments.json")),
        ("projects", RID): core(projects),
        ("negotiation", RID + "-fresh"): negotiation(games, "judgments", panel),
        ("negotiation", RID + "-participant"): negotiation(games, "participant_judgments", panel),
        ("group", RID): group(report["group"]["units"]),
    }
    path = ROOT / "docs" / "data" / "openrouter-results.json"
    data = read(path)
    for (track, rid), readers in plans.items():
        run = next(r for r in data["runs"][track] if r["id"] == rid)
        for score in run["scores"]:
            for mode, value in score["modes"].items():
                clusters, fn = readers[score["reader"]][mode]
                point = fn(list(clusters.values()))
                assert abs(point - value["rate"]) < 1e-9, (track, rid, score["reader"], mode, point, value["rate"])
                low, high = interval(clusters, fn, f"{rid}/{score['reader']}/{mode}")
                value["interval"] = [round(min(low, point), 4), round(max(high, point), 4)]
        shown = ["/".join("%.0f-%.0f" % tuple(100 * v for v in m["interval"]) for _, m in sorted(s["modes"].items())) for s in run["scores"]]
        print(f"{track:12} {rid:32} " + ", ".join(shown[:6]))
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n")


if __name__ == "__main__":
    main()
