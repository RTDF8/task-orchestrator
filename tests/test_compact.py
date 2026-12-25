"""Exercise the local log preview with synthetic pipe and file input."""

from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest


SCRIPT = Path(__file__).resolve().parents[1] / "task-orchestrator" / "scripts" / "compact.py"


class CompactTests(unittest.TestCase):
    def run_tool(self, *args, data=b""):
        return subprocess.run(
            [sys.executable, "-I", "-B", str(SCRIPT), *map(str, args)],
            input=data, capture_output=True, timeout=15,
        )

    def preview(self, data, *args):
        result = self.run_tool(*args, data=data)
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout.decode("utf-8")

    def test_pipe_keeps_late_errors_and_context_within_character_budget(self):
        log = "INFO heartbeat \u2713\n" * 240
        log += "\n".join(f"INFO stage {i} passed (0 failures)" for i in range(60))
        log += "\nRunning retry test\n\x1b[31mERROR: got 503\x1b[0m\nExpected 200\n"
        raw = log.encode("utf-8")
        result = self.preview(raw, "--chars", 400)
        self.assertLessEqual(len(result), 400)
        self.assertIn(f"scanned_bytes={len(raw)}", result)
        self.assertIn("INFO heartbeat \u2713 [x240]", result)
        self.assertIn("Running retry test\n302 | ERROR: got 503\n303 | Expected 200", result)
        self.assertNotIn("\x1b", result)
        self.assertIn("[truncated: output limit]", result)
        counts = dict(re.findall(r"(\w+)=(\d+)", result.splitlines()[-1]))
        self.assertEqual(int(counts["lines"]), sum(int(counts[key]) for key in ("shown", "repeats", "omitted", "blank")))

    def test_removes_common_credentials_before_grouping(self):
        secrets = ("test-only-one", "test-only-two", "sample with spaces", "sample-bearer-value",
                   "fake-cookie-value", "sample-user:sample-pass", "mock-only-credential",
                   "ghp_abcdefghijklmnopqrstuvwxyz0000", "example-private-key-body")
        input_log = (
            f"DEBUG DB_PASSWORD={secrets[0]}\nDEBUG DB_PASSWORD={secrets[1]}\n"
            f'{{"api_key": "{secrets[2]}"}}\nAuthorization: Bearer {secrets[3]}\n'
            f"Cookie: sid={secrets[4]}\nhttps://{secrets[5]}@example.invalid/build\n"
            f"https://{secrets[6]}@example.invalid/build\n{secrets[7]}\n"
            f"-----BEGIN TEST PRIVATE KEY-----\n{secrets[8]}\n-----END TEST PRIVATE KEY-----\n"
            "INFO INFO harmless\n"
        )
        result = self.preview(input_log.encode("utf-8"))
        for value in secrets:
            self.assertNotIn(value, result)
        self.assertIn("DB_PASSWORD=[REDACTED] [x2]", result)
        self.assertIn("https://[REDACTED]@example.invalid/build [x2]", result)
        self.assertIn("[REDACTED PRIVATE KEY] [x3]", result)
        self.assertIn("redactions=11", result)
        self.assertIn("INFO INFO harmless", result)
        self.assertNotIn("truncated", result)

    def test_local_file_matches_pipe_and_only_repetitions_do_not_mark_truncation(self):
        raw = b"INFO no errors\r\n" * 5 + b"\r\nDONE\r\n"
        piped = self.preview(raw)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "test output.log"
            path.write_bytes(raw)
            from_file = self.run_tool(path)
        self.assertEqual(from_file.returncode, 0, from_file.stderr)
        self.assertEqual(from_file.stdout.decode("utf-8"), piped)
        self.assertIn("INFO no errors [x5]", piped)
        self.assertIn("lines=7 shown=2 repeats=4 omitted=0 blank=1", piped)
        self.assertNotIn("truncated", piped)

    def test_scan_bound_discards_incomplete_line_and_marks_truncation(self):
        raw = b"ERROR: test failure\n" + b"marker-outside-complete-line " + b"z" * (4 * 1024 * 1024)
        result = self.preview(raw)
        self.assertNotIn("marker-outside-complete-line", result)
        self.assertIn("ERROR: test failure", result)
        self.assertIn("[truncated: scan limit]", result)
        self.assertIn("scanned_bytes=4194304 lines=1", result)

    def test_clips_a_long_error_after_redaction(self):
        raw = b"ERROR: password=example-fake-value " + b"x" * 3000 + b"\n"
        result = self.preview(raw, "--chars", 256)
        self.assertLessEqual(len(result), 256)
        self.assertIn("ERROR: password=[REDACTED]", result)
        self.assertNotIn("example-fake-value", result)
        self.assertIn("[truncated: output limit]", result)
        self.assertIn("clipped=1", result)

    def test_rejects_binary_input_and_out_of_range_output_budgets(self):
        binary = self.run_tool(data=b"\x00potentially sensitive bytes")
        self.assertNotEqual(binary.returncode, 0)
        self.assertEqual(binary.stdout, b"")
        self.assertNotIn(b"potentially sensitive", binary.stderr)
        for char_limit in (255, 100001):
            with self.subTest(char_limit=char_limit):
                result = self.run_tool("--chars", char_limit)
                self.assertNotEqual(result.returncode, 0)


if __name__ == "__main__":
    unittest.main()
