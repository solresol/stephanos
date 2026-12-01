import math
import unittest
from unittest.mock import patch

import translation_perplexity as report


class GoldenCohort(unittest.TestCase):
    def setUp(self):
        self.rows = [dict(corpus="paper_kappa_review", profile_name="gpt-6.2-astra",
                          profile_version=3, model="gpt-6.2-astra", corpus_order=i,
                          corpus_source_row_id=i, lemma_id=i, human_translation_id=i,
                          source_text_version_id=i, source_document="meineke",
                          chrfpp=0.52) for i in range(1, 101)]
        self.addCleanup(patch.stopall)
        patch.object(report, "GOLDEN_SHA256", report.cohort_hash(self.rows)).start()

    @staticmethod
    def lookup(rows, profile="gpt-6.2-astra"):
        return next(r for r in report.compare(rows) if r["profile"] == profile
                    and r["prompt_version"] == 3)

    def test_matched_cohort_passes_at_published_loss(self):
        row = self.lookup(self.rows[::-1])
        self.assertEqual(row["status"], "Plotted")
        self.assertEqual(row["log_perplexity"], 0.761)
        self.assertAlmostEqual(row["perplexity"], math.exp(0.761))
        self.assertAlmostEqual(row["mean_chrfpp"], .52)

    def test_same_size_with_different_reference_fails(self):
        self.rows[0]["human_translation_id"] = 999
        self.assertEqual(self.lookup(self.rows)["status"], "Incomplete or different cohort")

    def test_unsupported_model_or_missing_loss_is_never_plotted(self):
        self.rows[0]["model"] = "gpt-6.2-sol"
        self.assertEqual(self.lookup(self.rows)["status"],
                         "Complete; returned model not mapped to published release")
        for row in self.rows:
            row["profile_name"] = "gpt-6.2-sol"
            row["model"] = "gpt-6.2-sol"
        result = self.lookup(self.rows, "gpt-6.2-sol")
        self.assertIsNone(result["log_perplexity"])
        self.assertEqual(result["status"], "Complete; no comparable published loss")

    def test_raw_perplexity_decreases_from_left_to_right(self):
        import matplotlib
        matplotlib.use("Agg")
        from matplotlib.figure import Figure

        points = [dict(profile="older", status="Plotted", prompt_version=3,
                       log_perplexity=.99, mean_chrfpp=.40),
                  dict(profile="newer", status="Plotted", prompt_version=3,
                       log_perplexity=.761, mean_chrfpp=.52)]
        with patch.object(Figure, "savefig", autospec=True) as save:
            report.plot(points, "unused.svg")
        fig = save.call_args.args[0]
        self.assertEqual(len(fig.axes), 3)
        for ax in fig.axes:
            left, right = ax.get_xlim()
            self.assertGreater(left, right)
        self.assertEqual(fig.axes[-1].get_xscale(), "linear")
        self.assertIn("base-model perplexity", fig.axes[-1].get_xlabel())
        for coll, loss in zip(fig.axes[-1].collections, (.99, .761)):
            self.assertAlmostEqual(coll.get_offsets()[0, 0], math.exp(loss))

    def test_chart_labels_distinguish_snapshots_and_use_actual_model_names(self):
        self.assertEqual(report.model_annotation("gpt-6.2-astra"), "GPT-6.2 Astra")
        self.assertEqual(report.model_annotation("gpt-5.4"), "GPT-5.4")
        self.assertEqual(report.model_annotation("gpt-4o-2024-05-13"),
                         "GPT-4o (2024-05-13)")
        self.assertNotEqual(report.model_annotation("gpt-4o-2024-05-13"),
                            report.model_annotation("gpt-4o-2024-11-20"))

    def test_chart_url_changes_when_svg_changes(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory

        with TemporaryDirectory() as tmp:
            svg = Path(tmp) / "translation_perplexity.svg"
            svg.write_bytes(b"<svg>original</svg>")
            first = report.chart_image_src(svg)
            self.assertTrue(first.startswith("translation_perplexity.svg?v="))
            self.assertEqual(first, report.chart_image_src(svg))
            svg.write_bytes(b"<svg>updated</svg>")
            self.assertNotEqual(first, report.chart_image_src(svg))

    def test_nonfinite_score_fails(self):
        self.rows[0]["chrfpp"] = "nan"
        self.assertEqual(self.lookup(self.rows)["status"], "Missing valid chrF++ scores")


if __name__ == "__main__":
    unittest.main()
