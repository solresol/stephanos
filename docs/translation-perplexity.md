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

## No-spend replay preparation

As the service account with the existing guarded PostgreSQL profile, use
`uv run prepare_golden_backfill.py /absolute/private/new-directory`. This
opens read-only transactions and does not upload files, submit requests,
create profiles, enqueue work or mutate the database. The two private
JSONL files have 300 unique IDs each (V1/V2/V3 × 100). The manifest binds
each to the exact public source/reference identity and hashes the old body,
new request and whole JSONL. Keep the payloads off the website and out of
Git because archived bodies may include contextual guidance. V1–V3 replay
the stored historical inputs, instructions, tools and medium reasoning;
the only request changes are API model, disabled response storage and the
per-version output cap. An incomplete model response is not a scored
translation or permission to retry.

Before a paid run, verify Batch quota and retention posture of the existing
project. Submit only selected SHA-verified files to the Batch Responses
endpoint, with a local ledger of uploaded file and batch IDs to prevent
double submission. No script submits requests.

After a Batch is complete, match its input file ID and downloaded output file
ID to the provider Batch ID in that ledger. Confirm there is no error file.
Then validate the complete downloaded output and archived source:
`uv run import_golden_backfill.py MANIFEST REQUEST_JSONL OUTPUT_JSONL --batch-id BATCH_ID --check-db`.
Without the mode flag the validation is entirely offline. Any partial,
duplicate, unexpected model (including an unconfirmed snapshot alias),
invalid tool result, or cohort drift makes the whole arm fail validation.
Once the read-only check passes, explicitly rerun with `--apply` in a
maintenance window to insert an entire completed arm transactionally.
Reapplying to an existing profile fails rather than overwriting it. The
new profile is inactive, all request rows are already completed, and all
runs are marked non-public for translation display. The existing benchmark
generator still reads completed runs by profile, so a valid arm can appear
in the public aggregate chart without changing the production translation
pipeline or the approved human references.

Observed input/output tokens and a nonbinding planning ceiling per version
are in the manifest. The ceiling uses output cap × requests, historical
input × 1.25, no cache credit and the official 50% Batch price; model
tokenization could exceed the input estimate. A cap or budget can
affect successful completion and is not an instruction to retry above it.
