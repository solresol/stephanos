from copy import deepcopy
from hashlib import sha256
from unittest.mock import patch
import unittest

import import_golden_backfill as importer
import prepare_golden_backfill as prep
from test_prepare_golden_backfill import GoldenBackfill


def jsonl(rows):
    return ("\n".join(prep.json_string(r) for r in rows)+"\n").encode()


class ImportGolden(unittest.TestCase):
    def setUp(self):
        fixtures = GoldenBackfill()
        fixtures.setUp()
        self.addCleanup(fixtures.doCleanups)
        p = patch.object(importer, "GOLDEN_SHA256", prep.GOLDEN_SHA256)
        p.start()
        self.addCleanup(p.stop)
        requests, self.manifest = prep.prepare(fixtures.rows, fixtures.saved, "gpt-6.2-sol")
        self.submitted = jsonl(requests)
        self.manifest["batch_file_sha256"] = sha256(self.submitted).hexdigest()
        self.result = [
            {"custom_id": e["custom_id"], "error": None, "response": {
                "status_code": 200, "request_id": f"req_{i}", "body": {
                "id": f"resp_{i}", "status": "completed", "model": "gpt-6.2-sol",
                "output": [{"type": "function_call", "name": "submit_translation",
                            "arguments": '{"translation": "It is a city."}'}],
                "usage": {"input_tokens": 100, "output_tokens": 50, "total_tokens": 150}}}}
            for i, e in enumerate(self.manifest["entries"])
        ]

    def run_check(self, result):
        return importer.validate(self.manifest, self.submitted, jsonl(result), batch_id="batch_synthetic")

    def test_reordering_does_not_change_identity_mapping(self):
        complete = self.run_check(list(reversed(self.result)))
        self.assertEqual(len(complete), 300)
        self.assertEqual(complete[0]["baseline_run_id"], 3100)
        self.assertEqual(complete[0]["translation"], "It is a city.")
        self.assertEqual(complete[0]["prompt_version"], 3)
        self.assertEqual(complete[0]["cohort_identity"]["lemma_id"], "100")

    def test_reject_missing_and_duplicate_ids(self):
        with self.assertRaisesRegex(ValueError, "300"):
            self.run_check(self.result[:-1])
        with self.assertRaisesRegex(ValueError, "duplicate"):
            self.run_check(self.result[:-1]+self.result[:1])

    def test_reject_model_substitution_partial_and_tool_error(self):
        for key, value, pattern in (
            ("model", "gpt-6.2-astra", "wrong-model"),
            ("status", "incomplete", "incomplete"),
            ("output", [], "submit_translation"),
            ("output", [{"type": "function_call", "name": "submit_translation",
                         "arguments": '{"translation": ""}'}], "Missing translation"),
        ):
            rows = deepcopy(self.result)
            rows[0]["response"]["body"][key] = value
            with self.assertRaisesRegex(ValueError, pattern):
                self.run_check(rows)

    def test_request_checksum_is_required(self):
        self.submitted += b"\n"
        with self.assertRaisesRegex(ValueError, "hash mismatch"):
            self.run_check(self.result)
