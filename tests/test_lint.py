"""Unit tests for scripts/factory_lint.py."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "scripts"))

import factory_lint  # noqa: E402


class TestFactoryLint(unittest.TestCase):
    def test_parse_brief_meta_coerces_types(self):
        brief = (
            "---\n"
            "project: example-protocol\n"
            "type: technical-deep-dive\n"
            "word_limit: 650\n"
            "profile: false\n"
            "target: none\n"
            "---\n\n"
            "# Title\nBody text.\n"
        )
        meta, body = factory_lint.parse_brief_meta(brief)
        self.assertEqual(meta["project"], "example-protocol")
        self.assertEqual(meta["type"], "technical-deep-dive")
        self.assertEqual(meta["word_limit"], 650)
        self.assertIs(meta["profile"], False)
        self.assertIsNone(meta["target"])
        self.assertTrue(body.startswith("# Title"))

    def test_flags_em_dash_slop_and_word_cap(self):
        draft = "This revolutionary tool — built to unlock value — exceeds cap."
        res = factory_lint.lint_draft(draft, word_limit=5)
        self.assertFalse(res["pass"])
        joined = "\n".join(res["errors"])
        self.assertIn("exceeds limit", joined)
        self.assertIn("em dash", joined)
        self.assertIn("revolutionary", joined)
        self.assertIn("unlock", joined)

    def test_ignores_code_blocks_and_direct_quotes_for_em_dash(self):
        draft = (
            "She wrote “one — two” cleanly.\n\n"
            "```bash\npython3 scripts/factory_lint.py --json draft.md\n```\n"
        )
        res = factory_lint.lint_draft(draft)
        self.assertTrue(res["pass"], res["errors"])

    def test_declarative_project_lint_rules(self):
        bad = "Project Lattice offers infinitely scalable state rent for trustless apps."
        res = factory_lint.lint_draft(bad, project="example-protocol")
        self.assertFalse(res["pass"])
        errs = "\n".join(res["errors"])
        warns = "\n".join(res["warnings"])
        self.assertIn("Project Lattice", errs)
        self.assertIn("infinitely scalable", errs)
        self.assertIn("state rent", errs)
        self.assertIn("trustless", warns)

    def test_seeded_demo_drafts_pass_lint(self):
        for rel, proj, cap in (
            ("tasks/t001-local-first-sync/draft-v2.md", None, 450),
            ("tasks/t002-state-expiry-explainer/draft-v2.md", "example-protocol", 650),
        ):
            text = (REPO / rel).read_text(encoding="utf-8")
            res = factory_lint.lint_draft(text, project=proj, word_limit=cap)
            self.assertTrue(res["pass"], f"{rel} failed lint: {res['errors']}")


if __name__ == "__main__":
    unittest.main()
