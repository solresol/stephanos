"""Read-only selector for the existing nightly scholarly publication lane."""
from contextlib import closing
import sys

from publication_budget import HUMAN_EVALUATION_PATTERNS, MODEL, NEXT_MODEL


DRAIN_QUERY = """
WITH legacy_requests AS (
    SELECT r.id, r.status
    FROM translation_run_requests r
    JOIN translation_prompt_profiles p ON p.id = r.profile_id
    WHERE p.name = 'gpt-5.5' AND r.requested_runs = 1
      AND COALESCE(r.model, '') IN (%s, '')
      AND NOT (LOWER(COALESCE(r.created_by, '')) LIKE ANY(%s))
), unresolved AS (
    SELECT i.id
    FROM openai_batch_items i
    JOIN openai_batch_jobs j ON j.id = i.batch_job_id
    LEFT JOIN legacy_requests r ON r.id = i.local_id
    WHERE i.purpose = 'translation'
      AND (j.status NOT IN ('completed','failed','expired','cancelled')
           OR i.status = 'submitted'
           OR (
                i.metadata ? 'publication_budget'
                AND i.metadata->'publication_budget'->>'closed_at' IS NULL
           ))
      AND (
           r.id IS NOT NULL
           OR (
               i.metadata ? 'publication_budget'
               AND COALESCE(i.metadata->'publication_budget'->>'model',
                            i.metadata->>'model', j.model, %s) = %s
           )
      )
)
SELECT
    (SELECT count(*) FROM legacy_requests WHERE status = 'pending'),
    (SELECT count(*) FROM legacy_requests WHERE status = 'running'),
    (SELECT count(*) FROM unresolved)
"""


def select_phase(cur):
    cur.execute(DRAIN_QUERY, (MODEL, HUMAN_EVALUATION_PATTERNS, MODEL, MODEL))
    pending, running, unresolved = cur.fetchone()
    return ("drain" if pending or running or unresolved else "next"), pending, running, unresolved


def main():
    from db import get_connection

    with closing(get_connection()) as conn:
        conn.set_session(readonly=True)
        with conn.cursor() as cur:
            phase, pending, running, unresolved = select_phase(cur)
    model = MODEL if phase == "drain" else NEXT_MODEL
    print(
        f"Scholarly v3 publication: {phase}, {model}; "
        f"legacy pending={pending}, running={running}, uncollected or held={unresolved}",
        file=sys.stderr,
    )
    print(phase)


if __name__ == "__main__":
    main()
