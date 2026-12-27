"""Unit tests for schemdts.eda_client (pure offline / mockable)."""

from __future__ import annotations

import json
import subprocess
import unittest
from pathlib import Path
from unittest import mock

from schemdts.eda_client import EdaClient, EdaClientError, EdaSession, parse_json_envelope


class ParseEnvelopeTests(unittest.TestCase):
    def test_parses_clean_json(self) -> None:
        raw = '{"ok":true,"value":{"connected":true},"logs":[],"durationMs":4}'
        env = parse_json_envelope(raw)
        self.assertTrue(env["ok"])
        self.assertTrue(env["value"]["connected"])

    def test_parses_json_with_prefix_noise(self) -> None:
        raw = 'some warning line\n{"ok":true,"value":[1,2,3],"logs":[]}\n'
        env = parse_json_envelope(raw)
        self.assertTrue(env["ok"])
        self.assertEqual(env["value"], [1, 2, 3])

    def test_raises_on_invalid_output(self) -> None:
        with self.assertRaises(EdaClientError):
            parse_json_envelope("not json at all")


class EdaClientMockTests(unittest.TestCase):
    def _make_client(self) -> EdaClient:
        with mock.patch("schemdts.eda_client.detect_eda_binary", return_value=Path("/fake/LCEDA-Pro")):
            return EdaClient()

    def test_list_sessions_parses_items(self) -> None:
        client = self._make_client()
        payload = {
            "ok": True,
            "value": [
                {
                    "sessionId": "abc-123",
                    "renderId": 2,
                    "status": "alive",
                    "headless": False,
                    "origin": "user",
                    "path": "/tmp/demo.eprj3",
                    "title": "Demo",
                    "mode": "HALF_OFFLINE",
                }
            ],
        }
        fake_proc = subprocess.CompletedProcess(
            args=[], returncode=0, stdout=json.dumps(payload), stderr=""
        )
        with mock.patch.object(client, "run_raw", return_value=fake_proc):
            sessions = client.list_sessions()
        self.assertEqual(len(sessions), 1)
        self.assertIsInstance(sessions[0], EdaSession)
        self.assertEqual(sessions[0].session_id, "abc-123")
        self.assertEqual(sessions[0].mode, "HALF_OFFLINE")

    def test_error_envelope_raises_client_error(self) -> None:
        client = self._make_client()
        payload = {
            "ok": False,
            "error": {"code": "SESSION_NOT_FOUND", "message": "Session missing"},
        }
        fake_proc = subprocess.CompletedProcess(
            args=[], returncode=1, stdout=json.dumps(payload), stderr=""
        )
        with mock.patch.object(client, "run_raw", return_value=fake_proc):
            with self.assertRaises(EdaClientError) as ctx:
                client.doctor()
        self.assertEqual(ctx.exception.code, "SESSION_NOT_FOUND")

    def test_multiline_invoke_uses_code_file_and_cleans_up(self) -> None:
        client = self._make_client()
        captured_args = []

        def fake_run_json(args, **kwargs):
            captured_args.extend(args)
            idx = args.index("--code-file")
            script_path = Path(args[idx + 1])
            self.assertTrue(script_path.is_file())
            self.assertIn("return 42;", script_path.read_text(encoding="utf-8"))
            return mock.MagicMock(ok=True, value=42)

        with mock.patch.object(client, "run_json", side_effect=fake_run_json):
            res = client.invoke("sess-1", "const x = 42;\nreturn 42;")

        self.assertEqual(res.value, 42)
        idx = captured_args.index("--code-file")
        # Ensure temp file was removed after invocation
        self.assertFalse(Path(captured_args[idx + 1]).exists())


if __name__ == "__main__":
    unittest.main()
