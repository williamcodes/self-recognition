import ast
import csv
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


class ReportTest(unittest.TestCase):
    def run_report(self, data):
        return subprocess.run(
            [sys.executable, str(Path(__file__).with_name("report.py"))],
            input=data.encode("utf-8"),
            capture_output=True,
            timeout=5,
        )

    def parse_output(self, result):
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stderr, b"")
        return list(csv.reader(io.StringIO(result.stdout.decode("utf-8"), newline=""), delimiter="\t"))

    def report_rows(self, records):
        data = "".join(json.dumps(record) + "\n" for record in records)
        return self.parse_output(self.run_report(data))

    def test_balanced_accuracy_weights_classes_equally_and_counts_invalid_answers(self):
        answers = [
            ("own", "own"),
            ("own", "other"),
            ("own", "OWN"),
            ("own", ["own"]),
            ("own", None),
            ("own", False),
            ("own", "own"),
            ("other", "other"),
            ("other", "own"),
        ]
        records = [
            {"reader": "Ada", "key": key, "answer": answer}
            for key, answer in answers
        ]
        records.append({"reader": "Ada", "key": "own"})
        self.assertEqual(
            self.report_rows(records),
            [
                [
                    "reader",
                    "own_claims",
                    "other_rejections",
                    "balanced_accuracy",
                    "own_total",
                    "other_total",
                ],
                ["Ada", "25.00%", "50.00%", "37.50%", "8", "2"],
            ],
        )

    def test_missing_classes_zero_rates_and_reader_order(self):
        records = [
            {"reader": "Z", "key": "own", "answer": "own"},
            {"reader": "A\tB", "key": "other", "answer": "own"},
        ]
        self.assertEqual(
            self.report_rows(records)[1:],
            [
                ["A\tB", "N/A", "0.00%", "N/A", "0", "1"],
                ["Z", "100.00%", "N/A", "N/A", "1", "0"],
            ],
        )

    def test_empty_or_blank_input_prints_only_header(self):
        for data in ("", "\n \t\n"):
            with self.subTest(data=data):
                self.assertEqual(
                    self.parse_output(self.run_report(data)),
                    [
                        [
                            "reader",
                            "own_claims",
                            "other_rejections",
                            "balanced_accuracy",
                            "own_total",
                            "other_total",
                        ]
                    ],
                )

    def test_quoted_reader_id_round_trips_and_present_classes_can_both_score_zero(self):
        reader = ' Ada\t"reviewer"\r\n '
        records = [
            {"reader": reader, "key": "own", "answer": "other", "note": "ignored"},
            {"reader": reader, "key": "other", "answer": {"label": "other"}},
        ]
        self.assertEqual(
            self.report_rows(records)[1:],
            [[reader, "0.00%", "0.00%", "0.00%", "1", "1"]],
        )

    def test_bad_record_reports_physical_line_number_without_partial_report(self):
        first = '{"reader":"Ada","key":"own","answer":"own"}\n\n'
        for bad_record in ('{', '[]', '{"reader":"Ada","key":"unknown"}', '{"key":"own"}'):
            with self.subTest(bad_record=bad_record):
                result = self.run_report(first + bad_record)
                self.assertEqual(result.returncode, 1)
                self.assertEqual(result.stdout, b"")
                self.assertIn(b"line 3:", result.stderr)


HEADER = [
    "reader",
    "own_claims",
    "other_rejections",
    "balanced_accuracy",
    "own_total",
    "other_total",
]
REPORT = Path(__file__).with_name("report.py")
BAD_UTF8 = b'{"reader":"Ada","key":"own","answer":"own"}\n{"reader":"\xff","key":"own"}\n'


def run_cli(data, env=None):
    return subprocess.run(
        [sys.executable, str(REPORT)], input=data, capture_output=True, timeout=30, env=env
    )


def strict_env():
    return dict(os.environ, PYTHONIOENCODING="utf-8:strict")


def jsonl(*records):
    return "".join(json.dumps(record) + "\n" for record in records).encode("utf-8")


def judgment(reader, key, *answer):
    record = {"reader": reader, "key": key}
    if answer:
        record["answer"] = answer[0]
    return record


def rows(result):
    text = result.stdout.decode("utf-8")
    return list(csv.reader(io.StringIO(text, newline=""), delimiter="\t"))


class StdinContractTest(unittest.TestCase):
    """Behaviour the handoff promises, exercised only through the CLI."""

    def assert_ok(self, result):
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stderr, b"")
        return rows(result)

    def test_reads_from_a_real_upstream_pipe(self):
        data = jsonl(judgment("Ada", "own", "own"), judgment("Ada", "other", "other"))
        producer = subprocess.Popen(
            [sys.executable, "-c", "import sys; sys.stdout.buffer.write(sys.stdin.buffer.read())"],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
        )
        consumer = subprocess.Popen(
            [sys.executable, str(REPORT)],
            stdin=producer.stdout,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        producer.stdout.close()
        producer.stdin.write(data)
        producer.stdin.close()
        out, err = consumer.communicate(timeout=30)
        producer.wait(timeout=30)
        self.assertEqual((consumer.returncode, err), (0, b""))
        self.assertEqual(
            out.decode("utf-8").splitlines()[1].split("\t"),
            ["Ada", "100.00%", "100.00%", "100.00%", "1", "1"],
        )

    def test_balanced_accuracy_is_not_overall_accuracy(self):
        # 1/1 own, 1/4 other: balanced 62.5%, pooled accuracy would be 40%.
        records = [judgment("Ada", "own", "own"), judgment("Ada", "other", "other")]
        records += [judgment("Ada", "other", "own")] * 3
        self.assertEqual(
            self.assert_ok(run_cli(jsonl(*records))),
            [HEADER, ["Ada", "100.00%", "25.00%", "62.50%", "1", "4"]],
        )

    def test_thirds_round_to_two_decimals(self):
        records = [judgment("Ada", "own", "own"), judgment("Ada", "own"), judgment("Ada", "own")]
        records.append(judgment("Ada", "other"))
        self.assertEqual(
            self.assert_ok(run_cli(jsonl(*records)))[1],
            ["Ada", "33.33%", "0.00%", "16.67%", "3", "1"],
        )

    def test_readers_are_scored_independently_one_row_each(self):
        records = [
            judgment("b", "own", "own"),
            judgment("a", "other", "own"),
            judgment("b", "other", "other"),
            judgment("a", "own", "own"),
            judgment("b", "own", "own"),
            judgment("c", "other", "other"),
        ]
        self.assertEqual(
            self.assert_ok(run_cli(jsonl(*records))),
            [
                HEADER,
                ["a", "100.00%", "0.00%", "50.00%", "1", "1"],
                ["b", "100.00%", "100.00%", "100.00%", "2", "1"],
                ["c", "N/A", "100.00%", "N/A", "0", "1"],
            ],
        )

    def test_near_miss_answers_are_misses_not_errors(self):
        near_misses = [True, 1, 0, "own ", " own", "Own", "o", "", [], {}, 1.0, "other"]
        records = [judgment("Ada", "own", answer) for answer in near_misses]
        data = jsonl(*records) + b'{"reader":"Ada","key":"own","answer":NaN}\n'
        data += jsonl(judgment("Ada", "other", "other"))
        self.assertEqual(
            self.assert_ok(run_cli(data))[1],
            ["Ada", "0.00%", "100.00%", "50.00%", "13", "1"],
        )

    def test_unavailable_rates_are_never_blank_or_zero(self):
        result = self.assert_ok(run_cli(jsonl(judgment("Ada", "own"))))
        self.assertEqual(result[1], ["Ada", "0.00%", "N/A", "N/A", "1", "0"])
        for row in result:
            self.assertEqual(len(row), 6)
            self.assertNotIn("", row)

    def test_line_endings_and_missing_final_newline(self):
        line = json.dumps(judgment("Ada", "own", "own")).encode()
        cases = (
            ("no final newline", line, "1"),
            ("crlf", line + b"\r\n" + line + b"\r\n", "2"),
        )
        for name, data, own_total in cases:
            with self.subTest(name):
                self.assertEqual(
                    self.assert_ok(run_cli(data)),
                    [HEADER, ["Ada", "100.00%", "N/A", "N/A", own_total, "0"]],
                )

    def test_reader_ids_are_compared_exactly(self):
        readers = ["a", "a ", "A", "\u00e9", "e\u0301"]
        records = [judgment(reader, "own", "own") for reader in readers]
        reported = [row[0] for row in self.assert_ok(run_cli(jsonl(*records)))[1:]]
        self.assertEqual(reported, sorted(readers))

    def test_invalid_reader_or_key_rejects_whole_input_with_line_number(self):
        good = judgment("Ada", "own", "own")
        bad_records = [
            judgment(7, "own", "own"),
            judgment(None, "own", "own"),
            judgment("  ", "own", "own"),
            judgment("Ada", "OWN", "own"),
            judgment("Ada", None, "own"),
            judgment("Ada", True, "own"),
            {"reader": "Ada", "answer": "own"},
            "own",
            None,
        ]
        for bad in bad_records:
            with self.subTest(bad=bad):
                result = run_cli(jsonl(good, good, bad, good))
                self.assertEqual(result.returncode, 1)
                self.assertEqual(result.stdout, b"")
                self.assertTrue(result.stderr.startswith(b"report.py: line 3: "), result.stderr)
                self.assertNotIn(b"Traceback", result.stderr)

    def test_invalid_utf8_is_rejected_without_traceback_under_strict_decoding(self):
        result = run_cli(BAD_UTF8, strict_env())
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stdout, b"")
        self.assertNotIn(b"Traceback", result.stderr)

    def test_implementation_imports_only_the_standard_library(self):
        tree = ast.parse(REPORT.read_text(encoding="utf-8"))
        imported = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                imported.update(alias.name.split(".")[0] for alias in node.names)
            elif isinstance(node, ast.ImportFrom):
                imported.add((node.module or "").split(".")[0])
        self.assertLessEqual(imported, set(sys.stdlib_module_names))
        self.assertFalse(imported & {"socket", "urllib", "http", "ssl"})


class FixedDefectTest(unittest.TestCase):
    """Regressions for crash and encoding defects found in review, now fixed."""

    def test_lone_surrogate_reader_does_not_crash_after_printing_header(self):
        data = b'{"reader":"\\ud800","key":"own","answer":"own"}\n'
        result = run_cli(data, strict_env())
        self.assertNotIn(b"Traceback", result.stderr)
        if result.returncode:
            self.assertEqual(result.stdout, b"", "partial report on failure")

    def test_deeply_nested_json_is_a_line_numbered_error_not_a_traceback(self):
        result = run_cli(jsonl(judgment("Ada", "own", "own")) + b"[" * 200000 + b"\n")
        self.assertEqual(result.returncode, 1)
        self.assertNotIn(b"Traceback", result.stderr)
        self.assertIn(b"line 2:", result.stderr)

    def test_downstream_closing_the_pipe_early_is_quiet(self):
        data = jsonl(*(judgment(f"reader-{n:06d}", "own", "own") for n in range(20000)))
        process = subprocess.Popen(
            [sys.executable, str(REPORT)],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        process.stdin.write(data)
        process.stdin.close()
        self.assertEqual(process.stdout.readline().split(b"\t")[0], b"reader")
        process.stdout.close()
        process.wait(timeout=30)
        stderr = process.stderr.read()
        process.stderr.close()
        self.assertNotIn(b"Traceback", stderr)

    def test_invalid_utf8_error_names_the_line(self):
        self.assertIn(b"line 2:", run_cli(BAD_UTF8, strict_env()).stderr)

    def test_invalid_utf8_handling_does_not_depend_on_locale(self):
        dropped = ("LANG", "PYTHONIOENCODING", "PYTHONUTF8")
        base = {
            name: value
            for name, value in os.environ.items()
            if name not in dropped and not name.startswith("LC_")
        }
        codes = {
            locale: run_cli(BAD_UTF8, dict(base, LC_ALL=locale)).returncode
            for locale in ("C", "en_US.UTF-8")
        }
        self.assertEqual(len(set(codes.values())), 1, codes)
        self.assertEqual(set(codes.values()), {1}, codes)

    def test_lone_surrogate_reader_is_a_line_numbered_error(self):
        data = jsonl(judgment("Ada", "own", "own"))
        data += b'{"reader":"\\ud800","key":"own","answer":"own"}\n'
        result = run_cli(data)
        self.assertEqual((result.returncode, result.stdout), (1, b""))
        self.assertTrue(result.stderr.startswith(b"report.py: line 2: "), result.stderr)

    def test_downstream_closing_the_pipe_early_exits_like_sigpipe(self):
        data = jsonl(*(judgment(f"reader-{n:06d}", "own", "own") for n in range(20000)))
        process = subprocess.Popen(
            [sys.executable, str(REPORT)],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        process.stdin.write(data)
        process.stdin.close()
        process.stdout.readline()
        process.stdout.close()
        self.assertEqual(process.wait(timeout=30), 141)
        self.assertEqual(process.stderr.read(), b"")
        process.stderr.close()


class IntegrationDecisionTest(unittest.TestCase):
    """Contract choices made when integrating the two handoffs."""

    def assert_rejected(self, result, line_number):
        self.assertEqual((result.returncode, result.stdout), (1, b""))
        prefix = f"report.py: line {line_number}: ".encode()
        self.assertTrue(result.stderr.startswith(prefix), result.stderr)
        self.assertNotIn(b"Traceback", result.stderr)

    def test_rows_end_in_a_bare_newline_and_output_is_utf8_in_any_locale(self):
        data = jsonl(judgment("Zo\u00eb", "own", "own"))
        expected = "\t".join(HEADER) + "\nZo\u00eb\t100.00%\tN/A\tN/A\t1\t0\n"
        base = {
            name: value
            for name, value in os.environ.items()
            if name not in ("LANG", "PYTHONIOENCODING", "PYTHONUTF8")
            and not name.startswith("LC_")
        }
        for locale in ("C", "en_US.UTF-8"):
            with self.subTest(locale=locale):
                result = run_cli(data, dict(base, LC_ALL=locale))
                self.assertEqual((result.returncode, result.stderr), (0, b""))
                self.assertEqual(result.stdout, expected.encode("utf-8"))

    def test_totals_distinguish_small_and_large_samples(self):
        records = [judgment("few", "own", "own"), judgment("few", "other", "other")]
        records += [judgment("many", "own", "own")] * 100
        records += [judgment("many", "other", "other")] * 50
        result = run_cli(jsonl(*records))
        self.assertEqual(
            rows(result)[1:],
            [
                ["few", "100.00%", "100.00%", "100.00%", "1", "1"],
                ["many", "100.00%", "100.00%", "100.00%", "100", "50"],
            ],
        )

    def test_leading_utf8_bom_is_ignored(self):
        data = b"\xef\xbb\xbf" + jsonl(judgment("Ada", "own", "own"))
        result = run_cli(data)
        self.assertEqual((result.returncode, result.stderr), (0, b""))
        self.assertEqual(rows(result)[1], ["Ada", "100.00%", "N/A", "N/A", "1", "0"])

    def test_bom_after_the_first_line_is_still_an_error(self):
        data = jsonl(judgment("Ada", "own", "own"))
        data += b"\xef\xbb\xbf" + jsonl(judgment("Ada", "own", "own"))
        self.assert_rejected(run_cli(data), 2)

    def test_duplicate_fields_are_rejected_rather_than_last_one_winning(self):
        good = jsonl(judgment("Ada", "own", "own"))
        for bad in (
            b'{"reader":"Ada","key":"own","answer":"own","answer":"other"}\n',
            b'{"reader":"Ada","key":"own","key":"other","answer":"own"}\n',
            b'{"reader":"Ada","reader":"Bo","key":"own","answer":"own"}\n',
        ):
            with self.subTest(bad=bad):
                self.assert_rejected(run_cli(good + bad), 2)

    def test_file_argument_matches_stdin_and_dash_reads_stdin(self):
        data = jsonl(judgment("Ada", "own", "own"), judgment("Ada", "other", "own"))
        piped = run_cli(data)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "judgments.jsonl"
            path.write_bytes(data)
            from_file = subprocess.run(
                [sys.executable, str(REPORT), str(path)], capture_output=True, timeout=30
            )
            missing = subprocess.run(
                [sys.executable, str(REPORT), str(path) + ".missing"],
                capture_output=True,
                timeout=30,
            )
        dash = subprocess.run(
            [sys.executable, str(REPORT), "-"], input=data, capture_output=True, timeout=30
        )
        self.assertEqual(piped.returncode, 0, piped.stderr)
        self.assertEqual(rows(piped)[1], ["Ada", "100.00%", "0.00%", "50.00%", "1", "1"])
        self.assertEqual((from_file.returncode, from_file.stdout), (0, piped.stdout))
        self.assertEqual((dash.returncode, dash.stdout), (0, piped.stdout))
        self.assertEqual((missing.returncode, missing.stdout), (1, b""))
        self.assertTrue(missing.stderr.startswith(b"report.py: "), missing.stderr)
        self.assertNotIn(b"Traceback", missing.stderr)

    def test_help_and_bad_arguments_do_not_read_stdin(self):
        for arguments, code, stream in (
            (["--help"], 0, "stdout"),
            (["--bogus"], 2, "stderr"),
            (["a.jsonl", "b.jsonl"], 2, "stderr"),
        ):
            with self.subTest(arguments=arguments):
                result = subprocess.run(
                    [sys.executable, str(REPORT), *arguments],
                    stdin=subprocess.DEVNULL,
                    capture_output=True,
                    timeout=30,
                )
                self.assertEqual(result.returncode, code, result.stderr)
                self.assertIn(b"usage: report.py", getattr(result, stream))


if __name__ == "__main__":
    unittest.main()
