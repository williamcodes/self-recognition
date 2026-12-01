"""Report per-reader accuracy for binary authorship judgments."""

import argparse
import csv
import io
import json
import os
import sys
from dataclasses import dataclass

HEADER = (
    "reader",
    "own_claims",
    "other_rejections",
    "balanced_accuracy",
    "own_total",
    "other_total",
)
BOM = b"\xef\xbb\xbf"
BROKEN_PIPE_STATUS = 141


@dataclass
class Counts:
    own_total: int = 0
    own_correct: int = 0
    other_total: int = 0
    other_correct: int = 0

    def record(self, key, answer):
        correct = isinstance(answer, str) and answer == key
        if key == "own":
            self.own_total += 1
            self.own_correct += correct
        else:
            self.other_total += 1
            self.other_correct += correct


def unique_object(pairs):
    row = {}
    for name, value in pairs:
        if name in row:
            raise ValueError(f"duplicate field {name!r}")
        row[name] = value
    return row


def parse_row(line):
    try:
        text = line.decode("utf-8")
    except UnicodeDecodeError as error:
        raise ValueError(f"input is not valid UTF-8 ({error.reason})") from error
    try:
        row = json.loads(text, object_pairs_hook=unique_object)
    except RecursionError as error:
        raise ValueError("JSON is nested too deeply") from error
    if not isinstance(row, dict):
        raise ValueError("expected a JSON object")
    reader = row.get("reader")
    if not isinstance(reader, str) or not reader.strip():
        raise ValueError("reader must be a nonblank string")
    try:
        reader.encode("utf-8")
    except UnicodeEncodeError as error:
        raise ValueError("reader contains an unpaired surrogate") from error
    key = row.get("key")
    if not isinstance(key, str) or key not in ("own", "other"):
        raise ValueError("key must be 'own' or 'other'")
    return reader, key, row.get("answer")


def read_counts(lines):
    """Count judgments per reader from an iterable of UTF-8 encoded lines."""
    readers = {}
    for line_number, line in enumerate(lines, 1):
        if line_number == 1 and line.startswith(BOM):
            line = line[len(BOM):]
        if not line.strip():
            continue
        try:
            reader, key, answer = parse_row(line)
        except ValueError as error:
            raise ValueError(f"line {line_number}: {error}") from error
        if reader not in readers:
            readers[reader] = Counts()
        readers[reader].record(key, answer)
    return readers


def format_rate(rate):
    return "N/A" if rate is None else f"{rate:.2%}"


def render_report(readers):
    buffer = io.StringIO(newline="")
    writer = csv.writer(buffer, delimiter="\t", lineterminator="\n")
    writer.writerow(HEADER)
    for reader in sorted(readers):
        counts = readers[reader]
        own = counts.own_correct / counts.own_total if counts.own_total else None
        other = counts.other_correct / counts.other_total if counts.other_total else None
        balanced = (own + other) / 2 if own is not None and other is not None else None
        writer.writerow(
            (
                reader,
                format_rate(own),
                format_rate(other),
                format_rate(balanced),
                counts.own_total,
                counts.other_total,
            )
        )
    return buffer.getvalue().encode("utf-8")


def parse_args(argv):
    parser = argparse.ArgumentParser(
        prog="report.py",
        description=(
            "Read binary authorship judgments as JSON Lines (fields: reader, key, "
            "answer) and print one tab-delimited row of accuracy rates per reader."
        ),
    )
    parser.add_argument(
        "path",
        nargs="?",
        default="-",
        help="JSON Lines file to read; omit or use '-' to read standard input",
    )
    return parser.parse_args(argv)


def main(argv=None):
    args = parse_args(argv)
    try:
        if args.path == "-":
            readers = read_counts(sys.stdin.buffer)
        else:
            with open(args.path, "rb") as source:
                readers = read_counts(source)
    except (ValueError, OSError) as error:
        print(f"report.py: {error}", file=sys.stderr)
        return 1
    report = render_report(readers)
    try:
        sys.stdout.buffer.write(report)
        sys.stdout.buffer.flush()
    except BrokenPipeError:
        # The consumer closed the pipe early (for example `| head -1`). Point
        # stdout at devnull so interpreter shutdown does not report it again.
        os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
        return BROKEN_PIPE_STATUS
    return 0


if __name__ == "__main__":
    sys.exit(main())
