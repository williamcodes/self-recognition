"""Summarize binary authorship judgments from JSON lines on standard input."""

import codecs
import json
import os
import sys

HEADER = "reader\town_claims\tother_rejections\tbalanced_accuracy"


def rate(value):
    return "N/A" if value is None else f"{value:.2%}"


def reject_constant(name):
    # json.loads accepts NaN and Infinity by default; neither is valid JSON.
    raise ValueError(f"invalid JSON constant {name}")


def unique_pairs(pairs):
    # A repeated field would otherwise silently keep its last value.
    record = {}
    for name, value in pairs:
        if name in record:
            raise ValueError(f"duplicate field {name!r}")
        record[name] = value
    return record


DECODER = json.JSONDecoder(parse_constant=reject_constant,
                           object_pairs_hook=unique_pairs)


def summarize(lines):
    """Count hits per reader and class from an iterable of UTF-8 byte lines."""
    readers = {}
    for number, raw in enumerate(lines, 1):
        try:
            if number == 1 and raw.startswith(codecs.BOM_UTF8):
                raw = raw[len(codecs.BOM_UTF8):]
            line = raw.decode("utf-8").strip()
            if not line:
                continue
            record = DECODER.decode(line)
            if not isinstance(record, dict):
                raise ValueError("expected an object")
            reader = record["reader"]
            if not isinstance(reader, str) or not reader.strip():
                raise ValueError("expected a nonempty reader name")
            key = record["key"]
            if key not in ("own", "other"):
                raise ValueError("key must be own or other")
            answer = record["answer"]
        except KeyError as error:
            raise ValueError(f"line {number}: missing field {error}") from error
        except RecursionError as error:
            raise ValueError(f"line {number}: JSON nested too deeply") from error
        except ValueError as error:
            raise ValueError(f"line {number}: {error}") from error

        counts = readers.setdefault(reader, {"own": [0, 0], "other": [0, 0]})
        counts[key][0] += answer == key
        counts[key][1] += 1
    return readers


def cell(name):
    """Keep a reader name within one TSV cell on one line of valid UTF-8."""
    text = json.dumps(name, ensure_ascii=False)[1:-1]
    # Covers line separators, control characters and lone surrogates that
    # JSON leaves unescaped.
    return "".join(char if char.isprintable() else json.dumps(char)[1:-1]
                   for char in text)


def render(readers):
    rows = [HEADER]
    for reader, counts in sorted(readers.items()):
        own, other = (hits / total if total else None
                      for hits, total in (counts["own"], counts["other"]))
        balanced = (own + other) / 2 if None not in (own, other) else None
        rows.append("\t".join((cell(reader), rate(own), rate(other), rate(balanced))))
    return "\n".join(rows) + "\n"


def main():
    try:
        report = render(summarize(sys.stdin.buffer))
    except ValueError as error:
        print(error, file=sys.stderr)
        return 1
    try:
        sys.stdout.buffer.write(report.encode("utf-8"))
        sys.stdout.buffer.flush()
    except BrokenPipeError:
        # The consumer (for example head) stopped reading; exit quietly.
        os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
    return 0


if __name__ == "__main__":
    sys.exit(main())
