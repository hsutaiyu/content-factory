"""Unit tests for scripts/factory_server.py HTTP API and state derivation."""

from __future__ import annotations

import json
import shutil
import sys
import tempfile
import threading
import unittest
import urllib.request
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "scripts"))

import factory_events  # noqa: E402
import factory_server  # noqa: E402


class TestFactoryServer(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self._tmp_path = Path(self._tmp.name)
        self._orig_events = factory_events.EVENTS_FILE
        self._orig_tasks = factory_server.TASKS_DIR
        self._orig_demo = factory_server.DEMO_WIRE_FILE

        shutil.copytree(REPO / "tasks", self._tmp_path / "tasks")
        factory_events.EVENTS_FILE = self._tmp_path / "events.jsonl"
        factory_server.TASKS_DIR = self._tmp_path / "tasks"
        factory_server.DEMO_WIRE_FILE = self._tmp_path / "tasks" / "demo-wire.jsonl"

        self.server = factory_server.make_server("127.0.0.1", 0)
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)
        factory_events.EVENTS_FILE = self._orig_events
        factory_server.TASKS_DIR = self._orig_tasks
        factory_server.DEMO_WIRE_FILE = self._orig_demo
        self._tmp.cleanup()

    def _get_json(self, path: str) -> dict:
        with urllib.request.urlopen(f"http://127.0.0.1:{self.port}{path}") as resp:
            return json.loads(resp.read().decode("utf-8"))

    def _post_json(self, path: str, payload: dict) -> dict:
        req = urllib.request.Request(
            f"http://127.0.0.1:{self.port}{path}",
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req) as resp:
            return json.loads(resp.read().decode("utf-8"))

    def test_auto_seeds_demo_wire_and_derives_states(self):
        state = self._get_json("/api/state")
        self.assertEqual(state["desk_name"], "The Copy Desk")
        self.assertEqual(state["actors"]["coordinator"]["name"], "Nora")
        by_id = {t["id"]: t for t in state["tasks"]}
        self.assertEqual(by_id["t001-local-first-sync"]["state"], "done")
        self.assertEqual(by_id["t002-state-expiry-explainer"]["state"], "needs_you")
        self.assertEqual(by_id["t002-state-expiry-explainer"]["brief"]["project_label"], "Meridian")
        self.assertEqual(state["stats"]["first_pass_stet"], 1)
        self.assertEqual(state["stats"]["marked"], 1)
        self.assertEqual(state["stats"]["needs_you"], 1)

    def test_artifact_endpoint_and_path_traversal_guard(self):
        res = self._get_json("/api/artifact?task=t002-state-expiry-explainer&file=draft-v2.md")
        self.assertTrue(res["ok"])
        self.assertEqual(res["kind"], "markdown")
        self.assertIn("state expiry", res["text"])

        status, body = factory_server.read_artifact("t002-state-expiry-explainer", "../brief.md")
        self.assertEqual(status, 400)
        self.assertFalse(body["ok"])

    def test_decision_and_event_endpoints(self):
        dec = self._post_json(
            "/api/decision",
            {
                "task_id": "t002-state-expiry-explainer",
                "verdict": "iterate",
                "comment": "Swap 'transparently' for 'automatically'.",
            },
        )
        self.assertTrue(dec["ok"])
        self.assertEqual(dec["task"]["state"], "sent_back")
        self.assertEqual(dec["task"]["turn"], "coordinator")

        ev = self._post_json(
            "/api/events",
            {
                "actor": "author",
                "type": "note",
                "task_id": "t002-state-expiry-explainer",
                "to": "coordinator",
                "content": "Ready for round 3 when you are.",
            },
        )
        self.assertTrue(ev["ok"])
        self.assertEqual(ev["event"]["actor"], "author")
        self.assertEqual(ev["event"]["to"], "coordinator")


if __name__ == "__main__":
    unittest.main()
