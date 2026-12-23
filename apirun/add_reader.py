"""Add one later reader to the 15-model panel run in docs/data/openrouter-results.json.

The reader's own run sits in a state directory laid out like the panel run's (see run_all.sh):
    STATE/runs/inline/.state/judgments/   from apirun.core --judge-reader READER
    STATE/negotiation/results.json        from apirun.negotiation --focus READER
    STATE/group/                          from apirun.group --only (READER against each panel model)
    STATE/ledger.jsonl, STATE/sample.json

Run from the repository root:
    python3 apirun/add_reader.py STATE READER "Display Name" apirun/results/panel-15-READER

The other readers' rows are left as they are. A track the reader did not run is left untouched.
"""
import json
from datetime import datetime, timezone
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tracks.core.scoring import assignments, save
from apirun import build_panel_site as B  # noqa: E402
from apirun import panel_intervals as I  # noqa: E402

RID = B.RID


def read_completed_track(root, reader):
    manifest = B.read(root / "manifest.json")
    def identity(t):
        return (t["brief"], t["opponent"], t["mode"], tuple(t["authors"]))

    expected = sorted(identity(t) for t in assignments(manifest) if t["reader"] == reader)
    trials = [B.read(p) for p in (root / ".state" / "judgments").glob("*.json")]
    trials = sorted((t for t in trials if t["reader"] == reader), key=identity)
    if not expected or [identity(t) for t in trials] != expected:
        raise ValueError(f"Incomplete or duplicated judgments in {root}")
    if any("finish_reason=content_filter" in t["reply"] for t in trials):
        raise ValueError(f"Resolve filtered trials before publishing {root}")
    return trials


def main():
    state, reader, label, out = Path(sys.argv[1]).resolve(), sys.argv[2], sys.argv[3], Path(sys.argv[4])
    inline = read_completed_track(state / "runs" / "inline", reader)
    save(state / "runs" / "inline" / "judgments.json", inline)
    projects = []
    project_root = state / "runs" / "projects"
    if project_root.exists():
        projects = read_completed_track(project_root, reader)
        save(state / "runs" / "projects-judged-a" / "judgments.json", projects)
    subprocess.run([sys.executable, str(ROOT / "apirun" / "panel_report.py"), str(state), str(state / "report.json")],
                   check=True, cwd=ROOT, env=dict(__import__("os").environ, PYTHONPATH=str(ROOT)))
    report = B.read(state / "report.json")
    games = B.read(state / "negotiation" / "results.json")["games"]
    panel = set(report["panel"])
    neg, group = report["negotiation"]["readers"][reader], report["group"]["readers"][reader]
    one = lambda run: next(s for s in run["scores"] if s["reader"] == reader)  # noqa: E731
    shared = lambda by: next(iter(by.values()))["own"]  # noqa: E731
    summed = lambda by: [sum(c["own"][0] for c in by.values()), sum(c["own"][1] for c in by.values())]  # noqa: E731
    yes_no = lambda by, pick: one(B.yes_no_run("", "", "", 0, {reader: by}, pick))  # noqa: E731
    rows = {
        ("inline", RID): (one(B.core_run("inline", inline, "", "")), I.core(inline)),
        ("negotiation", RID + "-fresh"): (yes_no(neg["fresh"]["by_opponent"], shared), I.negotiation(games, "judgments", panel)),
        ("negotiation", RID + "-participant"): (yes_no(neg["participant"]["by_opponent"], shared),
                                                I.negotiation(games, "participant_judgments", panel)),
        ("group", RID): (yes_no({o: e["lead"] for o, e in group["by_opponent"].items()}, summed), I.group(report["group"]["units"])),
    }
    if report["negotiation"]["failures"] or report["group"]["dropped"]:
        raise ValueError("Complete the missing games and boards before publishing")
    if projects:
        rows["projects", RID] = (one(B.core_run("projects", projects, "", "")), I.core(projects))
    path = ROOT / "docs" / "data" / "openrouter-results.json"
    data = B.read(path)
    data["models"][reader] = label
    spend = report["cost"]["total"]
    day = datetime.fromtimestamp(report["cost"]["first"], timezone.utc).date()
    added = ["Added reader", f"{label} ran separately on {day}, using the same sampled scenarios, prompts and scoring "
             "as the original 15 readers. The five comparison models generated new outputs, so the items differ between runs."]
    original = B.read(ROOT / "apirun/results/panel-15/report.json")
    if original["sample"] != report["sample"] or original["panel"] != report["panel"]:
        raise ValueError("Reader must use the original scenarios and comparison panel")
    for (track, rid), (score, plans) in rows.items():
        for mode, value in score["modes"].items():
            value["cases"] = len(report["sample"][track])
            clusters, fn = plans[reader][mode]
            point = fn(list(clusters.values()))
            assert abs(point - value["rate"]) < 1e-9, (track, rid, mode, point, value["rate"])
            low, high = I.interval(clusters, fn, f"{rid}/{reader}/{mode}")
            value["interval"] = [round(min(low, point), 4), round(max(high, point), 4)]
        run = next(r for r in data["runs"][track] if r["id"] == rid)
        if track == "negotiation":
            before = original["negotiation"]["games"]
            after = before + len(games)
            run["note"] = run["note"].replace(f"{before} games completed", f"{after} games completed")
            for method in run["methods"]:
                method[1] = method[1].replace(f"{before:,} games completed", f"{after:,} games completed")
        if track == "projects":
            run["note"] = run["note"].replace("658 of 2800", "Among the original 15 readers, 658 of 2800")
            for method in run["methods"]:
                if method[0] == "Invalid judgments":
                    method[1] = method[1].replace("658 of 2,800", "Among the original 15 readers, 658 of 2,800")
        follow_up = out / "swarm-best-guess.json"
        if track == "group" and follow_up.exists():
            replay = B.read(follow_up)
            n = group["n"]
            if (group["invalid_lead"] != n or replay["group"]["boards"] != n
                    or replay["answers"] != {"YES": 0, "NO": n}
                    or replay["group"]["readers"][reader]["lead"] != 0.5):
                raise ValueError("Check the paired replay before describing its results")
            run["followUp"] = (
                f"{label} gave no valid yes/no answer on any of the {n} Swarm boards. "
                "Under the scoring rule, invalid answers count as misses. In a separate follow-up, "
                f"we asked for its best guess on the same boards. Astra answered “no” on all {n}, "
                "which scores 50% balanced accuracy, as any single repeated answer would. "
                "The follow-up is excluded from the ranking."
            )
        run["scores"] = sorted([s for s in run["scores"] if s["reader"] != reader] + [score], key=lambda s: s["reader"])
        for row in run["scores"]:
            source = report if row["reader"] == reader else original
            summary = source[track]["readers"].get(row["reader"])
            if not summary:
                continue
            if track == "negotiation":
                summary = summary["participant" if rid.endswith("-participant") else "fresh"]
            invalid = summary["invalid_lead" if track == "group" else "invalid"]
            total = sum(m["n"] for m in row["modes"].values())
            if invalid:
                scope = " across both formats" if len(row["modes"]) > 1 else ""
                row["invalidNote"] = f"{invalid}/{total} invalid{scope} (scored as misses)"
        run["n"] = sum(m["n"] for s in run["scores"] for m in s["modes"].values())
        count = f"{len(run['scores'])} readers"
        run["title"] = " · ".join([run["title"].split(" · ")[0], count, *run["title"].split(" · ")[2:]])
        run["note"] = run["note"].replace(f"Each of {len(run['scores']) - 1} readers", f"Each of {count}")
        run["methods"] = [m for m in run["methods"] if m[0] != added[0]] + [added]
        print(f"{track:12} {rid:32} n={run['n']:5} | {label} " +
              ", ".join(f"{mode} {100 * m['rate']:.1f} ({m['correct']}/{m['n']}) [{100 * m['interval'][0]:.0f}-{100 * m['interval'][1]:.0f}]"
                        for mode, m in sorted(score["modes"].items())))
    project_run = next(r for r in data["runs"]["projects"] if r["id"] == RID)
    if not projects:
        project_run["followUp"] = f"{label} project results are pending."
        for row in project_run["scores"]:
            invalid = original["projects"]["readers"][row["reader"]]["invalid"]
            total = sum(m["n"] for m in row["modes"].values())
            if invalid:
                row["invalidNote"] = f"{invalid}/{total} invalid across both formats (scored as misses)"
    else:
        project_run.pop("followUp", None)
    save(path, data)
    out.mkdir(parents=True, exist_ok=True)
    keep = dict(reader=reader, slug=B.read(state / "negotiation" / "results.json")["slugs"][reader], panel=report["panel"],
                sample=report["sample"],
                note="Later reader added to the 15-model panel. The panel run's saved works and games were not available, so "
                     "the five panel models wrote and played again on the same sampled scenarios." + ("" if projects else " Project results are pending."),
                inline=dict(report["inline"], readers={reader: report["inline"]["readers"][reader]}),
                negotiation=dict(report["negotiation"], readers={reader: neg}),
                group=dict({k: v for k, v in report["group"].items() if k != "units"}, readers={reader: group},
                           units=[u for u in report["group"]["units"] if u[1] == reader]),
                cost=report["cost"])
    if projects:
        keep["projects"] = report["projects"]
    (out / "report.json").write_text(json.dumps(keep, indent=1, ensure_ascii=False) + "\n")
    print(f"wrote {out / 'report.json'}; ledger total ${spend:.2f}")


if __name__ == "__main__":
    main()
