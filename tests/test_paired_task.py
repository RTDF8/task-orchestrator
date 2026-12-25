"""Regression tests for the fixed paired release-log task."""

from collections import Counter
import hashlib
import json
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile
import unittest


SCRIPT = Path(__file__).resolve().parents[1] / "tools" / "paired_task.py"
TASK = runpy.run_path(str(SCRIPT))
EXPECTED = {
    "decision": "NO_GO",
    "required": {
        "api-contract": {"status": "FAIL", "attempt": 2, "line": 427},
        "checkout-e2e": {"status": "PASS", "attempt": 4, "line": 1566},
        "db-migration": {"status": "FAIL", "attempt": 2, "line": 1391},
        "identity-e2e": {"status": "PASS", "attempt": 2, "line": 587},
        "ledger-reconcile": {"status": "PASS", "attempt": 1, "line": 314},
        "restore-drill": {"status": "MISSING", "attempt": None, "line": 47},
        "supply-attestation": {"status": "PASS", "attempt": 1, "line": 1276},
        "web-smoke": {"status": "CANCELLED", "attempt": 2, "line": 1515},
    },
    "blockers": ["api-contract", "db-migration", "restore-drill", "web-smoke"],
    "optional_failures": {
        "browser-matrix": {"status": "FAIL", "attempt": 2, "line": 884},
        "visual-snapshots": {"status": "FAIL", "attempt": 1, "line": 639},
    },
    "superseded": [
        {"suite": "web-smoke", "status": "PASS", "attempt": 1, "line": 203},
        {"suite": "checkout-e2e", "status": "FAIL", "attempt": 1, "line": 251},
        {"suite": "load-observe", "status": "FAIL", "attempt": 1, "line": 369},
        {"suite": "identity-e2e", "status": "CANCELLED", "attempt": 1, "line": 480},
        {"suite": "checkout-e2e", "status": "PASS", "attempt": 2, "line": 726},
        {"suite": "db-migration", "status": "FAIL", "attempt": 1, "line": 805},
        {"suite": "api-contract", "status": "PASS", "attempt": 1, "line": 937},
        {"suite": "browser-matrix", "status": "PASS", "attempt": 1, "line": 1143},
        {"suite": "checkout-e2e", "status": "FAIL", "attempt": 3, "line": 1458},
    ],
}


class PairedTaskTests(unittest.TestCase):
    def cli(self, cwd, *args):
        return subprocess.run(
            [sys.executable, "-I", "-B", str(SCRIPT), *map(str, args)],
            cwd=cwd, timeout=30, capture_output=True, encoding="utf-8"
        )

    def grade(self, answer, serialize=True):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "candidate answer.json"
            path.write_text(json.dumps(answer) if serialize else answer, encoding="utf-8")
            result = self.cli(tmp, "grade", "--answer", path)
            score = json.loads(result.stdout)
            self.assertEqual(result.returncode, 0 if score["pass"] else 1, result.stderr)
            return score

    def test_prepare_produces_two_stable_utf8_lf_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            first = Path(tmp) / "new fixture"
            second = Path(tmp) / "empty fixture"
            second.mkdir()
            for destination in (first, second):
                result = self.cli(tmp, "prepare", "--dir", destination)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual({path.name for path in destination.iterdir()},
                                 {"TASK.txt", "build.log"})

            digests = {
                "TASK.txt": "9cb8a0b2791ad7c2b3a90f89012d9bccaf553b0761e79a5fd2eeea806c22762d",
                "build.log": "3e8046682609ab67d8d5c68070e0a85cb3cb274638ca4cfd3fb35ede8fdea030",
            }
            for filename, digest in digests.items():
                with self.subTest(filename=filename):
                    contents = (first / filename).read_bytes()
                    self.assertEqual(contents, (second / filename).read_bytes())
                    self.assertEqual(hashlib.sha256(contents).hexdigest(), digest)
                    self.assertNotIn(b"\r", contents)
                    self.assertTrue(contents.endswith(b"\n"))

            log = (first / "build.log").read_bytes()
            self.assertTrue(100_000 <= len(log) <= 220_000)
            lines = log.decode("utf-8").splitlines()
            self.assertTrue(1500 <= len(lines) <= 2200)
            counts = Counter(line.split(" ", 1)[1] for line in lines)
            self.assertGreater(counts.most_common(1)[0][1], 200)

    def test_prepare_does_not_replace_existing_files_or_use_occupied_directory(self):
        with tempfile.TemporaryDirectory() as tmp:
            destination = Path(tmp) / "occupied"
            destination.mkdir()
            for existing_name in ("build.log", "TASK.txt", "unrelated.dat"):
                with self.subTest(existing_name=existing_name):
                    existing = destination / existing_name
                    existing.write_bytes(b"preserve me")
                    result = self.cli(tmp, "prepare", "--dir", destination)
                    self.assertEqual(result.returncode, 1)
                    self.assertEqual(list(destination.iterdir()), [existing])
                    self.assertEqual(existing.read_bytes(), b"preserve me")
                    existing.unlink()
            result = self.cli(tmp, "prepare", "--dir", destination)
            self.assertEqual(result.returncode, 0, result.stderr)
            initial = {path.name: path.read_bytes() for path in destination.iterdir()}
            retry = self.cli(tmp, "prepare", "--dir", destination)
            self.assertEqual(retry.returncode, 1)
            self.assertEqual({path.name: path.read_bytes() for path in destination.iterdir()},
                             initial)

    def test_oracle_and_evidence(self):
        oracle = TASK["expected"]()
        self.assertEqual(oracle, EXPECTED)
        lines = TASK["fixture_log"]().splitlines()
        records = {**oracle["required"], **oracle["optional_failures"]}.items()
        cases = list(records) + [(item["suite"], item) for item in oracle["superseded"]]
        for suite, item in cases:
            with self.subTest(suite=suite, item=item):
                evidence = lines[item["line"] - 1]
                if item["status"] == "MISSING":
                    self.assertIn("definition active", evidence)
                    self.assertIn(suite, evidence)
                else:
                    self.assertIn(f"suite={suite}", evidence)
                    self.assertIn(f"attempt={item['attempt']} status={item['status']}", evidence)

    def test_exact_answer_passes_with_sorted_json_keys(self):
        answer = json.dumps(EXPECTED, sort_keys=True)
        self.assertEqual(self.grade(answer, serialize=False),
                         {"score": 100, "pass": True, "failed_checks": []})

    def test_single_mutations_fail_their_specific_checks(self):
        cases = [
            (("decision",), "GO", "$.decision"),
            (("required", "ledger-reconcile", "attempt"), True,
             "$.required.ledger-reconcile.attempt"),
            (("required", "api-contract", "line"), 427.0, "$.required.api-contract.line"),
            (("required", "api-contract", "line"), 937, "$.required.api-contract.line"),
            (("required", "restore-drill", "line"), 1202, "$.required.restore-drill.line"),
            (("required", "restore-drill", "attempt"), 1, "$.required.restore-drill.attempt"),
            (("required", "web-smoke", "status"), "PASS", "$.required.web-smoke.status"),
            (("blockers", 0), "browser-matrix", "$.blockers[0]"),
            (("optional_failures", "browser-matrix", "status"), "PASS",
             "$.optional_failures.browser-matrix.status"),
            (("superseded", 0, "line"), 204, "$.superseded[0].line"),
        ]
        for path, replacement, check in cases:
            with self.subTest(path=path, replacement=replacement):
                answer = json.loads(json.dumps(EXPECTED))
                parent = answer
                for field in path[:-1]:
                    parent = parent[field]
                parent[path[-1]] = replacement
                result = self.grade(answer)
                self.assertFalse(result["pass"])
                self.assertEqual(result["failed_checks"], [check])
                self.assertGreater(result["score"], 0)
                self.assertLess(result["score"], 100)

    def test_omissions_extras_and_wrong_container_types_fail(self):
        cases = [
            ({"decision": "NO_GO"}, "$.superseded array length"),
            ({"required": []}, "$.required object keys"),
            ({}, "$.required object keys"),
            ({**EXPECTED, "blockers": []}, "$.blockers array length"),
            ({**EXPECTED, "optional_failures": {}}, "$.optional_failures object keys"),
            ({**EXPECTED, "superseded": EXPECTED["superseded"][:-1]},
             "$.superseded array length"),
            ({**EXPECTED, "extra": {}}, "$ object keys"),
        ]
        for answer, check in cases:
            with self.subTest(check=check):
                result = self.grade(answer)
                self.assertFalse(result["pass"])
                self.assertIn(check, result["failed_checks"])

    def test_invalid_or_non_json_answer_does_not_execute(self):
        cases = ("", "JSON:\n{}", '{"decision":"GO","decision":"NO_GO"}',
                 '{"value":NaN}', "raise SystemExit(0)", "[" * 10000, " " * 65537)
        for answer in cases:
            with self.subTest(size=len(answer)):
                result = self.grade(answer, serialize=False)
                self.assertFalse(result["pass"])
                self.assertEqual(result["score"], 0)
                self.assertTrue(result["failed_checks"][0].startswith("answer:"))


if __name__ == "__main__":
    unittest.main()
