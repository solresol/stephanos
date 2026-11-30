"""Validate a completed Golden 100 Batch response file. No writes by default."""
from __future__ import annotations

import argparse
from hashlib import sha256
import json
import os
from pathlib import Path

from prepare_golden_backfill import PRICES, SOURCE_PROFILE, digest, validate_groups
from translation_perplexity import GOLDEN_SHA256, IDENTITY, VERSIONS, cohort_hash


def read_jsonl(raw):
    return [json.loads(line) for line in raw.splitlines() if line.strip()]


def validate(manifest, submitted, returned, *, batch_id):
    model = manifest.get("model")
    if (model not in PRICES or manifest.get("cohort") != "paper_kappa_review"
            or manifest.get("cohort_sha256") != GOLDEN_SHA256 or not batch_id.startswith("batch_")):
        raise ValueError("Unexpected manifest, model or provider batch ID")
    if sha256(submitted).hexdigest() != manifest.get("batch_file_sha256"):
        raise ValueError("Request file hash mismatch")
    expected, requests, results = {}, {}, {}
    versions = {v: [] for v in VERSIONS}
    for e in manifest["entries"]:
        version = e["prompt_version"]
        identity = e["cohort_identity"]
        k = f"golden100-{model}-v{version}-{int(identity['corpus_order']):03}"
        if e["custom_id"] != k or k in expected:
            raise ValueError(f"Invalid or duplicate manifest ID: {k}")
        expected[k] = e
        versions[version].append(identity)
    if any(len(v) != 100 or cohort_hash(v) != GOLDEN_SHA256 for v in versions.values()):
        raise ValueError("Expected the same complete 100-passage cohort in V1, V2 and V3")
    if len({e["baseline_run_id"] for e in expected.values()}) != 300:
        raise ValueError("Baseline IDs must be distinct across all 300 cells")

    for request in read_jsonl(submitted):
        key = request["custom_id"]
        if (key not in expected or key in requests or
                digest(request) != expected[key]["replay_request_sha256"]):
            raise ValueError(f"Unrecognized, duplicate or changed request: {key}")
        body = request["body"]
        if (request["url"] != "/v1/responses" or request["method"] != "POST"
                or body["model"] != model or body["store"] is not False
                or body["reasoning"]["effort"] != "medium"):
            raise ValueError(f"Unexpected request routing or settings: {key}")
        requests[key] = request
    if requests.keys() != expected.keys():
        raise ValueError("Request IDs do not exactly match manifest")

    for result in read_jsonl(returned):
        key = result["custom_id"]
        if key not in expected or key in results:
            raise ValueError(f"Unknown or duplicate response ID: {key}")
        response = result.get("response") or {}
        body = response.get("body") or {}
        # Do not infer snapshot aliases. An unexpected snapshot requires review.
        if (result.get("error") or response.get("status_code") != 200
                or body.get("error") or body.get("status") != "completed"
                or body.get("model") != model or body.get("incomplete_details")
                or not response.get("request_id") or not body.get("id")):
            raise ValueError(f"Unsuccessful, materially incomplete or wrong-model response: {key}")
        calls = [out for out in body["output"] if out.get("type") == "function_call"]
        if len(calls) != 1 or calls[0].get("name") != "submit_translation":
            raise ValueError(f"Expected exactly one submit_translation tool call: {key}")
        if calls[0].get("status") not in (None, "completed"):
            raise ValueError(f"Translation tool call did not complete: {key}")
        arguments = json.loads(calls[0]["arguments"])
        translation = arguments.get("translation")
        if not isinstance(translation, str) or not translation.strip():
            raise ValueError(f"Missing translation text: {key}")
        usage = body["usage"]
        inp, out, total = (usage[k] for k in ("input_tokens", "output_tokens", "total_tokens"))
        reasoning = (usage.get("output_tokens_details") or {}).get("reasoning_tokens", 0)
        if (any(type(v) is not int for v in (inp, out, total, reasoning)) or inp <= 0 or out <= 0
                or total != inp + out or not 0 <= reasoning <= out
                or out > requests[key]["body"]["max_output_tokens"]):
            raise ValueError(f"Invalid usage or exceeded cap: {key}")
        results[key] = dict(expected[key], request=requests[key], batch_id=batch_id,
                            translation=translation.strip(), model=body["model"],
                            provider_response_id=body["id"], provider_request_id=response["request_id"],
                            result_sha256=digest(result), input_tokens=inp, output_tokens=out,
                            total_tokens=total, reasoning_tokens=reasoning)
    if results.keys() != expected.keys():
        raise ValueError(f"Require all 300 successful rows; received {len(results)}")
    for key in ("provider_response_id", "provider_request_id"):
        if len({r[key] for r in results.values()}) != 300:
            raise ValueError(f"Duplicate {key} in provider output")
    return list(results.values())


def check_archives(cur, groups, results):
    """Recheck current cohort IDs, exact archived prompt bodies, and actual raw source IDs."""
    baselines = {r["run_id"]: r for group in groups.values() for r in group}
    cur.execute("""SELECT tr.id, tr.source_text_version_id, tr.request_payload_json, tr.model,
                          pv.prompt_text, pv.uses_guidance_context
                     FROM translation_runs tr
                     JOIN translation_prompt_profile_versions pv ON pv.id=tr.profile_version_id
                    WHERE tr.id=ANY(%s)""", (list(baselines),))
    archives = {r[0]: r[1:] for r in cur.fetchall()}
    metadata = {}
    for plan in results:
        version = plan["prompt_version"]
        run_id = plan["baseline_run_id"]
        base = baselines[run_id]
        source_id, old, model, prompt_text, uses_guidance = archives[run_id]
        if (int(base["profile_version"]) != version
                or any(str(base[k]) != plan["cohort_identity"][k] for k in IDENTITY)
                or str(source_id) != plan["cohort_identity"]["source_text_version_id"]
                or model != SOURCE_PROFILE or old.get("exact_payload") is not True
                or digest(old["body"]) != plan["baseline_body_sha256"]):
            raise ValueError(f"Current baseline provenance differs: {run_id}")
        body = plan["request"]["body"]
        replay = dict(old["body"], model=plan["model"], store=False,
                      max_output_tokens=body["max_output_tokens"])
        if body != replay:
            raise ValueError(f"Unexpected change to archived request body: {run_id}")
        anchor = (prompt_text, uses_guidance)
        if version in metadata and metadata[version] != anchor:
            raise ValueError(f"Baseline V{version} metadata is not uniform")
        metadata[version] = anchor
    return metadata


def insert_arm(cur, arm, results, metadata):
    from translate_lemmas import insert_run

    cur.execute("""INSERT INTO translation_prompt_profiles (name, style_kind, description, active)
                        VALUES (%s, 'literal', %s, FALSE) RETURNING id""",
                (arm, f"Imported Golden 100 replay only, provider Batch {results[0]['batch_id']}"))
    profile_id = cur.fetchone()[0]
    version_ids = {}
    for version, (prompt, uses_guidance) in metadata.items():
        cur.execute("""INSERT INTO translation_prompt_profile_versions
                       (profile_id, version, prompt_text, notes, active, uses_guidance_context,
                        approved_human_only, default_model, default_api_mode, default_reasoning_effort)
                        VALUES (%s,%s,%s,%s,FALSE,%s,TRUE,%s,'responses','medium') RETURNING id""",
                    (profile_id, version, prompt, "Exact archived GPT-5.6 Sol Golden 100 request replay.",
                     uses_guidance, arm))
        version_ids[version] = cur.fetchone()[0]

    for r in results:
        lemma_id = int(r["cohort_identity"]["lemma_id"])
        source_id = int(r["cohort_identity"]["source_text_version_id"])
        version_id = version_ids[r["prompt_version"]]
        cur.execute("""INSERT INTO translation_run_requests
                       (lemma_id,profile_id,profile_version_id,source_text_version_id,
                        requested_runs,model,status,created_by,started_at,finished_at,
                        api_mode,reasoning_effort)
                       VALUES (%s,%s,%s,%s,1,%s,'completed',%s,NOW(),NOW(),'responses','medium')
                       RETURNING id""",
                    (lemma_id, profile_id, version_id, source_id, arm,
                     f"import_golden_backfill.py:{r['batch_id']}"))
        request_id = cur.fetchone()[0]
        request_payload = dict(r["request"], exact_payload=True, transport="batch",
                               api_mode="responses", provider_batch_id=r["batch_id"],
                               provider_request_id=r["provider_request_id"],
                               provider_response_id=r["provider_response_id"],
                               result_sha256=r["result_sha256"],
                               baseline_run_id=r["baseline_run_id"])
        insert_run(cur, request_id=request_id, lemma_id=lemma_id, profile_id=profile_id,
                   profile_version_id=version_id, source_text_version_id=source_id, run_index=1,
                   model=r["model"], temperature=None, top_p=None, translation_text=r["translation"],
                   tokens_used=r["total_tokens"], input_tokens=r["input_tokens"],
                   output_tokens=r["output_tokens"], reasoning_tokens=r["reasoning_tokens"],
                   api_mode="responses", reasoning_effort="medium", status="completed",
                   public_eligible=False, public_block_reason="Golden 100 benchmark only",
                   request_payload=request_payload)


def database_check(results, *, apply):
    # Force the historical lookup and all default checks to use a read-only connection.
    os.environ["PGOPTIONS"] = "-c default_transaction_read_only=on -c statement_timeout=45000"
    from db import get_connection
    from generate_translation_prompt_evaluation import fetch_comparison_rows

    groups = validate_groups(fetch_comparison_rows(approved_human_only=True, corpus="paper_kappa_review"))
    arm = results[0]["model"]
    with get_connection() as connection, connection.cursor() as cur:
        connection.set_session(readonly=not apply, isolation_level="SERIALIZABLE")
        if apply:
            # Also block changes to cohort selection while we verify and insert.
            cur.execute("SELECT pg_advisory_xact_lock(1225132610)")
            cur.execute("LOCK TABLE translation_prompt_profiles, translation_prompt_profile_versions "
                        "IN SHARE ROW EXCLUSIVE MODE")
        cur.execute("SELECT id FROM translation_prompt_profiles WHERE name=%s", (arm,))
        if cur.fetchone() is not None:
            raise ValueError(f"Profile already exists; never overwrite or partially import: {arm}")
        if apply:
            cur.execute("LOCK TABLE human_translations, lemma_source_text_versions, assembled_lemmas "
                        "IN SHARE MODE NOWAIT")
            # Do not rely on a pre-lock view if the source/reference authority changed.
            groups = validate_groups(fetch_comparison_rows(approved_human_only=True,
                                                           corpus="paper_kappa_review"))
        metadata = check_archives(cur, groups, results)
        if apply:
            insert_arm(cur, arm, results, metadata)
    return arm


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("submitted_jsonl", type=Path)
    parser.add_argument("returned_jsonl", type=Path)
    parser.add_argument("--batch-id", required=True)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check-db", action="store_true", help="also verify the live cohort, read-only")
    mode.add_argument("--apply", action="store_true", help="explicitly insert one validated arm")
    args = parser.parse_args()
    manifest = json.loads(args.manifest.read_text(encoding="utf-8"))
    result = validate(manifest, args.submitted_jsonl.read_bytes(), args.returned_jsonl.read_bytes(),
                      batch_id=args.batch_id)
    if args.check_db or args.apply:
        database_check(result, apply=args.apply)
    print(f"{'Imported' if args.apply else 'Validated; not imported'} "
          f"{len(result)} {manifest['model']} benchmark translations for {args.batch_id}")


if __name__ == "__main__":
    main()
