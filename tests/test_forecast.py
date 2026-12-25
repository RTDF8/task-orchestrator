"""Synthetic, offline checks for the one-attempt token forecast."""

from decimal import Decimal
from pathlib import Path
import runpy
import unittest


SCRIPT = Path(__file__).resolve().parents[1] / "task-orchestrator/scripts/forecast.py"
forecast = runpy.run_path(str(SCRIPT))["forecast"]
PROFILE = dict(verified=10, mean_input=24000, mean_cached=9000,
               mean_output=6000, mean_retries=1, retry_rate=1)


class ForecastTests(unittest.TestCase):
    def test_one_step_keeps_explicit_estimate(self):
        estimate = forecast((1000, 100, 200), growth=500, reuse=1)
        self.assertEqual(estimate["tokens"], [1000, 100, 200])
        self.assertEqual(estimate["source"], "explicit")
        self.assertEqual(estimate["retry_floor"], 0)

    def test_steps_grow_input_and_reuse_previous_context_with_output_once(self):
        estimate = forecast((10000, 2000, 1200), steps=3, growth=1000, reuse=Decimal("0.75"))
        self.assertEqual(estimate["tokens"], [33000, 17750, 1200])
        self.assertEqual(estimate["source"], "projected")
        self.assertEqual(forecast((10, 4, 3), steps=2, growth=5, reuse=1)["tokens"], [25, 14, 3])
        self.assertEqual(forecast((10, 4, 3), steps=2, growth=5)["tokens"], [25, 4, 3])
        self.assertEqual(forecast((1, 0, 0), steps=3, reuse=0.75)["tokens"], [3, 1, 0])

    def test_opt_in_history_calibrates_per_attempt_once(self):
        estimate = forecast((5000, 2000, 500), steps=2, growth=500, reuse=0.8, history=PROFILE)
        self.assertEqual(estimate["tokens"], [12000, 4500, 3000])
        self.assertEqual(estimate["retry_floor"], 1)
        self.assertEqual(estimate["source"], "history")
        self.assertEqual(estimate["verified"], 10)
        self.assertIn("output", estimate["warnings"][0])

    def test_history_can_lower_cache_credit_but_cannot_raise_it_at_same_input(self):
        no_retries = dict(PROFILE, mean_retries=0, retry_rate=0)
        fewer_cached = forecast((24000, 15000, 6000), history=no_retries)
        self.assertEqual(fewer_cached["tokens"], [24000, 9000, 6000])
        more_cached = forecast((24000, 4000, 6000), history=no_retries)
        self.assertEqual(more_cached["tokens"], [24000, 4000, 6000])
        self.assertEqual(more_cached["warnings"], [])

    def test_early_large_shortfall_warns_without_activating_history(self):
        early = forecast((300, 10, 20), history=dict(PROFILE, verified=1))
        self.assertEqual(early["tokens"], [300, 10, 20])
        self.assertEqual(early["verified"], 0)
        self.assertEqual(early["retry_floor"], 0)
        self.assertEqual(len(early["warnings"]), 1)
        self.assertEqual(forecast((300, 10, 20), history=dict(PROFILE, verified=0))["warnings"], [])

    def test_rejects_invalid_numeric_arguments(self):
        for tokens in ((1, 2, 0), (1, 0, -1), (1, 0, True), (1, 0)):
            with self.subTest(tokens=tokens), self.assertRaises(ValueError):
                forecast(tokens)
        for options in ({"reuse": float("nan")}, {"reuse": Decimal("Infinity")}, {"reuse": True},
                        {"reuse": -0.01}, {"reuse": 1.01}, {"steps": 0}, {"steps": 2.0},
                        {"growth": -1}, {"growth": True}, {"min_verified": 0}):
            with self.subTest(options=options), self.assertRaises(ValueError):
                forecast((10, 0, 1), **options)
        for overrides in ({"verified": True}, {"mean_cached": 24001}, {"retry_rate": 2},
                          {"mean_output": float("inf")}, {"mean_retries": -1}):
            with self.subTest(overrides=overrides), self.assertRaises(ValueError):
                forecast((10, 0, 1), history=dict(PROFILE, **overrides))


if __name__ == "__main__":
    unittest.main()
