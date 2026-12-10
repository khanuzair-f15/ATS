"""Cluster canonical integrity repairs (JI-PROMPT-2026-12-08-01, OP-A).

PERF-2026-12-08-02: the deferred ``cluster_has_canonical`` constraint
trigger evaluated the queued event's ``NEW.canonical_job_id``. When
canonical ownership flipped later in the same transaction (all jobs
of one ingest share ``first_seen_at``, so the tie-break falls to the
lowest id), the stale event value aborted the whole ingest commit
even though final in-transaction state was consistent.

Fix without weakening the constraint: the trigger function now
re-reads the CURRENT ``job_cluster`` row at deferred-evaluation
time and validates that row's ``canonical_job_id`` against current
``job`` state. A cluster deleted by a same-transaction union has no
current row and needs no canonical. Additionally, a deferred
trigger on ``job`` cluster-membership changes validates the
affected clusters against current state, so moving the canonical
member out of a cluster without transferring ownership is caught
even when no ``job_cluster`` row was updated (strengthening, not
weakening: every previously-checked state is still checked, plus
job-side membership changes).

Migration numbering: provisional 0028 with down_revision
"0027_enrichment"; final revision id and down_revision are set at
integration reservation time. HOSTED APPLICATION IS NOT AUTHORIZED
by this migration's existence; it is disposable-DB tested locally.
"""
from __future__ import annotations

from alembic import op

revision = "0029_cluster_canonical_fix"
down_revision = "0028_enrichment"
branch_labels = None
depends_on = None

UPGRADE_STATEMENTS = (
    """
    CREATE OR REPLACE FUNCTION assert_cluster_canonical() RETURNS trigger
    LANGUAGE plpgsql AS $$
    DECLARE
      current_canonical uuid;
    BEGIN
      SELECT canonical_job_id INTO current_canonical
        FROM job_cluster WHERE id = NEW.id;
      IF NOT FOUND THEN
        RETURN NULL;  -- cluster unioned away in this transaction
      END IF;
      IF NOT EXISTS (SELECT 1 FROM job
                     WHERE id = current_canonical
                       AND cluster_id = NEW.id
                       AND is_canonical) THEN
        RAISE EXCEPTION
          'cluster % has no canonical job (canonical_job_id=%)',
          NEW.id, current_canonical;
      END IF;
      RETURN NULL;
    END $$
    """,
    """
    CREATE FUNCTION assert_job_cluster_canonical() RETURNS trigger
    LANGUAGE plpgsql AS $$
    DECLARE
      cid uuid;
      current_canonical uuid;
    BEGIN
      FOREACH cid IN ARRAY ARRAY[OLD.cluster_id, NEW.cluster_id] LOOP
        IF cid IS NULL THEN
          CONTINUE;
        END IF;
        SELECT canonical_job_id INTO current_canonical
          FROM job_cluster WHERE id = cid;
        IF NOT FOUND THEN
          CONTINUE;  -- cluster unioned away in this transaction
        END IF;
        IF NOT EXISTS (SELECT 1 FROM job
                       WHERE id = current_canonical
                         AND cluster_id = cid
                         AND is_canonical) THEN
          RAISE EXCEPTION
            'cluster % has no canonical job (canonical_job_id=%)',
            cid, current_canonical;
        END IF;
      END LOOP;
      RETURN NULL;
    END $$
    """,
    """
    CREATE CONSTRAINT TRIGGER job_cluster_membership_canonical
    AFTER UPDATE OF cluster_id, is_canonical ON job
    DEFERRABLE INITIALLY DEFERRED FOR EACH ROW
    EXECUTE FUNCTION assert_job_cluster_canonical()
    """,
)

DOWNGRADE_STATEMENTS = (
    "DROP TRIGGER job_cluster_membership_canonical ON job",
    "DROP FUNCTION assert_job_cluster_canonical()",
    """
    CREATE OR REPLACE FUNCTION assert_cluster_canonical() RETURNS trigger
    LANGUAGE plpgsql AS $$
    BEGIN
      IF NOT EXISTS (SELECT 1 FROM job
                     WHERE id = NEW.canonical_job_id
                       AND cluster_id = NEW.id
                       AND is_canonical) THEN
        RAISE EXCEPTION
          'cluster % has no canonical job (canonical_job_id=%)',
          NEW.id, NEW.canonical_job_id;
      END IF;
      RETURN NULL;
    END $$
    """,
)


def upgrade() -> None:
    for statement in UPGRADE_STATEMENTS:
        op.execute(statement)


def downgrade() -> None:
    for statement in DOWNGRADE_STATEMENTS:
        op.execute(statement)
