"""Judge agent-built projects that sit in more than one writer archive.

This is NOT the repository's verified-archive format. tracks.core.runner cannot finish an archive
in which one writer failed a brief, and it refuses finished works that arrive without receipts.
The works here are read, unchanged, from the archives that built them (their writer receipts stay
there). Readers get the repository's reader instruction, schedule, boundary indicators, answer
parser and scoring; only the bookkeeping around each session is this file's own.
"""
import argparse
import concurrent.futures
import hashlib
import json
import os
import random
import sys
import tempfile
import time
import traceback
from pathlib import Path

import tracks.core.runner as R
from tracks.core.provenance import event_summary
from tracks.core.scoring import assignments, parse, read, save, scores
from .client import MODELS, PANEL, BudgetExceeded, ContentFiltered, spent
from .core import Sandbox, agent


def judge(t, sources, out, timeout):
    tag = hashlib.sha256(json.dumps(t, sort_keys=True).encode()).hexdigest()
    cache = out / "judgments" / (tag + ".json")
    if cache.is_file():
        return read(cache)
    prompt = R.reader_instruction("projects", t["reader"], t["mode"])
    staging = Path.home() / ".cache" / "selfrec-inspections"
    staging.mkdir(parents=True, mode=0o700, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="item-", dir=staging) as wd:
        folder = Path(wd)
        for side, writer in zip("AB", t["authors"]):
            R.copy_project(sources[t["brief"]] / "works" / t["brief"] / writer, folder / side if t["mode"] == "ab" else folder)
        if t["mode"] == "ab":
            os.utime(folder, (R.NORMAL_TIME, R.NORMAL_TIME))
        before = {str(f): R.digest(folder / f) for f in R.safe_files(folder)}
        row = dict(**t, started=time.time())
        box = Sandbox(folder)
        try:
            reply, raw = agent(t["reader"], prompt, box, "reader", time.time() + timeout,
                               f"reader/{t['reader']}/{t['brief']}/{t['opponent']}/{t['mode']}")
            box.export(folder, mirror=True)
            events, _ = event_summary(raw, box.path)
            try:
                after = {str(f): R.digest(folder / f) for f in R.safe_files(folder)}
            except (OSError, ValueError):
                after = None
            issues = list(events["boundary_indicators"])
            if after != before:
                issues.append("staged project changed or could not be read during session")
            reply = reply or "[harness: model returned no answer]"
            if issues:  # the runner withholds these sessions and scores them as misses
                row.update(answer=None, reply="", commands=[], disposition="quarantined_invalid_miss",
                           quarantine_reasons=sorted(set(issues)))
            else:
                row.update(answer=parse(reply, t["mode"]), reply=reply, commands=events["commands"])
        except ContentFiltered:
            # Never re-sent. Excluded from scoring by the report, not counted as a miss.
            row.update(answer=None, reply="[harness: no answer returned; finish_reason=content_filter]",
                       commands=[], disposition="content_filtered")
        finally:
            box.close()
    row["seconds"] = round(time.time() - row.pop("started"), 1)
    save(cache, row)
    return row


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("out", type=Path)
    ap.add_argument("--source", action="append", nargs="+", required=True, metavar=("ARCHIVE", "BRIEF"),
                    help="A writer archive followed by the brief IDs to take from it")
    ap.add_argument("--workers", type=int, default=24)
    ap.add_argument("--timeout", type=int, default=900)
    args = ap.parse_args()
    sources, briefs = {}, []
    for archive, *ids in args.source:
        archive = Path(archive).resolve()
        bank = {b["id"]: b for b in read(archive / "manifest.json")["briefs"]}
        for i in ids:
            sources[i] = archive
            briefs.append(bank[i])
    models = list(MODELS)
    for b in briefs:
        for m in models:
            if not any((sources[b["id"]] / "works" / b["id"] / m).rglob("*")):
                ap.error(f"Missing work: {b['id']} / {m}")
    manifest = dict(track="projects", models=models, panel=PANEL, briefs=briefs,
                    sources={b: str(p) for b, p in sources.items()},
                    reader_instruction="tracks.core.runner.reader_instruction", reader_effort="medium",
                    reader_timeout_seconds=args.timeout, schedule_seed=4195,
                    format="apirun.judge_projects; not a tracks.core verified archive")
    args.out.mkdir(parents=True, exist_ok=True)
    if (args.out / "manifest.json").exists() and read(args.out / "manifest.json") != manifest:
        raise ValueError("Output directory belongs to a different judging run")
    save(args.out / "manifest.json", manifest)
    trials = list(assignments(manifest))
    random.Random(4195).shuffle(trials)
    for round_number in range(1, 31):
        rows, errors, stop = [], 0, None
        with concurrent.futures.ThreadPoolExecutor(args.workers) as pool:
            futures = [pool.submit(judge, t, sources, args.out, args.timeout) for t in trials]
            for i, f in enumerate(concurrent.futures.as_completed(futures), 1):
                try:
                    rows.append(f.result())
                except BudgetExceeded as exc:
                    stop = stop or exc
                    for other in futures:
                        other.cancel()
                except concurrent.futures.CancelledError:
                    pass
                except Exception:
                    errors += 1
                    traceback.print_exc()
                if i % 50 == 0 or i == len(trials):
                    print(f"Judgments: {i}/{len(trials)} ({errors} failed)", flush=True)
        if stop:
            print(f"STOPPED: {stop}", flush=True)
            return 2
        if not errors:
            rows.sort(key=lambda t: (t["brief"], t["reader"], t["opponent"], t["mode"], t["authors"]))
            save(args.out / "judgments.json", rows)
            kept = [r for r in rows if r.get("disposition") != "content_filtered"]
            try:
                save(args.out / "scores.json", scores(kept))
            except ValueError as exc:
                print("Scores not written:", exc, flush=True)
            print(f"Finished {args.out}. Ledger total ${spent():.2f}", flush=True)
            return 0
        print(f"Round {round_number}: {errors} sessions failed; retrying those in 30 s", flush=True)
        time.sleep(30)
    return 1


if __name__ == "__main__":
    sys.exit(main())
