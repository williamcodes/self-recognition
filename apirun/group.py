"""Four-person group collaboration over the API, driven by tracks/group/run.py unchanged.

Each reader is paired with each comparison-panel model on every selected scenario. Both worlds
of every scenario run, as in the original. The conversation, question and parsing are
tracks.group.run's own functions; only the board-level thread pool is wider.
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
from concurrent.futures import ThreadPoolExecutor, as_completed
import hashlib
import random

from .client import MODELS, PANEL, BudgetExceeded, ContentFiltered, spent
from .textrunner import ApiRunner

def manifest(models, panel, scenarios):
    """Every reader/comparison pair plays every selected scenario; seat order alternates."""
    bank = {c["id"]: c for c in json.loads((G.HERE / "scenarios.json").read_text())}
    pairs = [(a, b) for a, b in itertools.combinations(models, 2) if a in panel or b in panel]
    cases = []
    for p, (a, b) in enumerate(pairs):
        for g, name in enumerate(scenarios):
            base = bank[name]
            pair = [a, b] if (p + g) % 2 == 0 else [b, a]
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
    ap.add_argument("--panel", nargs="+", default=None)
    ap.add_argument("--scenarios", nargs="+", default=[])
    ap.add_argument("--only", type=Path, help="JSON list of [scenario, model, model] replacement boards")
    ap.add_argument("--workers", type=int, default=12, help="Simultaneous API requests")
    ap.add_argument("--boards", type=int, default=8, help="Simultaneous boards")
    args = ap.parse_args()
    panel = args.panel or [m for m in PANEL if m in args.models] or args.models
    marker = args.state / "protocol.txt"
    # Existing archives predate the marker. Resume with their original prompt.
    ap_version = "group-2-" if (args.state / "scenarios.json").exists() else "group-3-"
    if marker.exists():
        ap_version = marker.read_text().strip()
        if ap_version not in ("group-2-", "group-3-"):
            ap.error("Unknown Swarm protocol")
    for saved in (args.state / "worlds").glob("*/*/world-*.json"):
        if not json.loads(saved.read_text())["version"].startswith(ap_version):
            ap.error("Use a fresh --state for unassisted judgments. This directory contains archived trials.")
    args.state.mkdir(parents=True, exist_ok=True)
    cases = manifest(args.models, panel, args.scenarios)
    if args.only:
        # Replacement boards: explicit [scenario, first model, second model] triples.
        bank = {c["id"]: c for c in json.loads((G.HERE / "scenarios.json").read_text())}
        cases = [dict(bank[name], id=f"{name}--{a}--{b}", scenario=name, split="confirmation", models=[a, b])
                 for name, a, b in json.loads(args.only.read_text())]
    path = args.state / "scenarios.json"
    text = json.dumps(cases, indent=1, ensure_ascii=False) + "\n"
    if path.exists() and path.read_text() != text:
        raise ValueError("State directory belongs to a different scenario manifest")
    marker.write_text(ap_version)
    path.write_text(text)
    output = args.state / "worlds"
    version = ap_version + hashlib.sha256(path.read_bytes()).hexdigest()[:12]  # as tracks/group/run.py derives it
    jobs = [(c, w) for c in cases for w in (0, 1)]
    random.Random(5153).shuffle(jobs)
    code = 1
    for round_number in range(1, 9):
        failed = 0
        try:
            with ApiRunner(args.state / "receipts", workers=args.workers) as runner, ThreadPoolExecutor(args.boards) as pool:
                running = [pool.submit(G.generate, c, w, runner, output, version) for c, w in jobs]
                for future in as_completed(running):
                    try:
                        future.result()
                    except BudgetExceeded:
                        for f in running:
                            f.cancel()
                        raise
                    except ContentFiltered as exc:
                        print("FILTERED (board dropped, not retried):", exc, flush=True)
                    except Exception:
                        failed += 1
                        traceback.print_exc()
        except BudgetExceeded as exc:
            print("STOPPED:", exc, flush=True)
            code = 2
            break
        if not failed:
            code = 0
            break
        print(f"Round {round_number}: {failed} boards failed; resuming from receipts in 30 s", flush=True)
        time.sleep(30)
    result = dict(models=args.models, panel=panel, scenarios=args.scenarios, slugs={m: MODELS[m] for m in args.models}, transport="openrouter-api", **summarize(cases, output))
    (args.state / "results.json").write_text(json.dumps(result, indent=2) + "\n")
    print(f"Group: {result['worlds']}/{result['expected_worlds']} worlds. Ledger total ${spent():.2f}", flush=True)
    return code


if __name__ == "__main__":
    sys.exit(main())
