import json
import os
import unittest
from unittest.mock import patch
from urllib.request import Request

from tools import local_server


class FakeResponse:
    def __init__(self, payload):
        self.payload = payload

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def read(self, _limit=-1):
        return self.payload


class LovatLocalProxyTests(unittest.TestCase):
    def setUp(self):
        self.saved = {k: os.environ.get(k) for k in ("LOVAT_API_KEY",)}
        local_server._TEAM_CACHE.clear()
        local_server._LAST_API_REQUEST = 0.0
        local_server._NEXT_API_REQUEST_AT = 0.0

    def tearDown(self):
        for key, value in self.saved.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        local_server._TEAM_CACHE.clear()

    def test_requires_lovat_api_key(self):
        os.environ.pop("LOVAT_API_KEY", None)
        result = local_server._fetch_team_metrics("190")
        self.assertEqual(result["_error"], "internet_auth_missing")

    def test_rejects_example_key_placeholder(self):
        os.environ["LOVAT_API_KEY"] = "lvt-your_api_key_here"
        result = local_server._fetch_team_metrics("190")
        self.assertEqual(result["_error"], "internet_auth_missing")

    def test_calls_official_lovat_category_endpoint_with_bearer_key(self):
        os.environ["LOVAT_API_KEY"] = "lvt-private-test-key"
        payload = {"totalPoints": 42.5, "autoPoints": 11.0, "accuracy": 0.82}
        with patch("tools.local_server.urlopen", return_value=FakeResponse(json.dumps(payload).encode())) as mocked:
            result = local_server._fetch_team_metrics("190")

        self.assertEqual(result, payload)
        request = mocked.call_args.args[0]
        self.assertIsInstance(request, Request)
        self.assertEqual(
            request.full_url,
            "https://api.lovat.app/v1/analysis/category/team/190",
        )
        self.assertEqual(request.get_header("Authorization"), "Bearer lvt-private-test-key")
        self.assertNotIn("lvt-private-test-key", request.full_url)

    def test_builds_match_intel_from_official_category_metrics(self):
        metrics = {
            "totalPoints": 42.5,
            "autoPoints": 11.0,
            "teleopPoints": 25.0,
            "accuracy": 0.82,
            "driverAbility": 4.0,
            "defenseEffectiveness": 3.5,
        }
        query = {
            "eventKey": ["2026test"],
            "matchKey": ["2026test_qm1"],
            "team": ["88"],
            "opponents": ["190,254,971"],
        }
        with patch("tools.local_server._fetch_team_metrics", return_value=metrics):
            status, body = local_server.fetch_lovat_intel(query)

        self.assertEqual(status, 200)
        self.assertTrue(body["available"])
        self.assertEqual(body["matchKey"], "2026test_qm1")
        self.assertEqual([row["team"] for row in body["opponents"]], ["190", "254", "971"])
        self.assertIn("Avg points: 42.5", body["opponents"][0]["summary"])
        self.assertIn("Accuracy: 0.8", body["opponents"][0]["summary"])

    def test_missing_lovat_data_is_not_fabricated(self):
        query = {
            "eventKey": ["2026test"],
            "matchKey": ["2026test_qm1"],
            "team": ["88"],
            "opponents": ["190,254,971"],
        }
        with patch("tools.local_server._fetch_team_metrics", return_value={"_error": "no_lovat_data"}):
            status, body = local_server.fetch_lovat_intel(query)

        self.assertEqual(status, 200)
        self.assertFalse(body["available"])
        self.assertEqual(body["reason"], "no_lovat_data")
        self.assertEqual(body["opponents"], [])

    def test_empty_opponent_list_is_a_clean_unavailable_state(self):
        status, body = local_server.fetch_lovat_intel({
            "eventKey": ["2026test"],
            "matchKey": ["2026test_qm1"],
            "team": ["88"],
            "opponents": [""],
        })
        self.assertEqual(status, 200)
        self.assertFalse(body["available"])
        self.assertEqual(body["reason"], "no_opponents")

    def test_rejects_invalid_team_query(self):
        status, body = local_server.fetch_lovat_intel({
            "eventKey": ["2026test"],
            "matchKey": ["2026test_qm1"],
            "team": ["88<script>"],
            "opponents": ["190,254,971"],
        })
        self.assertEqual(status, 400)
        self.assertEqual(body["reason"], "invalid_team")

    def test_caches_team_metrics_between_dashboard_polls(self):
        os.environ["LOVAT_API_KEY"] = "lvt-private-test-key"
        payload = {"totalPoints": 42.5}
        with patch("tools.local_server.urlopen", return_value=FakeResponse(json.dumps(payload).encode())) as mocked:
            first = local_server._fetch_team_metrics("190")
            second = local_server._fetch_team_metrics("190")

        self.assertEqual(first, second)
        mocked.assert_called_once()


if __name__ == "__main__":
    unittest.main()
