"""Unit tests for scripts/factory_events.py."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "scripts"))

import factory_events  # noqa: E402


class TestFactoryEvents(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self._orig = factory_events.EVENTS_FILE
        factory_events.EVENTS_FILE = Path(self._tmp.name) / "events.jsonl"

    def tearDown(self):
        factory_events.EVENTS_FILE = self._orig
        self._tmp.cleanup()

    def test_append_and_incremental_read(self):
        e1 = factory_events.append_event(
            "coordinator", "handoff", "Brief ready", task_id="t001", to="researcher", summary="New brief"
        )
        e2 = factory_events.append_event(
            "writer", "handoff", "", task_id="t001", to="editor",
            summary="Draft v1 ready", meta={"artifact": "draft-v1.md", "words": 320, "lint": "pass"},
        )
        self.assertEqual(e1["id"], 1)
        self.assertEqual(e2["id"], 2)
        self.assertEqual(factory_events.last_event_id(), 2)
        self.assertEqual([e["id"] for e in factory_events.read_events_after(1)], [2])

    def test_validates_meta_keys_and_flag_category(self):
        with self.assertRaises(ValueError):
            factory_events.append_event("coordinator", "note", "hi", meta={"bogus_key": 1})
        with self.assertRaises(ValueError):
            factory_events.append_event("coordinator", "flag", "hi", meta={"flag": "invalid"})
        evt = factory_events.append_event("editor", "flag", "verify stat", to="author", meta={"flag": "factual"})
        self.assertEqual(evt["meta"]["flag"], "factual")


if __name__ == "__main__":
    unittest.main()
