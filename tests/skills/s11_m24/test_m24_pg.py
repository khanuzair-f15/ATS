"""S11 M24 PG proofs against A's implementation (disposable PG16/PG17).

Schema: s11/design/s11_schema.sql (A). Code under test:
jobindex.skills.artifacts (A) + matching cursor/idf. Baseline
regression (gate3a-s1 m24_subset.sql, 22/22) runs separately in
run_proofs.py. Retention = exactly 2 epochs (Uzair Decision 2).

A4 follow-up (C2, HEAD fe7dd6a): F-S11-2/F-S11-3 closures integrated
— PgPointerStore pointer reads carry PG-pinned counts/gates and
``version_pointer`` (proof 1b now asserts REFUSAL of the forced-zero
staging, not the finding); publication fold uses ``recorded_seq``
(proof 6). STOP-1/2/3 rulings re-verified: fresh-read servability +
dict-retention cursor state (stop1_stop3), publish blocked with two
unresolved suspects at both the Python guard and the PG publish-guard
trigger (stop2). F-S11-4 was closed by A2; retention_b asserts the
fixed behaviour. Retention trigger drops publish E+2 -> E in-tx.
"""

from __future__ import annotations

import hashlib
import uuid
from datetime import UTC, datetime
from pathlib import Path

import pytest
from bundles import (
    BUILD_MANIFEST_SHA,
    registry_rows,
    synthetic_payload,
    synthetic_registry,
    write_bundle,
    write_weights,
)
from pgstore import fingerprint

from jobindex.skills.artifacts.loader import (
    ArtifactGate,
    SkillFeaturesUnavailable,
    classify_epoch_state,
    load_dictionary,
    load_weights,
)
from jobindex.skills.artifacts.manifest import (
    CorruptArtifactError,
    MissingArtifactError,
    canonical_json_bytes,
    load_manifest_file,
)
from jobindex.skills.artifacts.transitions import (
    PublishBlocked,
    StagedEpoch,
    StagedVersion,
    TransitionError,
    rollback_epoch,
    rollback_version,
    stage_and_activate,
    stage_and_publish_epoch,
)
from jobindex.skills.artifacts.weights import derive_weights_artifact, df_vector_hash
from jobindex.skills.matching import cursor as mc
from jobindex.skills.matching.idf import FORMULA_VERSION, score


def _pointer_for(bundle_dir, manifest_file="manifest_v1.json"):
    """Honest PG pointer for a test bundle (RM-C-SEC-05: pointer mandatory)."""
    from jobindex.skills.artifacts.loader import VersionPointer
    from jobindex.skills.artifacts.manifest import load_manifest_file

    m = load_manifest_file(bundle_dir, manifest_file)
    return VersionPointer(
        dict_version=m.dict_version,
        artifact_sha256=m.artifact_sha256,
        id_registry_sha256=m.id_registry_sha256,
        skill_count=m.counts.skills,
        alias_count=m.counts.aliases,
        mapping_count=m.counts.mappings,
        pending_alias_count=m.counts.pending_aliases,
        gate_q1_count=m.gates.q1_segregated_resolved,
        gate_q6_count=m.gates.q6_ambiguous_forms,
    )


pytestmark = pytest.mark.db

KEYRING = mc.KeyRing(current=mc.KeyBundle(kid="s11-test", secret=b"s11-test-secret-0123456789ab"))
SALT = b"s11-test-session-salt-0123456789"
PROBE_JOBS = {9001: (101, 102), 9002: (101,), 9003: (102, 103)}


def staged_version(
    bundle_dir: Path, manifest_file: str, payload: dict, new_rows=None
) -> StagedVersion:
    return StagedVersion(
        manifest=load_manifest_file(bundle_dir, manifest_file),
        build_manifest_sha256=BUILD_MANIFEST_SHA,
        new_skill_ids=new_rows if new_rows is not None else registry_rows(payload),
    )


def ensure_version(store, bundles, version: int) -> None:
    current = store.current_version()
    if current and current.dict_version == version:
        return
    status = store.version_status(version)
    if status == "superseded":
        rollback_version(store, version)
        return
    bundle_dir, manifest_file = bundles[f"v{version}"]
    payload = synthetic_payload(version)
    if version == 12:
        store.stage_version(
            staged_version(bundle_dir, manifest_file, payload, new_rows=((105, 12, None, None),))
        )
        store.execute("UPDATE skill_id_registry SET retired_in=12 WHERE skill_id=104")
        store.flip_version(12)
    else:
        stage_and_activate(store, staged_version(bundle_dir, manifest_file, payload))


def next_epoch(store, dict_version: int) -> int:
    return (
        store.raw(
            "SELECT coalesce(max(weights_epoch),0) FROM skill_weights_epoch WHERE dict_version=$1",
            dict_version,
        )
        or 0
    ) + 1


def publish_epoch(store, bundles, dict_version: int, df_seed: int) -> int:
    bundle_dir, manifest_file = bundles[f"v{dict_version}"]
    loaded = load_dictionary(
        bundle_dir, manifest_file, pointer=_pointer_for(bundle_dir, manifest_file)
    )
    epoch = next_epoch(store, dict_version)
    artifact = write_weights(
        bundle_dir, loaded.skill_ids, dict_version=dict_version, epoch=epoch, df_seed=df_seed
    )
    stage_and_publish_epoch(
        store,
        StagedEpoch(
            artifact=artifact,
            input_fingerprint_hex=fingerprint(f"in-{dict_version}-{epoch}"),
            permission_fingerprint_hex=fingerprint(f"perm-{dict_version}-{epoch}"),
            trigger_kind="freshness_refresh",
            trigger_ref="s11-m24",
        ),
    )
    return epoch


def serve_epoch(store, bundles, dict_version: int, epoch: int):
    """Currency-checked epoch serving (design §7.1 servability)."""
    state = store.epoch_state(dict_version, epoch)
    if state not in ("current", "superseded_safe"):
        raise SkillFeaturesUnavailable(f"epoch ({dict_version},{epoch}) state {state}")
    bundle_dir, manifest_file = bundles[f"v{dict_version}"]
    loaded = load_dictionary(
        bundle_dir, manifest_file, pointer=_pointer_for(bundle_dir, manifest_file)
    )
    pointer = store.epoch_pointer(dict_version, epoch)
    return load_weights(
        bundle_dir,
        f"weights/weights_v{dict_version}_e{epoch}.json",
        dictionary=loaded,
        epoch=pointer,
    )


def probe_scores(weights) -> dict[int, int]:
    user_w = weights.weights[101] + weights.weights[102]
    return {
        job: score(sum(weights.weights[s] for s in skills if s in (101, 102)), user_w, len(skills))
        for job, skills in PROBE_JOBS.items()
    }


def resolve_suspects(store, bundles, dict_version: int) -> None:
    """M22 §4.2 clearing of pre-existing suspects (test-state hygiene).

    Since 0035, revocations in the proof tests (skill retirement in
    ``ensure_version(12)``, M23 basis withdrawal) atomically mark
    epochs suspect; retention/stop tests assert publish behaviour
    from a suspect-free baseline, so resolve leftovers first. The
    clearing mirrors stop2's: suspect -> superseded (retention drops
    it on the next publish). A was-current suspect is never restored
    to serving; if no current epoch remains, a fresh epoch is
    published (the production resolution path: recompute, not
    un-marking).
    """
    store.execute(
        "UPDATE skill_weights_epoch SET status='superseded',"
        " superseded_at=COALESCE(superseded_at, now()),"
        " pre_suspect_status=NULL, suspect_at=NULL"
        " WHERE dict_version=$1 AND status='suspect'",
        dict_version,
    )
    if store.current_epoch(dict_version) is None:
        publish_epoch(store, bundles, dict_version, df_seed=999)


@pytest.fixture(scope="session")
def s11_ready(store, bundles):
    ensure_version(store, bundles, 11)
    if store.current_epoch(11) is None:
        publish_epoch(store, bundles, 11, df_seed=0)
    return True


def test_proof1_version_skew(store, bundles, s11_ready):
    ensure_version(store, bundles, 11)
    pointer11 = store.current_version()
    gate_b = ArtifactGate(*bundles["v12"])
    with pytest.raises(SkillFeaturesUnavailable):
        gate_b.ensure_current(pointer11)  # B staged v12, pointer v11: refuses
    gate_a = ArtifactGate(*bundles["v11"])
    snapshot_a = gate_a.ensure_current(pointer11)
    epoch_pin = store.current_epoch(11)
    pinned_weights = serve_epoch(store, bundles, 11, epoch_pin.weights_epoch)

    ensure_version(store, bundles, 12)
    publish_epoch(store, bundles, 12, df_seed=1)
    assert gate_b.ensure_current(store.current_version()).manifest.dict_version == 12
    with pytest.raises(SkillFeaturesUnavailable):
        gate_a.ensure_current(store.current_version())  # A stale after flip

    # No mixed-version serving: the pinned v11 operation completes on
    # its pinned snapshot/epoch (A §4.3), stamped v11; new ops use v12.
    assert snapshot_a.manifest.dict_version == 11
    assert probe_scores(pinned_weights) == probe_scores(
        serve_epoch(store, bundles, 11, epoch_pin.weights_epoch)
    )

    # Real v2 candidate: honest staging is guard-blocked (DO NOT ACTIVATE).
    ensure_version(store, bundles, 11)
    v2_dir, v2_manifest = bundles["v2"]
    manifest2 = load_manifest_file(v2_dir, v2_manifest)
    assert manifest2.counts.pending_aliases > 0
    with pytest.raises(TransitionError):
        stage_and_activate(
            store,
            StagedVersion(
                manifest=manifest2, build_manifest_sha256=BUILD_MANIFEST_SHA, new_skill_ids=()
            ),
        )
    assert store.version_status(2) is None  # gates checked before staging write


def test_proof1b_dishonest_counts_refused(store, bundles, s11_ready, tmp_path):
    """F-S11-2 CLOSED (A4): pointer reads carry PG-pinned counts/gates;
    a forced-zero staging is refused at flip verification and, even
    after a raw flip the PG guard cannot see through, no honest
    instance loads or serves it (design §8.1(a) enforced)."""
    ensure_version(store, bundles, 11)
    v2_dir, v2_manifest = bundles["v2"]
    manifest2 = load_manifest_file(v2_dir, v2_manifest)
    assert manifest2.counts.pending_aliases > 0
    store.stage_version(
        StagedVersion(
            manifest=manifest2, build_manifest_sha256=BUILD_MANIFEST_SHA, new_skill_ids=()
        )
    )
    with pytest.raises(TransitionError):
        store.flip_version(2)  # honest counts: PG guard blocks
    store.execute(
        "UPDATE skill_dictionary_version SET pending_alias_count=0 WHERE dict_version=2"
    )  # dishonest staging simulation
    # Pin cross-check names the forced-zero pin against recomputation.
    staged_pointer = store.version_pointer(2)
    assert staged_pointer is not None and staged_pointer.pending_alias_count == 0
    assert any("pending_alias_count" in m for m in staged_pointer.pin_mismatches(manifest2))
    # Flip refused through the transition layer; pointer untouched.
    with pytest.raises(TransitionError):
        stage_and_activate(
            store,
            StagedVersion(
                manifest=manifest2, build_manifest_sha256=BUILD_MANIFEST_SHA, new_skill_ids=()
            ),
        )
    assert store.current_version().dict_version == 11
    assert store.version_status(2) == "building"
    # Defence in depth: a raw flip (PG guard trusts pins) still cannot
    # be served — load and gate refuse on the pin mismatch.
    store.flip_version(2)
    pointer = store.current_version()
    assert pointer.dict_version == 2 and pointer.pending_alias_count == 0
    with pytest.raises(SkillFeaturesUnavailable, match="pending_alias_count"):
        load_dictionary(v2_dir, v2_manifest, pointer=pointer)
    with pytest.raises(SkillFeaturesUnavailable, match="pending_alias_count"):
        ArtifactGate(v2_dir, v2_manifest).ensure_current(pointer)
    rollback_version(store, 11)
    store.execute(
        "UPDATE skill_dictionary_version SET status='retired', retired_at=now()"
        " WHERE dict_version=2"
    )

    # Count drift (+-1) on a zero-gate staging is refused pre-flip by
    # flip verification (pin layer isolated from the gate layer).
    payload13 = synthetic_payload(13)
    bundle13 = tmp_path / "synth13"
    manifest13_file = write_bundle(
        bundle13, canonical_json_bytes(payload13), canonical_json_bytes(synthetic_registry()), 13
    )
    staged13 = staged_version(bundle13, manifest13_file, payload13, new_rows=())
    store.stage_version(staged13)
    honest_skills = store.version_pointer(13).skill_count
    store.execute(
        "UPDATE skill_dictionary_version SET skill_count=skill_count+1 WHERE dict_version=13"
    )
    with pytest.raises(TransitionError, match="skill_count"):
        stage_and_activate(store, staged13)  # flip refused pre-flip
    assert store.current_version().dict_version == 11
    assert store.version_status(13) == "building"
    store.execute(
        "UPDATE skill_dictionary_version SET skill_count=$1 WHERE dict_version=13", honest_skills
    )
    pointer13 = stage_and_activate(store, staged13)  # honest pins flip + serve
    assert pointer13.dict_version == 13
    assert load_dictionary(bundle13, manifest13_file, pointer=pointer13).manifest.dict_version == 13
    rollback_version(store, 11)
    store.execute(
        "UPDATE skill_dictionary_version SET status='retired', retired_at=now()"
        " WHERE dict_version=13"
    )


def test_proof2_rollback_mid_flight(store, bundles, s11_ready):
    ensure_version(store, bundles, 12)
    epoch = store.current_epoch(12) or None
    if epoch is None:
        publish_epoch(store, bundles, 12, df_seed=2)
        epoch = store.current_epoch(12)
    pinned = serve_epoch(store, bundles, 12, epoch.weights_epoch)
    pinned_scores = probe_scores(pinned)

    rollback_version(store, 11)  # rollback mid-flight
    # Pinned op completes on its snapshot while the epoch stays servable.
    assert probe_scores(serve_epoch(store, bundles, 12, epoch.weights_epoch)) == pinned_scores
    # New ops serve v11.
    gate = ArtifactGate(*bundles["v11"])
    assert gate.ensure_current(store.current_version()).manifest.dict_version == 11
    # Historical epoch servability preserved across rollback.
    assert serve_epoch(store, bundles, 12, epoch.weights_epoch).weights == pinned.weights

    # Once the pinned epoch leaves the retention window and is
    # dropped, completion fails closed. (A current epoch cannot be
    # dropped: publish a successor first, then drop the predecessor.)
    publish_epoch(store, bundles, 12, df_seed=9)
    store.drop_epoch(12, epoch.weights_epoch, bundles["v12"][0])
    with pytest.raises(SkillFeaturesUnavailable):
        serve_epoch(store, bundles, 12, epoch.weights_epoch)


def test_proof3_corrupt_artifact_pg_untouched(store, bundles, bundle_copy, s11_ready):
    ensure_version(store, bundles, 11)
    # Migrated schema: platform class/wave are NOT NULL and the
    # outstanding coverage state requires a reason (0001 checks).
    store.execute(
        "INSERT INTO platform (key, display_name, family, class, wave,"
        " coverage_reason)"
        " VALUES ('s11plat','S11','ats','C1','S3','s11 test')"
        " ON CONFLICT DO NOTHING"
    )
    # Distinct tenant t3: this fixture grants extraction permission,
    # which proof5's t1 flow must not inherit in full-suite order.
    src = uuid.UUID("00000000-0000-0000-0000-0000000000c4")
    # Migrated schema: source entry_url/transport_class/connector NOT NULL.
    store.execute(
        "INSERT INTO source (id, platform_key, tenant_key, entry_url,"
        " transport_class, connector)"
        " VALUES ($1,'s11plat','t3','https://example.invalid/s11',"
        "'api_json','s11plat') ON CONFLICT DO NOTHING",
        src,
    )
    # Migrated serving state is built the production way (Gate 3b
    # re-proof pattern): permitted basis + both approval keys, job and
    # live occurrence in ONE statement (deferred liveness guard: an
    # open job needs a live occurrence at commit), then the definer
    # recompute write materializes current+eligible. Directly
    # inserting a 'current' job is refused by the migrated guards
    # (occurrence insert stale-marks; epoch CAS on write-back).
    ts = datetime(2026, 12, 9, tzinfo=UTC)
    store.execute(
        "UPDATE source SET skill_permission_basis='permitted',"
        " skill_permission_evidence_ref='ev-proof3' WHERE id=$1",
        src,
    )
    store.execute(
        "INSERT INTO publication_approval_record (platform_key, tenant_key, source_key,"
        " decision, decided_by, evidence_ref, rationale, decided_at, recorded_at)"
        " VALUES ('s11plat','t3','s11plat-t3','approve','s11','ev','r',$1,$1)",
        ts,
    )
    store.execute(
        "INSERT INTO skill_approval_record (platform_key, tenant_key, source_key,"
        " decision, decided_by, evidence_ref, rationale, decided_at, recorded_at)"
        " VALUES ('s11plat','t3','s11plat-t3','approve','s11','ev','r',$1,$1)",
        ts,
    )
    job = uuid.UUID("00000000-0000-0000-0000-0000000000c2")
    occ = uuid.UUID("00000000-0000-0000-0000-0000000000c3")
    store.execute(
        "WITH j AS (INSERT INTO job (id, origin_source_id, origin_external_id,"
        " title, company, company_normalized, content_hash, description_hash, status)"
        " VALUES ($1,$2,'s11-1','Python Dev','C','c','\\x00',"
        " decode(repeat('ab',16),'hex'),'open') RETURNING id)"
        " INSERT INTO job_occurrence (id, job_id, source_id, external_id, source_url,"
        " apply_urls, title_as_posted, last_seen_at, is_live, skill_ids_enc,"
        " skill_dict_version, skill_extraction_state, skill_description_hash)"
        " SELECT $3, id, $2, 's11-occ-1', 'https://example.invalid/s11/1',"
        " ARRAY['https://example.invalid/s11/1/apply'], 'Python Dev', now(), true,"
        " skill_ids_enc_encode(ARRAY[101]), 11, 'success',"
        " decode(repeat('ab',16),'hex') FROM j",
        job,
        src,
        occ,
    )
    enc = store.raw("SELECT skill_ids_enc FROM job_occurrence WHERE id=$1", occ)
    fp = hashlib.sha256(b"11" + occ.bytes + bytes(enc) + b"s11plat-t3=(True, True)").digest()[:16]
    epoch = store.raw("SELECT skill_provenance_epoch FROM job WHERE id=$1", job)
    written = store.raw("SELECT skill_recompute_write($1,$2,ARRAY[101],11,$3,true)", job, epoch, fp)
    assert written == 1  # fixture materialized under the migrated guards

    def snapshot():
        return {
            "pointer": store.current_version().dict_version,
            "versions": store.raw("SELECT count(*) FROM skill_dictionary_version"),
            "epochs": store.raw("SELECT count(*) FROM skill_weights_epoch"),
            "search_probe": store.raw(
                "SELECT count(*) FROM match_eligible_job WHERE skill_ids && ARRAY[101]"
            ),
            "fts_probe": store.raw(
                "SELECT count(*) FROM job WHERE search_tsv_approved"
                " @@ to_tsquery('english','python')"
            ),
        }

    before = snapshot()
    assert before["search_probe"] >= 1 and before["fts_probe"] >= 1
    broken_dir, broken_manifest = bundle_copy("v12")
    artifact = broken_dir / "dictionary_v12.json"
    artifact.write_bytes(artifact.read_bytes()[:300])  # truncated
    with pytest.raises(CorruptArtifactError):
        load_dictionary(
            broken_dir, broken_manifest, pointer=_pointer_for(broken_dir, broken_manifest)
        )  # verify step fails; flip never runs
    assert snapshot() == before  # PG state + search path untouched
    assert serve_epoch(store, bundles, 11, store.current_epoch(11).weights_epoch)


def test_proof4_epoch_servability_weights_artifact(store, bundles, s11_ready):
    ensure_version(store, bundles, 11)
    epoch = publish_epoch(store, bundles, 11, df_seed=3)
    older = epoch - 1
    weights = serve_epoch(store, bundles, 11, older)  # historical, in window
    path = bundles["v11"][0] / "weights" / f"weights_v11_e{older}.json"
    saved = path.read_bytes()
    epochs_before = store.raw("SELECT count(*) FROM skill_weights_epoch")
    try:
        path.unlink()
        with pytest.raises(MissingArtifactError):
            serve_epoch(store, bundles, 11, older)  # fail closed (503 semantics)
        assert store.raw("SELECT count(*) FROM skill_weights_epoch") == epochs_before
        path.write_bytes(b"corrupt")
        with pytest.raises(CorruptArtifactError):
            serve_epoch(store, bundles, 11, older)
    finally:
        path.write_bytes(saved)
    assert serve_epoch(store, bundles, 11, older).weights == weights.weights


def extraction_permitted(store, source_key: str) -> bool:
    meta = store.raw(
        "SELECT decision FROM publication_approval_record WHERE source_key=$1"
        # Migrated 0033 fold: (decided_at, recorded_at, record_seq).
        " ORDER BY decided_at DESC, recorded_at DESC, record_seq DESC LIMIT 1",
        source_key,
    )  # F-S11-3 fold
    skill = store.raw(
        "SELECT decision FROM skill_approval_record WHERE source_key=$1"
        " ORDER BY recorded_seq DESC LIMIT 1",
        source_key,
    )
    basis = store.raw(
        "SELECT skill_permission_basis FROM source WHERE platform_key || '-' || tenant_key = $1",
        source_key,
    )
    return meta == "approve" and skill == "approve" and basis == "permitted"


def test_proof5_provenance_and_m23(store, bundles, s11_ready):
    # Migrated schema: platform class/wave are NOT NULL and the
    # outstanding coverage state requires a reason (0001 checks).
    store.execute(
        "INSERT INTO platform (key, display_name, family, class, wave,"
        " coverage_reason)"
        " VALUES ('s11plat','S11','ats','C1','S3','s11 test')"
        " ON CONFLICT DO NOTHING"
    )
    src = uuid.UUID("00000000-0000-0000-0000-0000000000c1")
    # Migrated schema: source entry_url/transport_class/connector NOT NULL.
    store.execute(
        "INSERT INTO source (id, platform_key, tenant_key, entry_url,"
        " transport_class, connector)"
        " VALUES ($1,'s11plat','t1','https://example.invalid/s11',"
        "'api_json','s11plat') ON CONFLICT DO NOTHING",
        src,
    )
    key, ts = "s11plat-t1", datetime(2026, 12, 9, tzinfo=UTC)
    assert not extraction_permitted(store, key)  # no permission rows: denied
    store.execute(
        "INSERT INTO publication_approval_record (platform_key, tenant_key, source_key,"
        " decision, decided_by, evidence_ref, rationale, decided_at, recorded_at)"
        " VALUES ('s11plat','t1',$1,'approve','s11','ev','r',$2,$2)",
        key,
        ts,
    )
    assert not extraction_permitted(store, key)  # metadata key only
    store.execute(
        "INSERT INTO skill_approval_record (platform_key, tenant_key, source_key,"
        " decision, decided_by, evidence_ref, rationale, decided_at, recorded_at)"
        " VALUES ('s11plat','t1',$1,'approve','s11','ev','r',$2,$2)",
        key,
        ts,
    )
    assert not extraction_permitted(store, key)  # basis still restricted
    store.execute(
        "UPDATE source SET skill_permission_basis='permitted',"
        " skill_permission_evidence_ref='ev-m23' WHERE id=$1",
        src,
    )
    assert extraction_permitted(store, key)
    store.execute(
        "INSERT INTO skill_approval_record (platform_key, tenant_key, source_key,"
        " decision, decided_by, evidence_ref, rationale, decided_at, recorded_at)"
        " VALUES ('s11plat','t1',$1,'revoke','s11','ev','r',$2,$2)",
        key,
        ts,
    )
    assert not extraction_permitted(store, key)  # tied stamps: seq fold sees revoke

    from jobindex.skills.extraction.state import Event, ExtractionRecord, State, apply

    record = apply(
        ExtractionRecord(state=State.SUCCESS, content_hash="h", dict_version=11),
        Event.PERMISSION_WITHDRAWN,
    )
    assert record.state is State.PERMISSION_BLOCKED and record.purge_required

    # Restricted-source evidence in PG never enters artefacts.
    before = hashlib.sha256((bundles["v1"][0] / "dictionary_v1.json").read_bytes()).hexdigest()
    job = uuid.UUID("00000000-0000-0000-0000-0000000000c2")
    # Migrated schema: the occurrence FK needs its job row (proof3's
    # committed row in full order; insert it here so this fixture
    # builds valid state on its own), and occurrence
    # source_url/title_as_posted/last_seen_at are NOT NULL.
    # Default 'unverified' status: an open job without a live
    # occurrence in the same transaction trips the deferred
    # liveness guard; proof3's committed open row wins in full order.
    store.execute(
        "INSERT INTO job (id, origin_source_id, origin_external_id, title, company,"
        " company_normalized, content_hash)"
        " VALUES ($1,$2,'s11-1','Python Dev','C','c','\\x00')"
        " ON CONFLICT DO NOTHING",
        job,
        src,
    )
    store.execute(
        "INSERT INTO job_occurrence (job_id, source_id, external_id, source_url,"
        " title_as_posted, last_seen_at, skill_extraction_state, skill_purge_required)"
        " VALUES ($1,$2,'s11-occ','https://example.invalid/s11/1','Python Dev',"
        " now(),'permission_blocked',true) ON CONFLICT DO NOTHING",
        job,
        src,
    )
    after = hashlib.sha256((bundles["v1"][0] / "dictionary_v1.json").read_bytes()).hexdigest()
    assert before == after


def _hi(trial: int) -> uuid.UUID:
    return uuid.UUID(f"ffffffff-ffff-ffff-ffff-ffffffffff{trial:02d}")


def _lo(trial: int) -> uuid.UUID:
    return uuid.UUID(f"00000000-0000-0000-0000-0000000000{trial:02d}")


def test_proof6_fc71_recorded_seq_fold(store, s11_ready):
    # Migrated schema: platform class/wave are NOT NULL and the
    # outstanding coverage state requires a reason (0001 checks).
    store.execute(
        "INSERT INTO platform (key, display_name, family, class, wave,"
        " coverage_reason)"
        " VALUES ('s11plat','S11','ats','C1','S3','s11 test')"
        " ON CONFLICT DO NOTHING"
    )
    ts = datetime(2026, 12, 9, tzinfo=UTC)
    insert = (
        "INSERT INTO {table} (id, platform_key, tenant_key, source_key, decision,"
        " decided_by, evidence_ref, rationale, decided_at, recorded_at)"
        " VALUES ($1,'s11plat','t1',$2,$3,'s11','ev','r',$4,$4)"
    )
    old_fold = (
        "SELECT decision FROM {table} WHERE source_key=$1"
        " ORDER BY decided_at DESC, recorded_at DESC, id DESC LIMIT 1"
    )
    for trial in range(3):
        key = f"s11fc71-skill-{trial}"
        store.execute(insert.format(table="skill_approval_record"), _hi(trial), key, "approve", ts)
        store.execute(insert.format(table="skill_approval_record"), _lo(trial), key, "revoke", ts)
        # Old fold is insertion-order-blind (UUID tiebreak -> approve).
        assert store.raw(old_fold.format(table="skill_approval_record"), key) == "approve"
        # recorded_seq fold (A schema) is deterministic: latest insert wins.
        assert (
            store.raw(
                "SELECT decision FROM skill_approval_record WHERE source_key=$1"
                " ORDER BY recorded_seq DESC LIMIT 1",
                key,
            )
            == "revoke"
        )
    # F-S11-3 CLOSED (A4 spec fix): publication_approval_record now
    # carries a record_seq identity + fold index + append-only guard,
    # so the metadata-key fold is deterministic like the skill fold.
    # Migrated 0033 naming: the publication column is record_seq (the
    # skill table's is recorded_seq); its fold ordering is
    # (decided_at, recorded_at, record_seq).
    has_seq = store.raw(
        "SELECT count(*) FROM information_schema.columns"
        " WHERE table_name='publication_approval_record' AND column_name='record_seq'"
    )
    assert has_seq == 1
    assert (
        store.raw(
            "SELECT count(*) FROM pg_indexes"
            " WHERE indexname='publication_approval_record_source_latest'"
        )
        == 1
    )
    for trial in range(3):
        key = f"s11fc71-pub-{trial}"
        store.execute(
            insert.format(table="publication_approval_record"), _hi(9 + trial), key, "approve", ts
        )
        store.execute(
            insert.format(table="publication_approval_record"), _lo(9 + trial), key, "revoke", ts
        )
        # Retired (decided_at, recorded_at, id) ordering still folds
        # to approve — the F-C7-1 defect it carried.
        assert store.raw(old_fold.format(table="publication_approval_record"), key) == "approve"
        # Migrated fold (decided_at, recorded_at, record_seq): stamps
        # tie, so record_seq decides — latest insert wins.
        assert (
            store.raw(
                "SELECT decision FROM publication_approval_record"
                " WHERE source_key=$1 ORDER BY decided_at DESC,"
                " recorded_at DESC, record_seq DESC LIMIT 1",
                key,
            )
            == "revoke"
        )
    # Append-only: history rows cannot be rewritten or deleted.
    import asyncpg

    with pytest.raises(asyncpg.PostgresError):
        store.execute(
            "UPDATE publication_approval_record SET decision='approve'"
            " WHERE source_key='s11fc71-pub-0'"
        )
    with pytest.raises(asyncpg.PostgresError):
        store.execute("DELETE FROM publication_approval_record WHERE source_key='s11fc71-pub-0'")


def _cursor_for(epoch: int) -> str:
    query = mc.MatchQuery(
        skill_ids=(101, 102),
        dict_version=12,
        weight_epoch=epoch,
        formula_version=FORMULA_VERSION,
        filters={},
    )
    return mc.mint_cursor(
        keyring=KEYRING,
        session_salt=SALT,
        query=query,
        position=mc.CursorPosition(score=5000, sort_at=None, job_id=9001),
    )


def _validate(store, cursor: str, epoch: int):
    query = mc.MatchQuery(
        skill_ids=(101, 102),
        dict_version=12,
        weight_epoch=epoch,
        formula_version=FORMULA_VERSION,
        filters={},
    )
    return mc.validate_cursor(
        keyring=KEYRING,
        session_salt=SALT,
        query=query,
        cursor=cursor,
        retained_dict_versions=frozenset({11, 12}),
        epoch_state=store.epoch_state,
    )


def test_retention_a_cursor_window(store, bundles, s11_ready):
    ensure_version(store, bundles, 12)
    resolve_suspects(store, bundles, 12)
    e1 = publish_epoch(store, bundles, 12, df_seed=10)
    cursor = _cursor_for(e1)
    scores_e1 = probe_scores(serve_epoch(store, bundles, 12, e1))
    e2 = publish_epoch(store, bundles, 12, df_seed=40)
    assert store.retained_epochs(12) == (e1, e2)  # exactly-2 window
    payload = _validate(store, cursor, e1)  # cursor valid inside window
    assert payload.weight_epoch == e1
    assert probe_scores(serve_epoch(store, bundles, 12, e1)) == scores_e1

    e3 = publish_epoch(store, bundles, 12, df_seed=70)
    # A2 retention trigger dropped e1 in the publish transaction.
    assert store.epoch_dropped(12, e1)
    assert e1 in store.sync_bundle_drops(12, bundles["v12"][0])
    assert store.retained_epochs(12) == (e2, e3)
    # 24h superseded_safe expiry (M22 freeze): time-travel probe.
    superseded_at = store.raw(
        "SELECT superseded_at FROM skill_weights_epoch WHERE dict_version=12 AND weights_epoch=$1",
        e2,
    )
    from datetime import timedelta

    assert store.epoch_state_at(12, e2, superseded_at + timedelta(hours=25)) == "retired"
    assert store.epoch_state(12, e2) == "superseded_safe"
    scores_e3 = probe_scores(serve_epoch(store, bundles, 12, e3))
    assert scores_e3 != scores_e1  # re-scoring under e3 would change results
    with pytest.raises(mc.MatchCursorError) as excinfo:
        _validate(store, cursor, e1)  # fails closed: pagination restart (M22)
    assert excinfo.value.code == mc.CODE_EPOCH_RETIRED


def test_retention_b_rollback_window(store, bundles, s11_ready):
    ensure_version(store, bundles, 12)
    resolve_suspects(store, bundles, 12)
    window = store.retained_epochs(12)
    current = store.current_epoch(12).weights_epoch
    previous = next(e for e in window if e != current)
    assert len(window) == 2
    rollback_epoch(store, 12, previous)  # rollback within window works
    assert store.current_epoch(12).weights_epoch == previous
    assert serve_epoch(store, bundles, 12, previous)
    rollback_epoch(store, 12, current)

    publish_epoch(store, bundles, 12, df_seed=55)  # trigger drops the oldest
    dropped = store.sync_bundle_drops(12, bundles["v12"][0])
    assert dropped
    gone = dropped[0]
    current_before = store.current_epoch(12).weights_epoch
    # A2: rollback beyond the window fails closed; pointer unchanged.
    with pytest.raises(TransitionError):
        rollback_epoch(store, 12, gone)
    assert store.current_epoch(12).weights_epoch == current_before
    # Defense in depth: even a raw flip is rejected by the PG guard.
    with pytest.raises(TransitionError):
        store.flip_epoch(12, gone)
    assert store.current_epoch(12).weights_epoch == current_before
    with pytest.raises(SkillFeaturesUnavailable):
        serve_epoch(store, bundles, 12, gone)


def test_retention_c_reproducibility(store, bundles, s11_ready):
    ensure_version(store, bundles, 12)
    resolve_suspects(store, bundles, 12)
    loaded = load_dictionary(*bundles["v12"], pointer=_pointer_for(*bundles["v12"]))
    for epoch in store.retained_epochs(12):
        pointer = store.epoch_pointer(12, epoch)
        artifact = serve_epoch(store, bundles, 12, epoch)
        assert df_vector_hash(artifact.df_counts) == pointer.df_vector_hash
        rebuilt = derive_weights_artifact(
            artifact.df_counts,
            loaded.skill_ids,
            dict_version=12,
            weights_epoch=epoch,
            eligible_job_count=artifact.eligible_job_count,
        )
        assert rebuilt.canonical_bytes() == artifact.canonical_bytes()
        assert rebuilt.sha256() == pointer.weights_artifact_sha256


def test_retention_d_stale_cache_currency(store, bundles, s11_ready):
    ensure_version(store, bundles, 12)
    resolve_suspects(store, bundles, 12)
    e_old = publish_epoch(store, bundles, 12, df_seed=21)
    cached = serve_epoch(store, bundles, 12, e_old)  # instance caches artefact
    publish_epoch(store, bundles, 12, df_seed=22)
    publish_epoch(store, bundles, 12, df_seed=23)
    store.sync_bundle_drops(12, bundles["v12"][0])
    assert store.epoch_dropped(12, e_old)
    assert store.epoch_state(12, e_old) == "retired"
    # Holding the dropped artefact bytes is not enough: the currency
    # check against the PG epoch registry refuses resurrection.
    with pytest.raises(SkillFeaturesUnavailable):
        serve_epoch(store, bundles, 12, e_old)
    assert cached.weights_epoch == e_old  # cache object exists but must not serve
    pointer = store.epoch_pointer(12, e_old)
    assert pointer.dropped
    with pytest.raises(SkillFeaturesUnavailable):
        load_weights(
            bundles["v12"][0],
            f"weights/weights_v12_e{e_old}.json",
            dictionary=load_dictionary(*bundles["v12"], pointer=_pointer_for(*bundles["v12"])),
            epoch=pointer,
        )
    # Even with the artefact bytes restored (stale bundle), the A2
    # loader refuses a dropped epoch: no resurrection via cache/bundle.
    path = bundles["v12"][0] / "weights" / f"weights_v12_e{e_old}.json"
    path.write_bytes(cached.canonical_bytes())
    with pytest.raises(SkillFeaturesUnavailable):
        load_weights(
            bundles["v12"][0],
            f"weights/weights_v12_e{e_old}.json",
            dictionary=load_dictionary(*bundles["v12"], pointer=_pointer_for(*bundles["v12"])),
            epoch=pointer,
        )


def test_retention_e_five_epoch_classification(store, bundles, s11_ready):
    """A2: staging 5 epochs classifies epochs 1-3 as dropped state."""
    import asyncpg

    from jobindex.skills.artifacts.loader import classify_epoch_state

    ensure_version(store, bundles, 11)
    resolve_suspects(store, bundles, 11)
    epochs = [publish_epoch(store, bundles, 11, df_seed=100 + i) for i in range(5)]
    dropped, retained = epochs[:3], epochs[3:]
    assert store.retained_epochs(11) == tuple(retained)
    now = datetime.now(UTC)
    for epoch in dropped:
        assert store.epoch_dropped(11, epoch)
        assert store.epoch_state(11, epoch) == "retired"
        pointer = store.epoch_pointer(11, epoch)
        assert pointer.dropped
        # Python classifier and PG function agree (parity).
        assert classify_epoch_state(pointer, now=now) == "retired"
        # Bytes still in bundle (pre-redeploy): loader refuses anyway.
        assert (bundles["v11"][0] / "weights" / f"weights_v11_e{epoch}.json").exists()
        with pytest.raises(SkillFeaturesUnavailable):
            serve_epoch(store, bundles, 11, epoch)
        # dropped_at is set-once: clearing it is rejected (no resurrection).
        with pytest.raises(asyncpg.PostgresError):
            store.execute(
                "UPDATE skill_weights_epoch SET dropped_at=NULL"
                " WHERE dict_version=11 AND weights_epoch=$1",
                epoch,
            )
        # Audit evidence survives the drop.
        assert pointer.weights_artifact_sha256 and pointer.df_vector_hash
    for epoch in retained:
        assert not store.epoch_dropped(11, epoch)
        assert serve_epoch(store, bundles, 11, epoch)
    current_pointer = store.current_epoch(11)
    assert classify_epoch_state(current_pointer, now=now) == "current"
    assert store.epoch_state(11, retained[0]) == "superseded_safe"
    assert classify_epoch_state(store.epoch_pointer(11, retained[0]), now=now) == "superseded_safe"


def test_retention_f_suspect_holds_predecessor_slot(store, bundles, s11_ready):
    ensure_version(store, bundles, 12)
    resolve_suspects(store, bundles, 12)
    e_suspect = publish_epoch(store, bundles, 12, df_seed=31)
    store.execute(
        "UPDATE skill_weights_epoch SET status='suspect', pre_suspect_status='current',"
        " suspect_at=now() WHERE dict_version=12 AND weights_epoch=$1 AND status='current'",
        e_suspect,
    )
    e_new = publish_epoch(store, bundles, 12, df_seed=32)
    # Suspect epoch holds the predecessor slot: retained, not dropped.
    assert e_suspect in store.retained_epochs(12)
    assert not store.epoch_dropped(12, e_suspect)
    assert store.epoch_state(12, e_suspect) == "suspect"
    cursor = _cursor_for(e_suspect)
    with pytest.raises(mc.MatchCursorError) as excinfo:
        _validate(store, cursor, e_suspect)
    assert excinfo.value.code == mc.CODE_EPOCH_UNSAFE
    with pytest.raises(SkillFeaturesUnavailable):
        serve_epoch(store, bundles, 12, e_suspect)  # zero servability while suspect
    # Resolution to unsafe drops the artefact immediately (A2).
    store.execute(
        "UPDATE skill_weights_epoch SET status='unsafe', unsafe_at=now(),"
        " unsafe_reason='s11-m24 probe' WHERE dict_version=12 AND weights_epoch=$1",
        e_suspect,
    )
    assert store.epoch_dropped(12, e_suspect)
    assert store.epoch_state(12, e_suspect) == "unsafe"
    assert serve_epoch(store, bundles, 12, e_new)


def _stage_epoch(store, bundles, dict_version: int, df_seed: int) -> StagedEpoch:
    bundle_dir, manifest_file = bundles[f"v{dict_version}"]
    loaded = load_dictionary(
        bundle_dir, manifest_file, pointer=_pointer_for(bundle_dir, manifest_file)
    )
    epoch = next_epoch(store, dict_version)
    artifact = write_weights(
        bundle_dir, loaded.skill_ids, dict_version=dict_version, epoch=epoch, df_seed=df_seed
    )
    return StagedEpoch(
        artifact=artifact,
        input_fingerprint_hex=fingerprint(f"in-{dict_version}-{epoch}"),
        permission_fingerprint_hex=fingerprint(f"perm-{dict_version}-{epoch}"),
        trigger_kind="freshness_refresh",
        trigger_ref="s11-m24-stop2",
    )


def test_stop2_publish_blocked_two_suspects(store, bundles, s11_ready):
    """STOP-2 (A4): publish is blocked pre-flip while two unresolved
    suspects would leave >2 retained artefacts — at the Python guard
    (PublishBlocked) and at the PG publish-guard trigger (raw flip).
    Resolving one suspect unblocks; the staged building epoch then
    publishes and the cleared predecessor drops."""
    ensure_version(store, bundles, 12)
    resolve_suspects(store, bundles, 12)
    e_prev = publish_epoch(store, bundles, 12, df_seed=41)
    e_cur = publish_epoch(store, bundles, 12, df_seed=42)
    assert store.retained_epochs(12) == (e_prev, e_cur)
    # M22 §4.2 revocation: current + servable predecessor both suspect.
    store.execute(
        "UPDATE skill_weights_epoch SET status='suspect', pre_suspect_status='current',"
        " suspect_at=now() WHERE dict_version=12 AND weights_epoch=$1 AND status='current'",
        e_cur,
    )
    store.execute(
        "UPDATE skill_weights_epoch SET status='suspect', pre_suspect_status='superseded',"
        " suspect_at=now() WHERE dict_version=12 AND weights_epoch=$1 AND status='superseded'",
        e_prev,
    )

    staged = _stage_epoch(store, bundles, 12, df_seed=43)
    e_new = staged.artifact.weights_epoch
    with pytest.raises(PublishBlocked) as excinfo:
        stage_and_publish_epoch(store, staged)
    assert excinfo.value.suspects == (e_prev, e_cur)
    # Nothing flipped: staged row stays building, suspects untouched.
    assert store.epoch_status(12, e_new) == "building"
    assert store.current_epoch(12) is None
    assert store.retained_epochs(12) == (e_prev, e_cur)
    assert store.epoch_status(12, e_cur) == "suspect"
    # PG publish-guard trigger is the authority: a raw flip is refused.
    with pytest.raises(TransitionError):
        store.flip_epoch(12, e_new)
    assert store.epoch_status(12, e_new) == "building"

    # Resolve one suspect (M22 §4.2 clearing restores superseded):
    # publish proceeds on the same staged epoch.
    store.execute(
        "UPDATE skill_weights_epoch SET status='superseded', superseded_at=now(),"
        " pre_suspect_status=NULL WHERE dict_version=12 AND weights_epoch=$1"
        " AND status='suspect'",
        e_prev,
    )
    pointer = stage_and_publish_epoch(store, staged)
    assert pointer.weights_epoch == e_new
    # Was-current suspect holds the predecessor slot; cleared epoch drops.
    assert store.retained_epochs(12) == (e_cur, e_new)
    assert store.epoch_status(12, e_cur) == "suspect"
    assert not store.epoch_dropped(12, e_cur)
    assert store.epoch_dropped(12, e_prev)
    assert serve_epoch(store, bundles, 12, e_new)
    cursor = _cursor_for(e_cur)
    with pytest.raises(mc.MatchCursorError) as excinfo:
        _validate(store, cursor, e_cur)
    assert excinfo.value.code == mc.CODE_EPOCH_UNSAFE


def test_stop1_stop3_fresh_servability_and_dict_retention(store, bundles, s11_ready, tmp_path):
    """STOP-1: servability is read fresh from PG at validation time —
    a suspect/unsafe marking stops serving from its commit, with no
    pointer-TTL window. STOP-3: a retired dictionary retires its
    epochs in ``skill_epoch_cursor_state``, with Python
    ``classify_epoch_state`` parity incl. check order (suspect
    outranks dict-retired)."""
    payload14 = synthetic_payload(14)
    bundle14 = tmp_path / "synth14"
    manifest14_file = write_bundle(
        bundle14, canonical_json_bytes(payload14), canonical_json_bytes(synthetic_registry()), 14
    )
    bundles14 = {**bundles, "v14": (bundle14, manifest14_file)}
    stage_and_activate(store, staged_version(bundle14, manifest14_file, payload14, new_rows=()))
    e1 = publish_epoch(store, bundles14, 14, df_seed=51)
    e2 = publish_epoch(store, bundles14, 14, df_seed=52)
    assert serve_epoch(store, bundles14, 14, e2)
    now = datetime.now(UTC)
    assert classify_epoch_state(store.epoch_pointer(14, e2), now=now) == "current"
    assert store.epoch_state(14, e1) == "superseded_safe"

    # STOP-1: revocation commit takes effect on the very next read.
    store.execute(
        "UPDATE skill_weights_epoch SET status='suspect', pre_suspect_status='current',"
        " suspect_at=now() WHERE dict_version=14 AND weights_epoch=$1 AND status='current'",
        e2,
    )
    assert store.epoch_state(14, e2) == "suspect"
    assert classify_epoch_state(store.epoch_pointer(14, e2), now=now) == "suspect"
    with pytest.raises(SkillFeaturesUnavailable):
        serve_epoch(store, bundles14, 14, e2)  # no TTL window serves it
    store.execute(
        "UPDATE skill_weights_epoch SET status='unsafe', unsafe_at=now(),"
        " unsafe_reason='s11-m24 stop1 probe' WHERE dict_version=14 AND weights_epoch=$1",
        e2,
    )
    assert store.epoch_state(14, e2) == "unsafe"
    assert classify_epoch_state(store.epoch_pointer(14, e2), now=now) == "unsafe"
    with pytest.raises(SkillFeaturesUnavailable):
        serve_epoch(store, bundles14, 14, e2)

    # STOP-3: retiring the dictionary retires its retained epoch.
    pointer_e1 = store.epoch_pointer(14, e1)
    assert classify_epoch_state(pointer_e1, now=now, dict_retained=True) == "superseded_safe"
    store.execute(
        "UPDATE skill_dictionary_version SET status='retired', retired_at=now()"
        " WHERE dict_version=14"
    )
    assert store.epoch_state(14, e1) == "retired"  # PG function, dict-retention check
    assert classify_epoch_state(pointer_e1, now=now, dict_retained=False) == "retired"
    with pytest.raises(SkillFeaturesUnavailable):
        serve_epoch(store, bundles14, 14, e1)
    query14 = mc.MatchQuery(
        skill_ids=(101, 102),
        dict_version=14,
        weight_epoch=e1,
        formula_version=FORMULA_VERSION,
        filters={},
    )
    cursor14 = mc.mint_cursor(
        keyring=KEYRING,
        session_salt=SALT,
        query=query14,
        position=mc.CursorPosition(score=5000, sort_at=None, job_id=9001),
    )
    with pytest.raises(mc.MatchCursorError) as excinfo:
        mc.validate_cursor(
            keyring=KEYRING,
            session_salt=SALT,
            query=query14,
            cursor=cursor14,
            retained_dict_versions=frozenset({14}),
            epoch_state=store.epoch_state,
        )
    assert excinfo.value.code == mc.CODE_EPOCH_RETIRED  # restart, never re-score

    # Check order: suspect outranks dict-retired in both classifiers.
    # Migrated 0033 guard: epochs are inserted as 'building'; reaching
    # suspect-from-superseded takes UPDATE flips (supersede, then mark).
    e3 = next_epoch(store, 14)
    store.execute(
        "INSERT INTO skill_weights_epoch (dict_version, weights_epoch, status,"
        " input_fingerprint, permission_fingerprint, df_vector_hash,"
        " eligible_job_count, weights_artifact_sha256, weights_format_version,"
        " trigger_kind)"
        " VALUES (14,$1,'building',decode(repeat('ab',32),'hex'),"
        " decode(repeat('cd',32),'hex'),decode(repeat('ef',32),'hex'),100,"
        " repeat('a',64),1,'freshness_refresh')",
        e3,
    )
    store.execute(
        "UPDATE skill_weights_epoch SET status='superseded', superseded_at=now()"
        " WHERE dict_version=14 AND weights_epoch=$1 AND status='building'",
        e3,
    )
    store.execute(
        "UPDATE skill_weights_epoch SET status='suspect',"
        " pre_suspect_status='superseded', suspect_at=now()"
        " WHERE dict_version=14 AND weights_epoch=$1 AND status='superseded'",
        e3,
    )
    assert store.epoch_state(14, e3) == "suspect"
    assert (
        classify_epoch_state(store.epoch_pointer(14, e3), now=now, dict_retained=False) == "suspect"
    )

    rollback_version(store, 12)  # restore an active pointer for later proofs
