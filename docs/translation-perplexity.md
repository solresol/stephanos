# Golden 100 translation scores versus published log-perplexity

The normal daily prompt evaluator builds
`reference_site/statistics/translation_perplexity.{html,svg,csv}` for the
approved paper Kappa corpus. No API calls, schema changes or new dependencies
are needed for this report. Reproduce the report independently using:
`uv run translation_perplexity.py prompt_evaluation_rows.csv /tmp/perplexity-preview`.

Published loss: Jakub Pachocki, [Perplexity and Intelligence](https://openai.com/index/perplexity-and-intelligence/),
OpenAI, accessed 1 December 2026 (Sydney). Values are the `Released models`
series in the chart payload, not digits transcribed from the plotted image.
The protected internal software-corpus evaluation is not interchangeable
with public tests using different text or tokenizers. A group value is not
assigned to an unpublished sibling (e.g. Astra vs Sol or Chat vs Codex).
Numbers for prerelease or unreleased models do not get joined.

The Golden 100 fingerprint records the complete set of six public
identifiers in `prompt_evaluation_rows.csv`: corpus order and source row,
lemma, approved human translation, Greek source text version and document.
The baseline was checked against the published GPT-5.5 V1 rows. Update
the fingerprint only after a deliberate cohort revision, not to make new
points appear. Duplicate or partial cohorts, missing scores, and unexpected
API model IDs cannot reach the plotted series. The report is descriptive;
chrF++ is automated reference overlap, not human assessment.

As of 1 December 2026 Raksasa PostgreSQL read-only inspection found no
GPT-6.x Golden 100 comparison rows or corresponding prompt profiles. The
translation service's Sol 6.2 cutover is a different population/workflow.
Backfill should use separate immutable benchmark profiles, equivalent
prompts V1/V2/V3, the fixed Kappa source and approved references, and
record actual response model/reasoning metadata. Do not use the live
publication translation queue to substitute for the benchmark. Confirm
exact API identities, billing/project permissions and a bounded estimate
before submitting requests.
