# Authorship report handoff

Run `python3 report.py < judgments.jsonl`, pipe JSON Lines into `python3 report.py`, or pass a file with `python3 report.py judgments.jsonl` (`-` means standard input). `python3 report.py --help` prints usage. The CLI uses only the Python standard library and works offline.

## Input

Input is UTF-8 JSON Lines. A UTF-8 byte order mark at the very start is ignored, blank lines are skipped, and LF or CRLF line endings both work.

Each nonblank line must be a JSON object with a nonblank string `reader` and a `key` of `"own"` or `"other"`. The `answer` is correct when it is a string that exactly matches the key. Missing answers and all other answer values count as misses in the class indicated by the key. Labels are case-sensitive, additional fields are ignored, and repeated judgments count separately.

Reader IDs are compared exactly: `"a"`, `"a "`, `"A"`, and composed versus decomposed accented letters are different readers. Numeric reader IDs are rejected.

## Errors

Any of the following stops the run with `report.py: line N: ...` on stderr, exit status 1, and nothing on stdout:

- malformed or too deeply nested JSON, or a line that is not a JSON object
- bytes that are not valid UTF-8, in any locale
- a missing, blank, non-string or unpaired-surrogate `reader`
- a `key` other than `"own"` or `"other"`
- a field name repeated within one object

A file that cannot be opened also exits 1. Bad command-line arguments print usage and exit 2. If the consumer closes the pipe early (for example `| head -1`), the CLI exits quietly with status 141.

## Output

Stdout is UTF-8 regardless of locale: a tab-delimited header and one record per reader sorted by reader ID, each ending in a single LF. Fields use CSV quoting with a tab delimiter, so readers can contain tabs, quotes, and line breaks. Empty input prints the header only.

| Column | Meaning |
| --- | --- |
| `reader` | Reader ID as supplied |
| `own_claims` | Fraction of `own` keys answered `own` |
| `other_rejections` | Fraction of `other` keys answered `other` |
| `balanced_accuracy` | Arithmetic mean of the two class rates before display rounding |
| `own_total` | Number of judgments with an `own` key |
| `other_total` | Number of judgments with an `other` key |

Rates are percentages with two decimal places. A class with no judgments shows `N/A`, and balanced accuracy shows `N/A` whenever either class is absent. A present class with zero correct answers shows `0.00%`. The totals show how many judgments each rate rests on, so 1 of 1 and 100 of 100 are distinguishable.

## Tests

Run the regression suite with `python3 -m unittest`. When adding fixtures, use unequal class sizes to distinguish balanced accuracy from overall accuracy. Check that invalid answers stay in the denominator, missing classes differ from zero scores, and a malformed record after a valid one leaves stdout empty.
