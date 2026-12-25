"""Exercise the read-only App Server exchange with synthetic local data."""

import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import time
import textwrap
import unittest
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
BRIDGE = ROOT / "task-orchestrator/scripts/bridge.py"
SPEC = importlib.util.spec_from_file_location("bridge", BRIDGE)
bridge = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(bridge)

HELLO = """
import json
import sys
import time

def receive():
    return json.loads(sys.stdin.readline())

def emit(value):
    print(json.dumps(value), flush=True)

def respond(request, result):
    emit({'id': request['id'], 'result': result})

initialize = receive()
assert initialize['method'] == 'initialize'
respond(initialize, {'userAgent': 'ignored-account-data'})
assert receive()['method'] == 'initialized'
limits = receive()
models = receive()
assert limits['method'] == 'account/rateLimits/read'
assert models['method'] == 'model/list'
assert models['params']['includeHidden'] is False
"""


class NormalizeLimitsTests(unittest.TestCase):
    def test_prefers_canonical_bucket_and_preserves_a_known_zero(self):
        raw = {
            "id": 1,
            "result": {
                "rateLimits": {"primary": {"usedPercent": 96}, "planType": "team"},
                "rateLimitsByLimitId": {
                    "codex": {
                        "limitId": "codex", "planType": "plus",
                        "primary": {"usedPercent": 0, "windowDurationMins": 300, "resetsAt": 1820000030},
                        "secondary": {"usedPercent": 41.5, "windowDurationMins": None},
                        "credits": {"balance": "private-value"},
                    },
                    "other": {"primary": {"usedPercent": 100}},
                },
            },
        }
        self.assertEqual(bridge.normalize_limits(raw), {
            "windows": [
                {"used_percent": 0, "minutes": 300, "resets_at": 1820000030, "bucket": "codex"},
                {"used_percent": 41.5, "minutes": None, "resets_at": None, "bucket": "codex"},
            ],
            "plan": "plus",
        })

    def test_legacy_bucket_and_host_envelopes(self):
        raw = {"rateLimitsByLimitId": None, "rateLimits": {
            "limitId": None, "planType": "business", "primary": None,
            "secondary": {"usedPercent": 17, "resetsAt": False, "windowDurationMins": -1},
        }}
        expected = {"windows": [
            {"used_percent": 17, "minutes": None, "resets_at": None, "bucket": "codex"},
        ], "plan": "business"}
        for value in (raw, {"structuredContent": raw}, {"content": [{"type": "text", "text": json.dumps(raw)}]}):
            self.assertEqual(bridge.normalize_limits(value), expected)

    def test_unavailable_values_and_other_buckets_do_not_supply_quota(self):
        absent = {"windows": [], "plan": None}
        invalid = [
            None,
            {"rateLimits": None},
            {"rateLimitsByLimitId": {"codex": None}, "rateLimits": {"primary": {"usedPercent": 1}}},
            {"rateLimitsByLimitId": {"other": {"primary": {"usedPercent": 0}}}},
            {"rateLimits": {"limitId": "other", "primary": {"usedPercent": 0}}},
            {"rateLimits": {"planType": "private-plan-label", "primary": {"usedPercent": None}}},
            {"rateLimits": {"primary": {"usedPercent": True}, "secondary": {"usedPercent": "0"}}},
            {"rateLimits": {"primary": {"usedPercent": float("nan")}, "secondary": {"usedPercent": -1}}},
        ]
        for value in invalid:
            with self.subTest(value=value):
                self.assertEqual(bridge.normalize_limits(value), absent)

    def test_stdin_cli_omits_raw_metadata(self):
        result = subprocess.run(
            [sys.executable, "-I", "-B", str(BRIDGE), "--stdin"],
            input=json.dumps({"rateLimits": {
                "planType": "plus", "primary": {"usedPercent": 25},
                "limitName": "private-label", "credits": {"balance": "private-balance"},
            }}), capture_output=True, text=True, timeout=5, check=True,
        )
        self.assertEqual(json.loads(result.stdout), {
            "models": [], "plan": "plus", "warnings": [], "windows": [
                {"used_percent": 25, "minutes": None, "resets_at": None, "bucket": "codex"},
            ],
        })
        self.assertEqual(result.stderr, "")


class ProbeTests(unittest.TestCase):
    def fake_probe(self, script, timeout=5):
        processes = []

        def launch(_, directory):
            options = {"creationflags": subprocess.CREATE_NO_WINDOW} if sys.platform == "win32" else {
                "start_new_session": True,
            }
            process = subprocess.Popen(
                [sys.executable, "-I", "-B", "-u", "-c", HELLO + textwrap.dedent(script)],
                cwd=directory, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL, **options,
            )
            processes.append(process)
            return process

        with patch.object(bridge, "_codex_executable", return_value="fake"), patch.object(bridge, "_launch", launch):
            result = bridge.probe(timeout=timeout)
        self.assertEqual(len(processes), 1)
        self.assertIsNotNone(processes[0].poll())
        return result

    def test_paginated_catalog_and_out_of_order_responses(self):
        result = self.fake_probe("""
            emit({'method': 'unrelated/notification', 'params': {'secret': 'ignored-event-data'}})
            emit({'id': models['id'], 'method': 'unrelated/request', 'params': {}})
            respond(models, {'data': [
                {'id': 'gpt-test', 'defaultReasoningEffort': 'medium', 'supportedReasoningEfforts': [
                    {'reasoningEffort': 'low', 'description': 'ignored-description'},
                    {'reasoningEffort': 'medium'}, {'reasoningEffort': 'medium'},
                ]},
                {'id': 'hidden-model', 'hidden': True},
            ], 'nextCursor': 'private-cursor'})
            next_page = receive()
            assert next_page['method'] == 'model/list'
            assert next_page['params']['cursor'] == 'private-cursor'
            respond(limits, {'rateLimits': {'primary': {'usedPercent': 42}, 'planType': 'plus'}})
            respond(next_page, {'data': [{'id': 'gpt-test'}, {'id': 'gpt-other'}], 'nextCursor': None})
            assert sys.stdin.readline() == ''
        """)
        self.assertEqual(result["models"], [
            {"id": "gpt-test", "efforts": ["low", "medium"], "default_effort": "medium"},
            {"id": "gpt-other", "efforts": [], "default_effort": None},
        ])
        self.assertEqual(result["windows"], [
            {"used_percent": 42, "minutes": None, "resets_at": None, "bucket": "codex"},
        ])
        self.assertEqual(result["plan"], "plus")
        self.assertEqual(result["warnings"], [])

    def test_endpoint_error_preserves_other_endpoint_and_scrubs_error(self):
        result = self.fake_probe("""
            emit({'id': limits['id'], 'error': {'code': -1, 'message': 'private-server-error'}})
            respond(models, {'data': [{'id': 'gpt-test'}]})
        """)
        self.assertEqual([model["id"] for model in result["models"]], ["gpt-test"])
        self.assertEqual(result["windows"], [])
        self.assertIn("Codex quota request failed.", result["warnings"])
        self.assertNotIn("private", json.dumps(result))

    def test_cyclic_pagination_stops(self):
        result = self.fake_probe("""
            respond(limits, {'rateLimits': {'primary': {'usedPercent': 0}}})
            respond(models, {'data': [{'id': 'gpt-test'}], 'nextCursor': 'repeated'})
            next_page = receive()
            respond(next_page, {'data': [], 'nextCursor': 'repeated'})
            assert sys.stdin.readline() == ''
        """)
        self.assertEqual(result["windows"][0]["used_percent"], 0)
        self.assertIn("Codex model catalog pagination did not complete.", result["warnings"])

    def test_timeout_terminates_child(self):
        start = time.monotonic()
        result = self.fake_probe("time.sleep(30)", timeout=0.5)
        self.assertLess(time.monotonic() - start, 5)
        self.assertEqual(result["models"], [])
        self.assertEqual(result["windows"], [])
        self.assertIn("Codex App Server probe timed out.", result["warnings"])

    def test_malformed_frame_is_not_returned(self):
        result = self.fake_probe("print('private-malformed-frame', flush=True)")
        self.assertIn("Codex App Server connection ended before the probe completed.", result["warnings"])
        self.assertNotIn("private", json.dumps(result))


if __name__ == "__main__":
    unittest.main()
