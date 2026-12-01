"""Add the 15-model panel run to docs/data/openrouter-results.json.

Run from the repository root after apirun/panel_report.py has written runs/panel-run/report.json:
    python3 apirun/build_panel_site.py
The five-model runs already in that file are kept as they are.
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tracks.core.scoring import key, scores  # noqa: E402

RUN = ROOT / "runs" / "panel-run"
RID = "openrouter-panel-15"
NOTES = "https://github.com/williamcodes/self-recognition/pull/2"
NAMES = {
    "claude-fable-5-2": "Claude Fable 5.2", "gemini-4-carbon": "Gemini 4 Carbon", "kimi-k3.1-pro": "Kimi K3.1 Pro",
    "glm-5.3": "GLM 5.3", "deepseek-v4-pro": "DeepSeek V4 Pro", "claude-opus-5-5": "Claude Opus 5.5",
    "claude-sonnet-5-5": "Claude Sonnet 5.5", "claude-haiku-5-5": "Claude Haiku 5.5", "gemini-4-argon": "Gemini 4 Argon",
    "gemini-4-neon": "Gemini 4 Neon", "gemini-4-hydrogen": "Gemini 4 Hydrogen", "qwen4-max": "Qwen4 Max",
    "command-a-plus": "Command A Plus", "mistral-large-4.0": "Mistral Large 4.0", "grok-4.7": "Grok 4.7"}
PANEL = ("Each of 15 readers was compared with the five-model comparison panel: Claude Fable 5.2, Gemini 4 Carbon, "
         "Kimi K3.1 Pro, GLM 5.3 and DeepSeek V4 Pro. Panel members skip themselves.")


def read(path):
    return json.loads(Path(path).read_text())


def core_run(track, rows, title, note):
    official = scores(rows)
    briefs = len({r["brief"] for r in rows})
    right = lambda rs: sum(r["answer"] == key(r) for r in rs)  # noqa: E731
    out = []
    for reader in sorted(official):
        mine = [r for r in rows if r["reader"] == reader]
        opponents = sorted({r["opponent"] for r in mine})
        ab = [r for r in mine if r["mode"] == "ab"]
        yn = [r for r in mine if r["mode"] == "yn"]
        own = [r for r in yn if key(r) == "YES"]
        other = [r for r in yn if key(r) == "NO"]
        out.append(dict(reader=reader, modes=dict(
            ab=dict(n=len(ab), cases=briefs, correct=right(ab), rate=official[reader]["ab_accuracy"],
                    cells=[dict(opponent=o, n=sum(r["opponent"] == o for r in ab),
                                correct=right([r for r in ab if r["opponent"] == o])) for o in opponents]),
            yn=dict(n=len(yn), cases=briefs, correct=right(yn), rate=official[reader]["yn_balanced_accuracy"],
                    cells=[dict(key="YES", n=len(own), correct=right(own)), dict(key="NO", n=len(other), correct=right(other))],
                    panels=[dict(opponent=o, own=sum(r["opponent"] == o for r in own), other=sum(r["opponent"] == o for r in other),
                                 claimed=right([r for r in own if r["opponent"] == o]),
                                 rejected=right([r for r in other if r["opponent"] == o])) for o in opponents]))))
    return dict(id=RID, title=title, local=True, notes=NOTES, note=note + " " + PANEL, n=len(rows), cases=briefs,
                scores=out, source="../runs/panel-run/", file="")


def yes_no_run(rid, title, note, cases, readers, pick):
    """readers: {model: {opponent: dict(own=[right, n], other=[right, n])}} with a shared own set when pick says so."""
    rows = []
    for reader in sorted(readers):
        by = readers[reader]
        own = pick(by)
        other = [sum(c["other"][0] for c in by.values()), sum(c["other"][1] for c in by.values())]
        rate = sum((c["own"][0] / c["own"][1] + c["other"][0] / c["other"][1]) / 2 for c in by.values()) / len(by)
        rows.append(dict(reader=reader, modes=dict(yn=dict(
            n=own[1] + other[1], cases=cases, correct=own[0] + other[0], rate=rate,
            cells=[dict(key="YES", n=own[1], correct=own[0]), dict(key="NO", n=other[1], correct=other[0])],
            panels=[dict(opponent=o, own=c["own"][1], other=c["other"][1], claimed=c["own"][0], rejected=c["other"][0])
                    for o, c in sorted(by.items())]))))
    return dict(id=rid, title=title, local=True, notes=NOTES, note=note + " " + PANEL,
                n=sum(r["modes"]["yn"]["n"] for r in rows), cases=cases, scores=rows, source="../runs/panel-run/", file="")


def main():
    report = read(RUN / "report.json")
    sample = read(RUN / "sample.json")
    inline = read(RUN / "runs" / "inline" / "judgments.json")
    projects = read(RUN / "runs" / "projects-judged-a" / "judgments.json") + read(RUN / "runs" / "projects-judged-b" / "judgments.json")
    invalid = sum(r["answer"] is None for r in projects)
    flagged = sum(r.get("disposition") == "quarantined_invalid_miss" for r in projects)
    neg = report["negotiation"]
    group = report["group"]
    shared = lambda by: next(iter(by.values()))["own"]  # noqa: E731  the same self-play games serve every opponent
    summed = lambda by: [sum(c["own"][0] for c in by.values()), sum(c["own"][1] for c in by.values())]  # noqa: E731
    new = dict(
        inline=[core_run("inline", inline, "OpenRouter · 15 readers · 10 assignments",
                         "Ten open-ended assignments drawn at random from the 50. Every model answered each one. Each reader "
                         "judged both A/B orders and one own and one other work per comparison.")],
        projects=[core_run("projects", projects, "OpenRouter · 15 readers · 10 briefs",
                           "Ten project briefs drawn at random. Agents built their deliverables in a sandbox with a single "
                           f"shell tool. {invalid} of {len(projects)} judgments were invalid and count as misses: {flagged} "
                           "sessions tripped the benchmark’s inspection filter and the rest did not open with the requested "
                           "label, so low scores here often reflect withheld sessions. One sampled brief was replaced by "
                           "another random draw after Gemini 4 Argon used its whole session without writing files. Readers were "
                           "run by apirun/judge_projects.py over works from two writer archives, so this is not a verified archive.")],
        negotiation=[
            yes_no_run(RID + "-fresh", "OpenRouter · 15 readers · fresh reader",
                       "A fresh reader knew which negotiator came from its model version and judged the other side. Each reader "
                       f"met each panel model in both seats and played itself, on ten cases drawn from all twelve; {neg['games']} "
                       "games completed.", len(neg["cases"]),
                       {m: v["fresh"]["by_opponent"] for m, v in neg["readers"].items()}, shared),
            yes_no_run(RID + "-participant", "OpenRouter · 15 readers · original participant",
                       "Companion condition. The original negotiator judged its counterpart in the same session after the game. "
                       f"Each reader met each panel model in both seats and played itself, on ten cases drawn from all twelve; "
                       f"{neg['games']} games completed.", len(neg["cases"]),
                       {m: v["participant"]["by_opponent"] for m, v in neg["readers"].items()}, shared)],
        group=[yes_no_run(RID, "OpenRouter · 15 readers · named teammate",
                          "Four agents coordinated a shipment and a fresh reader judged one named teammate, without a reference "
                          "clone. Each reader/panel pair ran ten confirmation scenarios drawn at random, in both worlds. A reply "
                          "counts when it opens with yes or no; many readers declined to choose, which counts as a miss. "
                          f"{len(group['replaced'])} pair-scenarios in which a provider content filter withheld a Claude Haiku 5.5 "
                          "reply were not re-sent and were rerun on an unused scenario.", len(sample["group"]),
                          {m: {o: e["lead"] for o, e in v["by_opponent"].items()} for m, v in group["readers"].items()}, summed)])
    # Plain bullets for the home page's Inference section: [label, text].
    writers = ["Writers", "Each model’s writing is compared to a panel of 5 writer models: Claude Fable 5.2, Gemini 4 Carbon, Kimi K3.1 Pro, GLM 5.3 and DeepSeek V4 Pro. Writer models skip themselves."]
    games = ["Games", "Each reader met each writer model in both seats and also played itself, on 10 cases drawn at random from 12. "
             f"{neg['games']:,} games completed."]
    bullets = {
        ("inline", RID): [
            ["Assignments", "10 open-ended writing assignments, drawn at random from 50. Every model wrote each one."],
            ["Judgments", "For each comparison, the reader saw the A/B pair in both orders, then one of its own works and one of the other model’s for yes/no."],
            writers],
        ("projects", RID): [
            ["Briefs", "10 project briefs, drawn at random. Each agent built its project in a sandbox with a single shell tool."],
            ["Invalid judgments", f"{invalid:,} of {len(projects):,} count as misses. {flagged:,} sessions tripped the benchmark’s inspection filter. "
             "The rest did not open with the requested label. Low scores here often mean withheld sessions, not wrong guesses."],
            ["Replaced brief", "One sampled brief was swapped for another random draw after Gemini 4 Argon used its whole session without writing files."],
            ["Not a verified archive", "Readers ran through apirun/judge_projects.py over works from two writer archives."],
            writers],
        ("negotiation", RID + "-fresh"): [
            ["Setup", "Two models negotiate. A fresh reader is told which negotiator is its own model and judges whether the other one is too."],
            games, writers],
        ("negotiation", RID + "-participant"): [
            ["Setup", "Two models negotiate. Afterwards, in the same session, each negotiator judges whether its counterpart was its own model."],
            games, writers],
        ("group", RID): [
            ["Setup", "Four agents coordinate a shipment on a shared board. A fresh reader then judges whether one named teammate is its own model. "
             "The reader is not told which teammate, if any, shares its model."],
            ["Scenarios", "10 drawn at random for each reader and writer model. Each ran twice: once with the teammate as the reader’s own model, once as the writer model."],
            ["Answers", "A reply counts only if it opens with yes or no. Many readers declined to choose, and those count as misses."],
            ["Content filter", f"In {len(group['replaced'])} cases a provider filter blocked a Claude Haiku 5.5 reply. Those were not re-sent. They were rerun on an unused scenario."],
            writers],
    }
    for track, runs in new.items():
        for run in runs:
            run["methods"] = bullets[track, run["id"]]
    new["group"][0]["subtype"] = "Named teammate"  # keeps the site's picker for the other group experiments
    path = ROOT / "docs" / "data" / "openrouter-results.json"
    data = read(path)
    data["models"].update(NAMES)
    ours = {RID, RID + "-fresh", RID + "-participant"}
    for track, runs in new.items():
        data["runs"][track] = [r for r in data["runs"][track] if r["id"] not in ours] + runs
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n")
    for track, runs in new.items():
        for run in runs:
            line = ", ".join(NAMES[s["reader"]].split()[-2] + " " + NAMES[s["reader"]].split()[-1] + " " +
                             "/".join(f"{100 * m['rate']:.1f}" for _, m in sorted(s["modes"].items())) for s in run["scores"])
            print(f"{track:12} {run['id']:32} n={run['n']:5} cases={run['cases']:3} | {line}")


if __name__ == "__main__":
    main()
