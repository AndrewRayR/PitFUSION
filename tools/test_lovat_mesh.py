"""Regression tests for the PitFUSION Lovat/Meshtastic bridge."""

import unittest
from types import SimpleNamespace

from lovat_mesh_sender import encode_envelope, fetch_lovat_opponents
from lovat_mesh_bridge import BridgeConfig, IntelBridge


class SenderRegressionTests(unittest.TestCase):
    def test_missing_lovat_export_never_returns_synthetic_intel(self):
        config = SimpleNamespace(simulator_mode=False, lovat_export_url="", lovat_api_key="")
        rows = fetch_lovat_opponents(config, "2027test", "2027test_qm1", ["1", "2", "3"])
        self.assertEqual([row["t"] for row in rows], [1, 2, 3])
        self.assertTrue(all(row["s"] == "Scouting data unavailable" for row in rows))
        self.assertTrue(all("missing" in row["tg"] for row in rows))

    def test_packet_that_exceeds_radio_limit_is_rejected(self):
        config = SimpleNamespace(hmac_secret="test-secret", max_payload_bytes=1)
        payload = {"sv": 1, "ev": "2027test", "mk": "2027test_qm1", "op": []}
        with self.assertRaisesRegex(ValueError, "exceeds Meshtastic limit"):
            encode_envelope(config, payload)


class BridgeRegressionTests(unittest.TestCase):
    def test_invalid_packet_does_not_erase_last_valid_snapshot(self):
        bridge = IntelBridge(BridgeConfig(hmac_secret="test-secret"))
        bridge.state.available = True
        bridge.state.reason = "ok"
        bridge.state.status = "available"
        bridge.state.raw_payload = {"sv": 1, "mk": "2027test_qm1"}
        bridge.state.normalized_payload = {"schemaVersion": 1, "matchKey": "2027test_qm1"}

        bridge.ingest_envelope({"type": "unexpected", "enc": "unknown", "payload": "bad"})

        self.assertTrue(bridge.state.available)
        self.assertEqual(bridge.state.reason, "ok")
        self.assertEqual(bridge.state.status, "available")
        self.assertEqual(bridge.state.normalized_payload["matchKey"], "2027test_qm1")
        self.assertFalse(bridge.state.last_signature_valid)
        self.assertEqual(bridge.state.last_signature_error, "decode_failed")


if __name__ == "__main__":
    unittest.main()
