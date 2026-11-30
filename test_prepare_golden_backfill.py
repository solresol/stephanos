from copy import deepcopy
import unittest
from unittest.mock import patch

import prepare_golden_backfill as backfill


class GoldenBackfill(unittest.TestCase):
    def setUp(self):
        self.rows, self.saved = [], {}
        for version in (1, 2, 3):
            for i in range(1, 101):
                run_id = 1000*version+i
                self.rows.append(dict(corpus="paper_kappa_review", profile_name="gpt-5.6-sol",
                    profile_version=version, run_id=run_id, corpus_order=i,
                    corpus_source_row_id=i, lemma_id=i, human_translation_id=i,
                    source_text_version_id=i, source_document="meineke"))
                self.saved[run_id] = dict(input_tokens=1000, output_tokens=150,
                    request_payload_json=dict(exact_payload=True, method="POST", url="/v1/responses",
                        body=dict(model="gpt-5.6-sol", reasoning={"effort":"medium"},
                                  input="Synthetic", instructions=f"Prompt {version}")))
        p = patch.object(backfill, "GOLDEN_SHA256", backfill.cohort_hash(self.rows[:100]))
        p.start()
        self.addCleanup(p.stop)

    def test_only_model_retention_and_cap_change(self):
        before = deepcopy(self.saved)
        requests, index = backfill.prepare(self.rows, self.saved, "gpt-6.2-astra")
        self.assertFalse(index["submission"])
        self.assertEqual(len({row["custom_id"] for row in requests}), 300)
        for req, entry in zip(requests, index["entries"]):
            old = before[entry["baseline_run_id"]]["request_payload_json"]["body"]
            self.assertEqual(req["body"], dict(old, model="gpt-6.2-astra", store=False,
                max_output_tokens=backfill.CAP_FLOOR[entry["prompt_version"]]))
            self.assertEqual(backfill.digest(req), entry["replay_request_sha256"])
        self.assertEqual(self.saved, before)

    def test_reject_edited_cohort_and_nonexact_body(self):
        with self.assertRaisesRegex(ValueError, "cohort mismatch"):
            backfill.prepare(self.rows[:-1], self.saved, "gpt-6.2-sol")
        self.saved[1001]["request_payload_json"]["exact_payload"] = False
        with self.assertRaisesRegex(ValueError, "Not an exact"):
            backfill.prepare(self.rows, self.saved, "gpt-6.2-sol")
