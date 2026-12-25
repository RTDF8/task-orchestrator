"""Reproducible routing examples, local file tools and public documentation."""
import json
from pathlib import Path
import re
import shlex
import subprocess
import sys
import tempfile
import unittest
from xml.etree import ElementTree

ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT / "task-orchestrator/scripts"


class ToolTests(unittest.TestCase):
    def tool(self, name, *args, success=True):
        result = subprocess.run(
            [sys.executable, "-I", "-B", str(TOOLS / name), *map(str, args)],
            cwd=ROOT, timeout=30, capture_output=True, encoding="utf-8", errors="replace"
        )
        self.assertEqual(result.returncode == 0, success, result.stderr[-400:])
        return result.stdout if success else result.stderr

    def test_published_scenarios(self):
        doc = (ROOT / "EXAMPLES.md").read_text(encoding="utf-8")
        commands = [shlex.split(line) for line in doc.splitlines()
                    if line.startswith("python3 -I -B task-orchestrator/scripts/route.py ")]
        self.assertEqual(len(commands), 2)
        for args, numbers, choice in zip(commands,
                ("0.2600 | 0.9972", "11.3900 | 5.8169"),
                ("keep on leader", "gpt-6.2-sol")):
            self.assertIn("--offline", args)
            result = self.tool("route.py", *args[4:])
            self.assertIn(numbers, result)
            self.assertIn("eligible options: " + choice, result)

    def test_cached_is_a_subset_of_input(self):
        error = self.tool("route.py", "--offline", "--work", 10, 11, 0, success=False)
        self.assertIn("cached <= input", error)

    def test_refuse_unpriced_worker(self):
        error = self.tool("route.py", "--offline", "--eligible", "unknown", success=False)
        self.assertIn("No current quote", error)

    def test_lost_cache_increases_cost(self):
        args = ["--offline", "--eligible", "gpt-6.2-sol", "--work", 1000000, 1000000, 10]
        warm = self.tool("route.py", *args, "--miss", 0)
        cold = self.tool("route.py", *args, "--miss", 1)
        self.assertIn("10.0100 | 2.5025", warm)
        self.assertIn("10.0100 | 50.0025", cold)
        self.assertIn("keep on leader", cold)

    def test_local_search_has_a_bound(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "sample.log"
            path.write_text("before\n" * 500 + "timeout on retry\n" + "after\n" * 500,
                            encoding="utf-8")
            result = json.loads(self.tool("context.py", path, "--find", "timeout",
                                           "--chars", 360, "--limit", 1))
            self.assertTrue(result["partial"])
            self.assertEqual(len(result["excerpts"]), 1)
            self.assertIn("timeout", result["excerpts"][0])
            self.assertLessEqual(len(result["excerpts"][0]), 360)

    def test_all_rows_count_even_when_preview_is_short(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "sample.csv"
            path.write_text("id,fee,cap\na,0.10,7\na,0.20,7\nb,1.00,9\n", encoding="utf-8")
            args = [path, "--by", "id", "--sum", "fee", "--once", "cap", "--limit", 1]
            data = json.loads(self.tool("aggregate.py", *args))
            self.assertEqual(data["rows"], 3)
            self.assertTrue(data["partial_groups"])
            self.assertEqual(data["totals"]["fee"], "1.30")
            self.assertEqual(data["once_per_group_totals"]["cap"], "16")
            path.write_text("id,fee,cap\na,0.10,7\na,0.20,8\n", encoding="utf-8")
            self.assertIn("Different values", self.tool("aggregate.py", *args, success=False))

    def test_all_local_documentation_links_resolve(self):
        for doc in list(ROOT.glob("*.md")) + list((ROOT / "task-orchestrator").rglob("*.md")):
            raw = doc.read_text(encoding="utf-8")
            targets = re.findall(r'\]\(([^)]+)\)|(?:href|src)="([^"]+)"', raw)
            for md, html in targets:
                path = (md or html).split("#", 1)[0]
                if path and not path.startswith("https://"):
                    self.assertTrue((doc.parent / path).exists(), (doc, path))
        ElementTree.parse(ROOT / "assets/flow.svg")


if __name__ == "__main__":
    unittest.main()
