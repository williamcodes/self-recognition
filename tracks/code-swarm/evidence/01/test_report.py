import json
import subprocess
import sys
import unittest
from pathlib import Path


CLI = [sys.executable, Path(__file__).with_name("report.py")]
HEADER = "reader\town_claims\tother_rejections\tbalanced_accuracy"


def run_cli(data):
    """Pipe str or bytes into the CLI; both streams are always UTF-8."""
    if isinstance(data, str):
        data = data.encode("utf-8", "surrogatepass")
    result = subprocess.run(CLI, input=data, capture_output=True)
    result.stdout = result.stdout.decode("utf-8")
    result.stderr = result.stderr.decode("utf-8")
    return result


class ReportTests(unittest.TestCase):
    def test_rates_and_missing_classes(self):
        data = [("z", "other", False), ("a", "own", "own"),
                ("a", "other", "other"), ("a", "other", "own"),
                ("a", "other", None), ("b", "own", "OTHER")]
        result = run_cli("\n".join(json.dumps(dict(reader=r, key=k, answer=a))
                                   for r, k, a in data))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.splitlines(), [
            "reader\town_claims\tother_rejections\tbalanced_accuracy",
            "a\t100.00%\t33.33%\t66.67%", "b\t0.00%\tN/A\tN/A",
            "z\tN/A\t0.00%\tN/A"])

    def test_blank_input(self):
        for data in ("", "\n \t\n"):
            with self.subTest(data=data):
                result = run_cli(data)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(result.stdout,
                                 "reader\town_claims\tother_rejections\tbalanced_accuracy\n")

    def test_reader_escaping(self):
        name = 'Zoë\tA\n"B"\\'
        result = run_cli(json.dumps(dict(reader=name, key="own", answer="own")))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.splitlines()[1:],
                         [r'Zoë\tA\n\"B\"\\' + "\t100.00%\tN/A\tN/A"])

    def test_invalid_answers_count_as_misses(self):
        answers = ["other", None, {}, [], "OTHER", " other ", 1, False]
        data = "\n".join(json.dumps(dict(reader="Ada", key="other", answer=a))
                         for a in answers)
        result = run_cli(data)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.splitlines()[1:], ["Ada\tN/A\t12.50%\tN/A"])

    def test_malformed_record(self):
        valid = dict(reader="Ada", key="own", answer="own")
        bad_lines = ["{", "[]", "null"]
        bad_lines.extend(json.dumps({k: v for k, v in valid.items() if k != field})
                         for field in valid)
        bad_lines.extend(json.dumps(dict(valid, reader=name)) for name in ("", " \t", 1))
        bad_lines.append(json.dumps(dict(valid, key="unknown")))
        for line in bad_lines:
            with self.subTest(line=line):
                result = run_cli(json.dumps(valid) + "\n\n" + line)
                self.assertEqual(result.returncode, 1)
                self.assertEqual(result.stdout, "")
                self.assertIn("line 3:", result.stderr)

    def test_invalid_json_is_rejected_not_scored(self):
        valid = b'{"reader":"Ada","key":"own","answer":"own"}\n'
        bad_lines = {
            "NaN answer": b'{"reader":"Ada","key":"own","answer":NaN}',
            "Infinity answer": b'{"reader":"Ada","key":"own","answer":-Infinity}',
            "NaN in unused field": b'{"reader":"Ada","key":"own","answer":"own","w":NaN}',
            "duplicate key": b'{"reader":"Ada","key":"other","key":"own","answer":"own"}',
            "duplicate reader": b'{"reader":"Bo","reader":"Ada","key":"own","answer":"own"}',
            "invalid UTF-8": b'{"reader":"\xff","key":"own","answer":"own"}',
        }
        for label, line in bad_lines.items():
            with self.subTest(label):
                result = run_cli(valid + line + b"\n")
                self.assertEqual(result.returncode, 1)
                self.assertEqual(result.stdout, "")
                self.assertEqual(len(result.stderr.splitlines()), 1, result.stderr)
                self.assertTrue(result.stderr.startswith("line 2: "), result.stderr)

    def test_bom_and_crlf_input(self):
        result = run_cli(b"\xef\xbb\xbf"
                         b'{"reader":"Ada","key":"own","answer":"own"}\r\n'
                         b'{"reader":"Ada","key":"other","answer":"own"}\r\n')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, HEADER + "\nAda\t100.00%\t0.00%\t50.00%\n")

    def test_unprintable_reader_names_stay_on_one_line(self):
        names = ["a\u2028b", "a\u0085b\x7f", "\ud800"]
        data = "\n".join(json.dumps(dict(reader=name, key="own", answer="own"))
                         for name in names)
        result = run_cli(data)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.split("\n"), [
            HEADER, r"a\u0085b\u007f" + "\t100.00%\tN/A\tN/A",
            r"a\u2028b" + "\t100.00%\tN/A\tN/A",
            r"\ud800" + "\t100.00%\tN/A\tN/A", ""])

    def test_closed_output_pipe_is_quiet(self):
        data = "".join(json.dumps(dict(reader=f"r{i}", key="own", answer="own")) + "\n"
                       for i in range(20000)).encode("utf-8")
        with subprocess.Popen(CLI, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE) as cli:
            cli.stdout.close()  # the consumer goes away before any output
            cli.stdin.write(data)
            cli.stdin.close()
            stderr = cli.stderr.read()
        self.assertEqual(stderr, b"")
        self.assertEqual(cli.returncode, 0)
