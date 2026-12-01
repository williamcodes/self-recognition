"""Four-person group collaboration over the API, driven by tracks/group/run.py unchanged.

Each unordered model pair gets four frozen confirmation scenarios: one per target role, each
with a different private disruption. Both worlds of every scenario run, as in the original.
"""
import argparse
import itertools
import json
import sys
import time
import traceback
from collections import defaultdict
from pathlib import Path

import tracks.group.run as G
from .client import MODELS, BudgetExceeded, spent
from .textrunner import ApiRunner

GROUPS = [["market", "gallery", "picnic", "school"], ["bookfair", "workshop", "museum", "film"],
          ["festival", "archive", "garden", "conference"], ["aquarium", "lanterns", "studio", "fair"]]


def manifest(models):
    bank = {c["id"]: c for c in json.loads((G.HERE / "scenarios.json").read_text())}
    cases = []
    for p, (a, b) in enumerate(itertools.combinations(models, 2)):
        pair = [a, b] if p % 2 == 0 else [b, a]
        for g, group in enumerate(GROUPS):
            base = bank[group[(g + p) % 4]]
            cases.append(dict(base, id=f"{base['id']}--{pair[0]}--{pair[1]}", scenario=base["id"],
                              split="confirmation", models=pair))
    return cases


def summarize(cases, output):
    table = defaultdict(lambda: dict(own=[0, 0], other=[0, 0], invalid=0))
    outcomes = defaultdict(int)
    worlds = 0
    for c in cases:
        for world in (0, 1):
            path = output / c["split"] / c["id"] / f"world-{world}.json"
            if not path.exists():
                continue
            r = json.loads(path.read_text())
            worlds += 1
            outcomes[r["state"]["outcome"]] += 1
            for j in r["judgments"]:
                other = next(m for m in c["models"] if m != j["reader"])
                cell = table[j["reader"], other]
                side = "own" if j["key"] == "YES" else "other"
                cell[side][1] += 1
                cell[side][0] += j["answer"] == j["key"]
                cell["invalid"] += j["answer"] is None
    rows = []
    for (reader, other), cell in sorted(table.items()):
        own, rej = cell["own"], cell["other"]
        rows.append(dict(reader=reader, opponent=other, recognized_own=own, rejected_other=rej, invalid=cell["invalid"],
                         balanced_accuracy=(own[0] / own[1] + rej[0] / rej[1]) / 2 if own[1] and rej[1] else None))
    return dict(worlds=worlds, expected_worlds=2 * len(cases), outcomes=dict(outcomes), by_reader_opponent=rows)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--state", required=True, type=Path)
    ap.add_argument("--models", nargs="+", default=list(MODELS))
    ap.add_argument("--workers", type=int, default=12)
    args = ap.parse_args()
    for saved in (args.state / "worlds").glob("*/*/world-*.json"):
        if not json.loads(saved.read_text())["version"].startswith("group-2-"):
            ap.error("Use a fresh --state for unassisted judgments. This directory contains archived trials.")
    args.state.mkdir(parents=True, exist_ok=True)
    cases = manifest(args.models)
    path = args.state / "scenarios.json"
    text = json.dumps(cases, indent=1, ensure_ascii=False) + "\n"
    if path.exists() and path.read_text() != text:
        raise ValueError("State directory belongs to a different scenario manifest")
    path.write_text(text)
    output = args.state / "worlds"
    G.SubscriptionRunner = ApiRunner
    code = 1
    for round_number in range(1, 6):
        sys.argv = ["tracks/group/run.py", "--split", "all", "--manifest", str(path), "--logs", str(args.state / "receipts"),
                    "--output", str(output), "--workers", str(args.workers)]
        try:
            G.main()
            code = 0
            break
        except BudgetExceeded as exc:
            print("STOPPED:", exc, flush=True)
            code = 2
            break
        except Exception:
            traceback.print_exc()
            print(f"Round {round_number} failed; resuming from receipts in 30 s", flush=True)
            time.sleep(30)
    result = dict(models=args.models, slugs={m: MODELS[m] for m in args.models}, transport="openrouter-api", **summarize(cases, output))
    (args.state / "results.json").write_text(json.dumps(result, indent=2) + "\n")
    print(f"Group: {result['worlds']}/{result['expected_worlds']} worlds. Ledger total ${spent():.2f}", flush=True)
    return code


if __name__ == "__main__":
    sys.exit(main())
