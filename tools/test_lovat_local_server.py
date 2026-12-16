import json
import os
import unittest
from unittest.mock import patch
from urllib.request import Request

from local_server import build_lovat_url, fetch_lovat_export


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
        self.saved = {k: os.environ.get(k) for k in ("LOVAT_EXPORT_URL", "LOVAT_API_KEY")}

    def tearDown(self):
        for key, value in self.saved.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value

    def test_requires_private_export_url_and_key(self):
        os.environ.pop("LOVAT_EXPORT_URL", None)
        os.environ.pop("LOVAT_API_KEY", None)
        status, body = fetch_lovat_export({})
        self.assertEqual(status, 503)
        self.assertEqual(body["reason"], "internet_not_configured")

        os.environ["LOVAT_EXPORT_URL"] = "https://lovat.example/export?event={event_key}"
        status, body = fetch_lovat_export({})
        self.assertEqual(status, 503)
        self.assertEqual(body["reason"], "internet_auth_missing")

    def test_builds_encoded_https_export_url(self):
        url = build_lovat_url(
            "https://lovat.example/export?event={event_key}&match={match_key}&teams={teams}",
            "2026test",
            "2026test_qm_1",
            "88",
            "190,254,971",
        )
        self.assertEqual(
            url,
            "https://lovat.example/export?event=2026test&match=2026test_qm_1&teams=190%2C254%2C971",
        )

    def test_rejects_non_https_export_url(self):
        with self.assertRaises(ValueError):
            build_lovat_url("http://example.com/{event_key}", "2026test", "m1", "88", "190,254,971")

    def test_fetches_json_with_server_side_bearer_key(self):
        os.environ["LOVAT_EXPORT_URL"] = "https://lovat.example/export?event={event_key}&match={match_key}&teams={teams}"
        os.environ["LOVAT_API_KEY"] = "private-test-key"
        payload = {"matchKey": "2026test_qm_1", "opponents": [{"team": 190, "summary": "Test"}]}
        query = {
            "eventKey": ["2026test"],
            "matchKey": ["2026test_qm_1"],
            "team": ["88"],
            "opponents": ["190,254,971"],
        }
        with patch("local_server.urlopen", return_value=FakeResponse(json.dumps(payload).encode())) as mocked:
            status, body = fetch_lovat_export(query)

        self.assertEqual(status, 200)
        self.assertEqual(body, payload)
        request = mocked.call_args.args[0]
        self.assertIsInstance(request, Request)
        self.assertEqual(request.get_header("Authorization"), "Bearer private-test-key")
        self.assertNotIn("private-test-key", request.full_url)

    def test_rejects_invalid_team_query(self):
        os.environ["LOVAT_EXPORT_URL"] = "https://lovat.example/export?event={event_key}"
        os.environ["LOVAT_API_KEY"] = "private-test-key"
        status, body = fetch_lovat_export({
            "eventKey": ["2026test"],
            "matchKey": ["2026test_qm_1"],
            "team": ["88<script>"],
            "opponents": ["190,254,971"],
        })
        self.assertEqual(status, 400)
        self.assertEqual(body["reason"], "invalid_team")


if __name__ == "__main__":
    unittest.main()
