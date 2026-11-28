"""Offline checks of model provenance and nightly handoff without model calls."""
from pathlib import Path
import unittest
from unittest.mock import Mock

import publication_budget as budget
import publication_rollout as rollout
from test_publication_budget import NOW, body, client


class PublicationRolloutTests(unittest.TestCase):
    def test_never_switch_until_every_legacy_gate_is_clear(self):
        cur = Mock()
        for row in ((1, 0, 0), (0, 1, 0), (0, 0, 1), (120, 4, 12), (0, 0, 0)):
            with self.subTest(row=row):
                cur.fetchone.return_value = row
                self.assertEqual(rollout.select_phase(cur), ("drain" if any(row) else "next", *row))

    def test_model_receipt_prevents_substitution_and_old_receipt_still_loads(self):
        legacy, quote1 = budget.quote_request(client(), body(), now=NOW)
        next_body, quote2 = budget.quote_request(client(), {**body(), "model": budget.NEXT_MODEL}, now=NOW)
        self.assertEqual(quote1["reserved_micro_usd"], quote2["reserved_micro_usd"])
        self.assertNotEqual(quote1["body_sha256"], quote2["body_sha256"])
        self.assertEqual((legacy["model"], quote1["model"]), (budget.MODEL,) * 2)
        self.assertEqual((next_body["model"], quote2["model"]), (budget.NEXT_MODEL,) * 2)
        self.assertTrue(budget.is_normal_publication("gpt-5.5", budget.NEXT_MODEL, 1, "enqueue_translation_runs.py"))
        self.assertFalse(budget.is_normal_publication("gpt-5.5", budget.NEXT_MODEL, 1, "human-eval:test"))
        self.assertFalse(budget.response_breaches_quote({"model": budget.NEXT_MODEL}, quote2))
        self.assertTrue(budget.response_breaches_quote({"model": budget.MODEL}, quote2))
        self.assertTrue(budget.response_breaches_quote({}, quote2))
        old_receipt = {key: value for key, value in quote1.items() if key != "model"}
        self.assertFalse(budget.response_breaches_quote({"model": budget.MODEL}, old_receipt))
        self.assertTrue(budget.response_breaches_quote({"model": budget.NEXT_MODEL}, old_receipt))

    def test_nightly_uses_one_budgeted_lane_and_does_not_enqueue_in_drain(self):
        script = Path(__file__).with_name("run_daily_pipeline.sh").read_text()
        lane = script.split("# Step 4e: Enqueue one", 1)[1].split("# Step 5r:", 1)[0]
        self.assertIn('if [ "$TRANSLATION_PUBLICATION_PHASE" = next ]; then', lane)
        self.assertIn('--profile-version 3', lane)
        self.assertIn('--publication-budget', lane)
        self.assertIn('--run-limit "$TRANSLATION_ENQUEUE_LIMIT"', lane)
        self.assertIn('--daily-token-limit "$TRANSLATION_PUBLICATION_DAILY_TOKEN_LIMIT"', lane)
        self.assertEqual(lane.count('--batch --batch-wait'), 1)


if __name__ == "__main__":
    unittest.main()
