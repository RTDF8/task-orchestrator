"""Offline tests for the Codex rate parser, daily cache and snapshot review."""

import datetime as dt
import io
from pathlib import Path
import runpy
import tempfile
import unittest
from contextlib import redirect_stdout
from unittest.mock import Mock, patch


ROOT = Path(__file__).resolve().parents[1]
PRICING = runpy.run_path(str(ROOT / "task-orchestrator/scripts/pricing.py"))
REFRESH = runpy.run_path(str(ROOT / "tools/refresh_rates.py"))
EXISTING = {"gpt-6.2-sol": ["50", "2.5", "250"]}
EXTRA = {"gpt-9.9-example-plus": ["1250", "0.5", "5000"]}


def row(name, *values):
    return "<tr>" + "".join(f"<td>{value}</td>" for value in (name, *values)) + "</tr>"


STANDARD = row("GPT-6.2 Sol", "50 credits", "2.5 credits", "250 credits")
FUTURE = row("GPT-9.9 Example-Plus", "1,250 credits", "0.5 credits", "5,000 credits")


def table(*rows):
    return """
  <table>
    <thead><tr>
      <th>Credits per 1M tokens</th><th>Input Tokens</th>
      <th>Cached input tokens</th><th>Output Tokens</th>
    </tr></thead>
    <tbody>
""" + "\n".join(rows) + """
    </tbody>
    <tfoot><tr><td colspan="4">USD and subscription information</td></tr></tfoot>
  </table>
"""


class ParseRatesTests(unittest.TestCase):
    def test_selects_standard_credit_section_and_coding_models(self):
        page = (
            "# Pricing\n## Other product\n" + table(FUTURE)
            + "## Token rates\n" + table(
                STANDARD,
                FUTURE,
                row("Daybreak Blue", "125 credits", "12.5 credits", "750 credits"),
                row("GPT-Image-2 (text)", "125 credits", "31.25 credits", "250 credits"),
                row("GPT-6 Rosalind Research *", "250 credits", "25 credits", "1,250 credits"),
                row("GPT-5.5 Rosalind Discovery", "125 credits", "12.5 credits", "625 credits"),
            )
            + "GPT-6.2 Sol Work has the same rates as GPT-6.2 Sol.\n"
            + "## API pricing\n" + table(FUTURE)
        )
        self.assertEqual(PRICING["parse_rates"](page), EXISTING | EXTRA)
        self.assertEqual(PRICING["parse_rates"](table(FUTURE.replace("Example-Plus", "Example&nbsp;Plus"))), EXTRA)

    def test_rejects_bad_rows_instead_of_returning_partial_data(self):
        bad_rows = (
            row("GPT-9.9 Example Plus", "20 credits", "2 credits"),
            row("GPT-9.9 Example--Plus", "20 credits", "2 credits", "25 credits"),
            row("GPT-9.9 Example Plus", "1,20 credits", "2 credits", "25 credits"),
            row("GPT-9.9 Example Plus", "20 credits", "$2", "25 credits"),
            row("GPT-9.9 Example Plus", "20 credits", "0 credits", "25 credits"),
            FUTURE.replace("</tr>", ""),
        )
        for bad in bad_rows:
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                PRICING["parse_rates"](table(STANDARD, bad))

    def test_rejects_duplicate_rows_and_tables(self):
        alias = FUTURE.replace("Example-Plus", "example Plus")
        for page in (table(FUTURE, alias), table(STANDARD) + table(FUTURE)):
            with self.subTest(page=page), self.assertRaises(ValueError):
                PRICING["parse_rates"](page)


class CacheTests(unittest.TestCase):
    def test_daily_cache_refresh_and_explicit_offline_snapshot(self):
        card = PRICING["rate_card"]
        globals_ = card.__globals__
        today = dt.datetime.now(dt.timezone.utc).date().isoformat()
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)
            cache, snapshot = path / "cache/rates.json", path / "standard.json"
            PRICING["write_card"](snapshot, "2026-12-25", EXISTING)
            fetch = Mock(return_value=EXTRA)
            with patch.dict(globals_, PUBLIC_CACHE=cache, SNAPSHOT=snapshot, fetch_rates=fetch):
                self.assertEqual(card(offline=True), (EXISTING, "bundled 2026-12-25 (offline)"))
                self.assertEqual(card(), (EXTRA, "live " + today))
                self.assertEqual(card(), (EXTRA, "public rate cache " + today))
                fetch.assert_called_once_with()
                self.assertEqual(card(refresh=True), (EXTRA, "live " + today))
                self.assertEqual(fetch.call_count, 2)
                PRICING["write_card"](cache, "2000-01-01", EXISTING)
                self.assertEqual(card(), (EXTRA, "live " + today))
                self.assertEqual(fetch.call_count, 3)

    def test_does_not_replace_cache_with_invalid_rates(self):
        card = PRICING["rate_card"]
        with tempfile.TemporaryDirectory() as tmp:
            cache = Path(tmp) / "standard.json"
            PRICING["write_card"](cache, "2000-01-01", EXISTING)
            original = cache.read_bytes()
            with patch.dict(card.__globals__, PUBLIC_CACHE=cache), patch.object(
                PRICING["urllib"].request, "urlopen", return_value=io.BytesIO(b"invalid page")
            ):
                with self.assertRaises(ValueError):
                    card()
            self.assertEqual(cache.read_bytes(), original)


class SnapshotReviewTests(unittest.TestCase):
    def run_review(self, *args, published):
        main = REFRESH["main"]
        with patch.dict(main.__globals__, SNAPSHOT=self.snapshot), patch.dict(
            main.__globals__["pricing"], fetch_rates=lambda: published
        ), redirect_stdout(io.StringIO()) as output:
            result = main(list(args))
        return result, output.getvalue()

    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.snapshot = Path(directory.name) / "standard.json"
        PRICING["write_card"](self.snapshot, "2000-01-01", EXISTING)
        self.original = self.snapshot.read_bytes()

    def test_default_review_prints_digest_and_does_not_write(self):
        published = EXTRA | EXISTING
        result, output = self.run_review(published=published)
        self.assertEqual(result, 0)
        self.assertIn("added: gpt-9.9-example-plus", output)
        self.assertIn(REFRESH["rate_digest"](EXISTING | EXTRA), output)
        self.assertEqual(self.snapshot.read_bytes(), self.original)

    def test_approved_changes_use_the_latest_exact_digest(self):
        published = EXISTING | EXTRA
        digest = REFRESH["rate_digest"](published)
        with self.assertRaisesRegex(ValueError, "approved digest"):
            self.run_review("--apply", "--expect", digest, published=EXISTING)
        self.assertEqual(self.snapshot.read_bytes(), self.original)
        result, _ = self.run_review("--apply", "--expect", digest, published=published)
        self.assertEqual(result, 0)
        self.assertEqual(PRICING["stored"](self.snapshot)["rates"], published)

    def test_approved_digest_cannot_remove_previous_rates(self):
        digest = REFRESH["rate_digest"](EXTRA)
        result, output = self.run_review("--apply", "--expect", digest, published=EXTRA)
        self.assertEqual(result, 2)
        self.assertIn("missing: gpt-6.2-sol", output)
        self.assertEqual(self.snapshot.read_bytes(), self.original)

    def test_numeric_equality_does_not_update_snapshot_date(self):
        same_prices = {"gpt-6.2-sol": ["50.00", "2.50", "250.0"]}
        digest = REFRESH["rate_digest"](same_prices)
        result, output = self.run_review("--apply", "--expect", digest, published=same_prices)
        self.assertEqual(result, 0)
        self.assertIn("No Standard credit rate changes", output)
        self.assertEqual(self.snapshot.read_bytes(), self.original)


if __name__ == "__main__":
    unittest.main()
