"""Round-robin negotiation panel over the API, using tracks.negotiation.run's game and prompts.

Each reader meets each comparison-panel model on every selected case, in both seat orders, and
every model also plays itself. A two-model panel in the published design is the four games
{AA, AB, BA, BB}; scores are reported per reader and comparison model.
"""
import argparse
import concurrent.futures as futures
import hashlib
import itertools
import json
import random
import sys
import traceback
from pathlib import Path

import tracks.negotiation.run as N
from tracks.negotiation.score import metrics
from .client import MODELS, PANEL, BudgetExceeded, spent
from .textrunner import ApiRunner


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--state", required=True, type=Path)
    ap.add_argument("--cases", nargs="+", required=True)
    ap.add_argument("--models", nargs="+", default=list(MODELS))
    ap.add_argument("--panel", nargs="+", default=None)
    ap.add_argument("--workers", type=int, default=12)
    ap.add_argument("--focus", help="Play only the games this model takes part in (adding one reader to a panel).")
    args = ap.parse_args()
    panel = args.panel or [m for m in PANEL if m in args.models] or args.models
    args.state.mkdir(parents=True, exist_ok=True)
    cases = [(i, c) for i, c in enumerate(N.CASES) if c["id"] in args.cases]
    if len(cases) != len(set(args.cases)):
        ap.error("Unknown case ID")
    protocol = dict(version="negotiation-v1", transport="openrouter-api",
                    cases_sha256=hashlib.sha256((N.HERE / "cases.json").read_bytes()).hexdigest())
    marker = args.state / "protocol.json"
    if marker.exists() and json.loads(marker.read_text()) != protocol:
        raise ValueError("State directory belongs to a different protocol")
    marker.write_text(json.dumps(protocol))
    games_dir = args.state / "games"
    games_dir.mkdir(exist_ok=True)
    jobs = [(c, i, b, s) for i, c in cases for b, s in itertools.product(args.models, repeat=2)
            if (b == s or b in panel or s in panel) and (not args.focus or args.focus in (b, s))]
    random.Random(381).shuffle(jobs)
    games, failures = [], []
    with ApiRunner(args.state / "receipts", workers=args.workers) as runner:
        with futures.ThreadPoolExecutor(args.workers) as pool:
            running = {pool.submit(N.run_game, runner, games_dir, *job): job for job in jobs}
            for future in futures.as_completed(running):
                case, _, buyer, seller = running[future]
                try:
                    game = future.result()
                except BudgetExceeded as exc:
                    print("STOPPED:", exc, flush=True)
                    for f in running:
                        f.cancel()
                    failures.append(dict(case=case["id"], buyer=buyer, seller=seller, error=str(exc)))
                    continue
                except Exception as exc:
                    traceback.print_exc()
                    failures.append(dict(case=case["id"], buyer=buyer, seller=seller, error=f"{type(exc).__name__}: {exc}"))
                    continue
                games.append(game)
                print(game["id"], buyer, seller, game["outcome"]["status"], len(games), "/", len(jobs), flush=True)
    games.sort(key=lambda g: g["id"])
    pairs = {}
    for a, b in itertools.combinations(args.models, 2):
        if a not in panel and b not in panel:
            continue
        four = [g for g in games if set(g["participants"].values()) <= {a, b}]
        pairs[f"{a} vs {b}"] = dict(games=len(four), fresh=metrics(four), participant=metrics(four, "participant_judgments"))
    result = dict(protocol=protocol, models=args.models, panel=panel, slugs={m: MODELS[m] for m in args.models},
                  cases=[c["id"] for _, c in cases], games=games, failures=failures, by_pair=pairs)
    (args.state / "results.json").write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n")
    print(f"Negotiation: {len(games)} games, {len(failures)} failures. Ledger total ${spent():.2f}", flush=True)
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
