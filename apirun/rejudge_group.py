"""Rejudge every saved board for one reader with an explicit best-guess instruction.

Use a separate output directory so the original judgments remain available for comparison.
"""
import argparse
import json
import re
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from tracks.group.run import BEST_GUESS, board, save
from .textrunner import ApiRunner

LEAD = re.compile(r"""^[\s*_`>#"'(\[]*(YES|NO)\b""", re.I)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("reader")
    parser.add_argument("--workers", type=int, default=16)
    args = parser.parse_args()
    if args.source.resolve() == args.output.resolve():
        parser.error("Choose a separate output directory")
    scenarios = json.loads((args.source / "scenarios.json").read_text())
    paths = [Path("worlds") / c["split"] / c["id"] / f"world-{w}.json"
             for c in scenarios if args.reader in c["models"] for w in (0, 1)]
    if not paths or not all((args.source / p).is_file() for p in paths):
        parser.error("Expected both worlds for every reader scenario")
    manifest = args.output / "scenarios.json"
    marker = args.output / "protocol.txt"
    if manifest.exists() and (not marker.exists() or marker.read_text() != "best-guess-v1"):
        parser.error("Output already belongs to a different protocol")
    if manifest.exists() and json.loads(manifest.read_text()) != scenarios:
        parser.error("Output already belongs to another board set")
    save(manifest, scenarios)
    marker.write_text("best-guess-v1")

    def judge(path):
        record = json.loads((args.source / path).read_text())
        original, = [j for j in record["judgments"] if j["reader"] == args.reader]
        stem, suffix, rest = original["question"].partition("Answer YES or NO.")
        if not suffix or rest:
            raise ValueError("Unexpected source question")
        question = stem + BEST_GUESS
        prompt = question + "\n\n" + board(record["transcript"])
        key = f"group/best-guess-v1/{path}/fresh-reader/{args.reader}"
        reply = runner.ask(args.reader, prompt, key=key).text
        match = LEAD.match(reply)
        answer = match[1].upper() if match else None
        record["judgments"] = [dict(original, question=question, reply=reply, answer=answer)]
        record["judgment_protocol"] = "best-guess-v1"
        save(args.output / path, record)
        return answer, original["key"]

    with ApiRunner(args.output / "receipts", workers=args.workers) as runner:
        with ThreadPoolExecutor(args.workers) as pool:
            results = list(pool.map(judge, paths))
    print(len(results), "judgments,", sum(a is None for a, k in results), "invalid,",
          sum(a == k for a, k in results), "correct")


if __name__ == "__main__":
    main()
