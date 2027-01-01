"""Unit tests for scripts/factory_config.py and scripts/execute_specialist.py."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "scripts"))

import execute_specialist  # noqa: E402
import factory_config      # noqa: E402


class TestAdapterAndConfig(unittest.TestCase):
    def test_load_default_config_and_actor_aliases(self):
        cfg = factory_config.load_config(REPO)
        self.assertEqual(cfg["desk_name"], "The Copy Desk")
        self.assertEqual(factory_config.actor_name("coordinator", cfg), "Nora")
        self.assertEqual(factory_config.normalize_actor("Nora", cfg), "coordinator")
        self.assertEqual(factory_config.normalize_actor("Vera", cfg), "researcher")
        self.assertEqual(factory_config.normalize_actor("Lyra", cfg), "writer")
        self.assertEqual(factory_config.normalize_actor("Ada", cfg), "editor")

    def test_parse_wire_spec_variants(self):
        spec = execute_specialist.parse_wire_spec(
            "wire: flag:factual -> author | Check storage benchmark || Confirm 180 GB/yr assumption"
        )
        self.assertIsNotNone(spec)
        self.assertEqual(spec["type"], "flag")
        self.assertEqual(spec["to"], "author")
        self.assertEqual(spec["meta"], {"flag": "factual"})
        self.assertEqual(spec["summary"], "Check storage benchmark")
        self.assertIn("180 GB/yr", spec["content"])

        self.assertIsNone(execute_specialist.parse_wire_spec("wire: none"))

    def test_classify_issue_respects_needs_research(self):
        self.assertEqual(
            execute_specialist.classify_issue({"dimension": "voice", "needs_research": True}),
            "researcher",
        )
        self.assertEqual(
            execute_specialist.classify_issue({"dimension": "technical-accuracy", "severity": "blocker", "needs_research": False}),
            "writer",
        )
        self.assertEqual(
            execute_specialist.classify_issue({"dimension": "technical-accuracy", "severity": "major"}),
            "researcher",
        )

    def test_prepare_dry_run_on_seeded_task(self):
        proc = subprocess.run(
            [
                sys.executable,
                str(REPO / "scripts" / "execute_specialist.py"),
                "prepare",
                "--role",
                "writer",
                "--task-id",
                "t002-state-expiry-explainer",
                "--round",
                "1",
                "--dry-run",
            ],
            capture_output=True,
            text=True,
            check=True,
        )
        data = json.loads(proc.stdout)
        self.assertEqual(data["status"], "prepared")
        self.assertEqual(data["project"], "example-protocol")
        self.assertTrue(data["project_pack_loaded"])
        prompt_path = Path(data["prompt_abs_path"])
        self.assertTrue(prompt_path.is_file())
        prompt_text = prompt_path.read_text(encoding="utf-8")
        self.assertIn("Nora", prompt_text)
        self.assertIn("Meridian", prompt_text)
        # Clean up generated dry-run prompt artifact
        prompt_path.unlink(missing_ok=True)
        try:
            prompt_path.parent.rmdir()
        except OSError:
            pass

    def test_route_on_seeded_task(self):
        proc = subprocess.run(
            [
                sys.executable,
                str(REPO / "scripts" / "execute_specialist.py"),
                "route",
                "--task-id",
                "t002-state-expiry-explainer",
            ],
            capture_output=True,
            text=True,
            check=True,
        )
        data = json.loads(proc.stdout)
        self.assertEqual(data["verdict"], "accept")
        self.assertEqual(data["next"]["action"], "none")
        plan_path = REPO / data["plan_file"]
        plan_path.unlink(missing_ok=True)
        try:
            plan_path.parent.rmdir()
        except OSError:
            pass

    def test_save_and_reload_custom_config(self):
        with tempfile.TemporaryDirectory() as tmp:
            tpath = Path(tmp)
            cfg = factory_config.load_config(tpath)
            cfg["actors"]["author"]["name"] = "Jane"
            cfg["actors"]["coordinator"]["name"] = "Chief"
            factory_config.save_config(cfg, tpath)
            reloaded = factory_config.load_config(tpath)
            self.assertEqual(factory_config.actor_name("author", reloaded), "Jane")
            self.assertEqual(factory_config.normalize_actor("Jane", reloaded), "author")
            self.assertEqual(factory_config.normalize_actor("Chief", reloaded), "coordinator")


if __name__ == "__main__":
    unittest.main()
