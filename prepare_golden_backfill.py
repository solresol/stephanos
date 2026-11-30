"""Prepare, never submit, a local Golden 100 GPT-6.2 Batch replay.

Run using the authorized Stephanos service profile. Output contains exact archived
translation prompts and must not be committed or published.
"""
from __future__ import annotations

import argparse
from collections import Counter
from copy import deepcopy
from hashlib import sha256
import json
import math
from pathlib import Path
from typing import Iterable

from translation_perplexity import GOLDEN_SHA256, IDENTITY, VERSIONS, cohort_hash

PRICES = {"gpt-6.2-astra": (8., 40.), "gpt-6.2-sol": (2., 10.)}
SOURCE_PROFILE = "gpt-5.6-sol"
CAP_FLOOR = {1: 384, 2: 512, 3: 768}
PRICING_DOCS = "https://developers.openai.com/api/docs/models/"
BENCHMARK = "paper_kappa_review"


def json_string(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def digest(value):
    return sha256(json_string(value).encode()).hexdigest()


def validate_groups(rows: Iterable[dict]):
    grouped = {v: [] for v in VERSIONS}
    for row in rows:
        if row["profile_name"] == SOURCE_PROFILE and row["corpus"] == BENCHMARK:
            version = int(row["profile_version"])
            if version in grouped:
                grouped[version].append(row)
    for version, group in grouped.items():
        if len(group) != 100 or cohort_hash(group) != GOLDEN_SHA256:
            raise ValueError(f"V{version} cohort mismatch: expected 100 exact Greek/reference pairs")
        group.sort(key=lambda row: int(row["corpus_order"]))
    ids = [row["run_id"] for group in grouped.values() for row in group]
    if len(ids) != len(set(ids)):
        raise ValueError("Historical run IDs are not unique")
    return grouped


def prepare(rows, archived, model):
    group = validate_groups(rows)
    input_price, output_price = PRICES[model]
    requests, entries, versions = [], [], {}
    for version, items in group.items():
        recorded = [archived[row["run_id"]] for row in items]
        output_cap = max(CAP_FLOOR[version],
                         128 * math.ceil(2 * max(r["output_tokens"] for r in recorded) / 128))
        for public_row, saved in zip(items, recorded):
            old = saved["request_payload_json"]
            body = old.get("body")
            if (old.get("exact_payload") is not True or old.get("url") != "/v1/responses"
                    or old.get("method") != "POST" or not isinstance(body, dict)
                    or body.get("model") != SOURCE_PROFILE
                    or body.get("reasoning", {}).get("effort") != "medium"
                    or body.get("store") not in (None, False)
                    or not saved["input_tokens"] or not saved["output_tokens"]):
                raise ValueError(f"Not an exact, metered baseline request: {public_row['run_id']}")
            if set(body) - {"model", "reasoning", "input", "instructions", "tool_choice", "tools", "store"}:
                raise ValueError(f"Unexpected fields in historical request: {public_row['run_id']}")
            payload = deepcopy(body)
            payload.update(model=model, max_output_tokens=output_cap, store=False)
            custom_id = f"golden100-{model}-v{version}-{int(public_row['corpus_order']):03}"
            request = dict(custom_id=custom_id, method="POST", url="/v1/responses", body=payload)
            requests.append(request)
            entries.append({
                "custom_id": custom_id,
                "baseline_run_id": public_row["run_id"],
                "prompt_version": version,
                "cohort_identity": {key: str(public_row[key]) for key in IDENTITY},
                "baseline_body_sha256": digest(body),
                "replay_request_sha256": digest(request),
            })
        historical_input = sum(r["input_tokens"] for r in recorded)
        historical_output = sum(r["output_tokens"] for r in recorded)
        # Input is estimated, not capped at the API. Apply 25% margin and no
        # discounted caching. Output can't exceed the configured billed cap.
        input_estimate = math.ceil(historical_input * 1.25)
        versions[str(version)] = dict(requests=100, historical_input=historical_input,
            historical_output=historical_output, max_output_tokens_per_call=output_cap,
            expected_batch_usd=round((historical_input*input_price+
                                     historical_output*output_price)/2e6, 6),
            planning_ceiling_batch_usd=round((input_estimate*input_price+
                                             output_cap*100*output_price)/2e6, 6))
    return requests, dict(model=model, cohort=BENCHMARK, cohort_sha256=GOLDEN_SHA256,
                          pricing_source=PRICING_DOCS+model, submission=False,
                          versions=versions, entries=entries)


def read_source():
    import os

    os.environ["PGOPTIONS"] = "-c default_transaction_read_only=on -c statement_timeout=45000"
    from db import get_connection
    from generate_translation_prompt_evaluation import fetch_comparison_rows

    rows = fetch_comparison_rows(approved_human_only=True, corpus=BENCHMARK)
    groups = validate_groups(rows)
    ids = [row["run_id"] for group in groups.values() for row in group]
    with get_connection(dict_cursor=True) as connection, connection.cursor() as cur:
        cur.execute("SHOW transaction_read_only")
        if cur.fetchone()["transaction_read_only"] != "on":
            raise RuntimeError("Refusing a non-read-only database session")
        cur.execute("""SELECT id, input_tokens, output_tokens, request_payload_json
                        FROM translation_runs WHERE id=ANY(%s)""", (ids,))
        archive = {row["id"]: row for row in cur.fetchall()}
    return rows, archive


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("private_new_directory", type=Path)
    args = parser.parse_args()
    rows, archive = read_source()
    plans = {model: prepare(rows, archive, model) for model in PRICES}
    directory = args.private_new_directory
    directory.mkdir(mode=0o700, exist_ok=False)
    for model, (requests, index) in plans.items():
        payload = ("\n".join(map(json_string, requests))+"\n").encode()
        index["batch_file_sha256"] = sha256(payload).hexdigest()
        (directory / (model+".private.jsonl")).write_bytes(payload)
        (directory / (model+".manifest.json")).write_text(json_string(index)+"\n", encoding="utf-8")
        print(model, index["batch_file_sha256"], json_string(index["versions"]))


if __name__ == "__main__":
    main()
