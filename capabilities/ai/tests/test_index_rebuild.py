# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 DX-OS Open-Core Contributors

"""Migration 0013 and the development-only index rebuild.

The upgrade test runs against its own disposable database created from the Core
scripts, migrated to ``0012``, seeded with V1 data and then upgraded to head. The
reset tests run against the shared disposable test database and only touch the
sources they create.
"""

import os
from contextlib import contextmanager
from hashlib import sha256
from pathlib import Path
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine, make_url
from sqlalchemy.orm import Session
from test_embedding_readiness import bind_embedding
from test_embedding_resume import call, indexing, response  # noqa: F401 - fixture
from test_knowledge_access import seed_app
from test_retrieval import active_chunk

from dxos_ai.agent.memory import load_memory, pack_sources
from dxos_ai.database import postgres_url
from dxos_ai.knowledge import ingestion
from dxos_ai.knowledge.indexing import INDEX_PROFILE, normalize_lexical
from dxos_ai.knowledge.parser import Chunk
from dxos_ai.knowledge.rebuild import (
    ALLOW_DESTRUCTIVE_ENV,
    ResetRefused,
    reset_development_index,
)
from dxos_ai.models import gateway
from dxos_ai.security.processing import SourceRef

AI_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = AI_DIR.parents[1]
# Enough of the platform schema for the cap_ai migrations: identity, files, the app
# registry, the runtime roles and the migration ledger.
CORE_SCRIPTS = (
    "platform/postgres/init/01_core_schema.sql",
    "platform/postgres/init/02_capability_registry.sql",
    "platform/postgres/init/03_app_registry.sql",
    "platform/postgres/init/05_operator_deployments.sql",
    "platform/postgres/init/07_app_definitions.sql",
    "platform/postgres/init/06_runtime_roles.sql",
    "platform/postgres/migrations/ledger.sql",
)


@contextmanager
def admin_connection():
    dsn = os.environ.get("AI_MIGRATION_DATABASE_URL")
    if not dsn:
        pytest.skip("requires the disposable AI Compose deployment")
    url = postgres_url(dsn)
    engine = create_engine(url.set(database="postgres"), isolation_level="AUTOCOMMIT")
    try:
        yield engine
    finally:
        engine.dispose()


@contextmanager
def disposable_database(prefix: str, *, test_name: bool = True):
    """Create an empty database and drop it afterwards; skip when that is not possible."""
    with admin_connection() as admin:
        name = f"{prefix}_{uuid4().hex[:12]}" + ("_test" if test_name else "")
        try:
            with admin.connect() as db:
                db.execute(text(f'CREATE DATABASE "{name}"'))
        except Exception as error:  # noqa: BLE001 - any failure means "cannot provision here"
            pytest.skip(f"cannot create a disposable database: {error}")
        url = make_url(os.environ["AI_MIGRATION_DATABASE_URL"]).set(database=name)
        engine = create_engine(postgres_url(url.render_as_string(hide_password=False)))
        try:
            yield name, url, engine
        finally:
            engine.dispose()
            with admin.connect() as db:
                db.execute(text("""
                    SELECT pg_terminate_backend(pid) FROM pg_stat_activity
                    WHERE datname=:name AND pid<>pg_backend_pid()
                """), {"name": name})
                db.execute(text(f'DROP DATABASE IF EXISTS "{name}"'))


def provision_core(engine: Engine) -> None:
    """Apply the platform identity/registry scripts to an empty database."""
    with engine.connect() as db:
        for relative in CORE_SCRIPTS:
            # psycopg scans for placeholders even without parameters.
            db.exec_driver_sql(
                (REPO_ROOT / relative).read_text(encoding="utf-8").replace("%", "%%")
            )
        db.commit()


@contextmanager
def migration_database(url):
    key = "AI_MIGRATION_DATABASE_URL"
    previous = os.environ.get(key)
    os.environ[key] = url.render_as_string(hide_password=False)
    try:
        yield
    finally:
        if previous is None:
            os.environ.pop(key, None)
        else:
            os.environ[key] = previous


def migrate_to(revision: str) -> None:
    command.upgrade(Config(str(AI_DIR / "alembic.ini")), revision)


def seed_actors(engine: Engine, actors) -> None:
    with engine.begin() as db:
        for actor in actors.values():
            db.execute(text(
                "INSERT INTO core.users(id,email,display_name) VALUES (:id,:e,:e)"
            ), {"id": actor.user_id, "e": f"{actor.user_id}@test.invalid"})
            db.execute(text(
                "INSERT INTO core.user_roles(user_id,role_name) VALUES (:id,:r)"
            ), {"id": actor.user_id, "r": actor.role})


def seed_v1_index(engine: Engine, actors) -> dict:
    """Insert the state a V1 deployment has after a successful 0012 index."""
    owner, other = actors["user"], actors["other"]
    source = seed_app(engine, owner, other, mode="ROLE")
    publication = source.spec["_publication"]["sources"][0]
    document, version, job = uuid4(), uuid4(), uuid4()
    with engine.begin() as db:
        _, revision = bind_embedding(db)
        db.execute(text("""
            INSERT INTO cap_ai.documents(id,app_id,source_id,title,revision)
            VALUES (:doc,:app,'handbook','Legacy handbook',1)
        """), {"doc": document, "app": source.app})
        db.execute(text("""
            INSERT INTO cap_ai.document_versions(
                id,document_id,publication_generation,incarnation,authority_generation,
                declaration_hash,artifact_ref,sha256,size_bytes,media_type,status,
                chunk_count,indexed_embedding_revision
            ) VALUES (:ver,:doc,1,:incarnation,1,:declaration,:artifact,:sha256,:size,
                'text/markdown','READY',2,:rev)
        """), {
            "ver": version, "doc": document, "incarnation": publication["incarnation"],
            "declaration": publication["declaration_hash"],
            "artifact": publication["artifact_ref"], "sha256": publication["sha256"],
            "size": publication["size_bytes"], "rev": revision,
        })
        db.execute(text("""
            UPDATE cap_ai.documents SET active_version=:ver,desired_version=:ver WHERE id=:doc
        """), {"ver": version, "doc": document})
        db.execute(text("""
            INSERT INTO cap_ai.ingestion_jobs(id,version_id,state)
            VALUES (:job,:ver,'READY')
        """), {"job": job, "ver": version})
        db.execute(text(
            "INSERT INTO cap_ai.document_grants(document_id,user_id,incarnation,"
            "authority_generation,granted_by) VALUES (:doc,:actor,:incarnation,1,:actor)"
        ), {
            "doc": document, "actor": other.user_id,
            "incarnation": publication["incarnation"],
        })
        db.execute(text("""
            INSERT INTO cap_ai.model_operations(operation_key,revision,purpose,state)
            VALUES ('legacy-ledger-row',:rev,'EMBEDDING','UNCERTAIN')
        """), {"rev": revision})
        db.execute(text(
            "INSERT INTO cap_ai.conversations(owner_id,title) VALUES (:actor,'History')"
        ), {"actor": owner.user_id})
        db.execute(text("""
            INSERT INTO cap_ai.messages(conversation_id,seq,role,content,status,client_turn_id)
            VALUES ((SELECT id FROM cap_ai.conversations WHERE owner_id=:actor),1,'user',
                'private question','SUCCEEDED',gen_random_uuid())
        """), {"actor": owner.user_id})
        for ordinal in (0, 1):
            db.execute(text("""
                INSERT INTO cap_ai.document_chunks(
                    version_id,ordinal,body,provenance,embedding,dimension,model_revision
                ) VALUES (:ver,:ordinal,'legacy text','{}','[1,0]',2,:rev)
            """), {"ver": version, "ordinal": ordinal, "rev": revision})
    return {
        "document": document, "version": version, "job": job, "revision": revision,
        "app": source.app, "sha256": publication["sha256"],
        "artifact": publication["artifact_ref"],
    }


def test_upgrade_from_0012_hides_legacy_index_without_deleting_it(actors):
    with disposable_database("cap_ai_upgrade") as (_, url, engine):
        provision_core(engine)
        seed_actors(engine, actors)
        with migration_database(url):
            migrate_to("0012")
        planted = seed_v1_index(engine, actors)
        with engine.connect() as db:
            assert db.scalar(text("SELECT cap_ai.embedding_ready(:v)"),
                             {"v": planted["version"]})
        with migration_database(url):
            migrate_to("head")

        with engine.connect() as db:
            assert db.scalar(text("SELECT version_num FROM cap_ai.alembic_version")) == "0013"
            row = db.execute(text("""
                SELECT d.id,d.source_id,d.active_version,d.desired_version,v.status,
                    v.chunk_count,v.index_profile,cap_ai.embedding_ready(v.id) AS ready
                FROM cap_ai.documents d JOIN cap_ai.document_versions v ON v.document_id=d.id
            """)).one()
            # Legacy derived data is preserved but no longer searchable.
            assert row.id == planted["document"]
            assert (row.active_version, row.desired_version) == (planted["version"],) * 2
            assert (row.status, row.chunk_count) == ("READY", 2)
            assert row.index_profile is None and row.ready is False
            chunks = db.execute(text("""
                SELECT body,index_text,chunk_type,lexical_body,folded_body,
                    search_weighted IS NOT NULL,folded_search IS NOT NULL
                FROM cap_ai.document_chunks WHERE version_id=:ver ORDER BY ordinal
            """), {"ver": planted["version"]}).all()
            assert chunks == [("legacy text", None, "TEXT", None, None, True, True)] * 2
            # Originals, grants, registry, ledger and history are untouched.
            assert db.execute(text("""
                SELECT sha256,artifact_ref FROM cap_ai.document_versions WHERE id=:ver
            """), {"ver": planted["version"]}).one() == (
                planted["sha256"], planted["artifact"],
            )
            assert db.scalar(text("""
                SELECT count(*) FROM cap_ai.document_grants WHERE document_id=:doc
            """), {"doc": planted["document"]}) == 1
            assert db.execute(text("""
                SELECT revision,purpose,state FROM cap_ai.model_operations
                WHERE operation_key='legacy-ledger-row'
            """)).one() == (planted["revision"], "EMBEDDING", "UNCERTAIN")
            assert db.scalar(text(
                "SELECT content FROM cap_ai.messages WHERE content='private question'"
            )) == "private question"
            # The migration adds the internal profile without a registry table.
            assert db.scalar(text("SELECT cap_ai.current_index_profile()")) == INDEX_PROFILE


@pytest.fixture
def reset(admin_db):
    with admin_db.connect() as db:
        name = db.scalar(text("SELECT current_database()"))

    def run(**kwargs):
        confirm = kwargs.pop("confirm", name)
        with Session(admin_db) as session:
            return reset_development_index(session, confirm=confirm, **kwargs)

    return run


def version_state(admin_db, version):
    with admin_db.connect() as db:
        return db.execute(text("""
            SELECT status,chunk_count,indexed_embedding_revision,index_profile
            FROM cap_ai.document_versions WHERE id=:ver
        """), {"ver": version}).one()


def jobs_of(admin_db, version):
    with admin_db.connect() as db:
        return db.execute(text("""
            SELECT id,state,attempts,publish_attempts,next_dispatch_at,dispatched_at,
                lease_token,lease_until,delegation_hash,error_code,
                target_embedding_revision,embedding_attempt
            FROM cap_ai.ingestion_jobs WHERE version_id=:ver
        """), {"ver": version}).all()


def active_version(admin_db, document):
    with admin_db.connect() as db:
        return db.scalar(text(
            "SELECT active_version FROM cap_ai.documents WHERE id=:doc"
        ), {"doc": document})


def test_staging_writes_the_profile_and_embeds_the_index_text(
    admin_db, indexing, monkeypatch,  # noqa: F811 - fixture
):
    doc, _, _ = indexing
    sent = []

    def invoke(model, payload, before_send):
        before_send()
        sent.append(payload["input"])
        return response(model, payload)

    monkeypatch.setattr(gateway, "invoke", invoke)
    call(doc)

    with admin_db.connect() as db:
        assert db.scalar(text("""
            SELECT index_profile FROM cap_ai.document_versions WHERE id=:ver
        """), {"ver": doc["version_id"]}) == INDEX_PROFILE
        rows = db.execute(text("""
            SELECT ordinal,body,index_text,chunk_type,lexical_body,folded_body
            FROM cap_ai.document_chunks WHERE version_id=:ver ORDER BY ordinal
        """), {"ver": doc["version_id"]}).all()
    assert len(rows) == 9
    for row in rows:
        # The evidence body stays untouched; the search representation carries context.
        assert row.index_text.endswith(row.body)
        assert row.body == f"chunk {row.ordinal}"
        assert row.chunk_type == "TEXT"
        assert row.lexical_body == row.body
        assert row.folded_body == normalize_lexical(row.body)
    # Every embedding batch carries the index text, not the bare evidence body.
    assert [item for batch in sent for item in batch] == [row.index_text for row in rows]


def test_rebuild_scopes_to_current_versions_and_keeps_originals(client, admin_db, actors, reset):
    library = seed_app(admin_db, actors["user"], actors["other"], with_package=False)
    first = active_chunk(client, admin_db, library.app, library.owner, "maintenance first")
    second = active_chunk(client, admin_db, library.app, library.owner, "maintenance second")
    assert version_state(admin_db, first["version_id"]).index_profile == INDEX_PROFILE

    report = reset(dry_run=True)
    assert report["dry_run"] is True and report["jobs_created"] == 0
    assert set(report["reset_versions"]) >= {first["version_id"], second["version_id"]}
    assert str(jobs_of(admin_db, first["version_id"])[0].id) == first["job_id"]
    assert version_state(admin_db, first["version_id"]).chunk_count == 1

    report = reset()
    assert report["jobs_created"] >= 2
    assert first["version_id"] in report["reset_versions"]
    assert report["chunks_deleted"] >= 2

    for doc in (first, second):
        assert version_state(admin_db, doc["version_id"]) == ("PENDING", None, None, None)
        assert active_version(admin_db, doc["document_id"]) is None
        jobs = jobs_of(admin_db, doc["version_id"])
        assert len(jobs) == 1
        job = jobs[0]
        assert str(job.id) != doc["job_id"]
        assert (job.state, job.attempts, job.publish_attempts) == ("PENDING", 0, 0)
        assert job.next_dispatch_at is not None
        assert (job.dispatched_at, job.lease_token, job.lease_until, job.delegation_hash,
                job.error_code, job.target_embedding_revision) == (None,) * 6
        assert job.embedding_attempt == 0
        with admin_db.connect() as db:
            assert db.scalar(text("""
                SELECT count(*) FROM cap_ai.document_chunks WHERE version_id=:ver
            """), {"ver": doc["version_id"]}) == 0
    with admin_db.connect() as db:
        # Document and version identities survive; only the derived index changed.
        assert db.execute(text("""
            SELECT count(*) FROM cap_ai.documents WHERE id=ANY(:docs)
        """), {"docs": [first["document_id"], second["document_id"]]}).scalar() == 2
        assert db.execute(text("""
            SELECT count(*) FROM cap_ai.ingestion_jobs WHERE version_id=ANY(:vers)
        """), {"vers": [first["version_id"], second["version_id"]]}).scalar() == 2


def test_rebuild_is_repeatable_without_duplicate_jobs(client, admin_db, actors, reset):
    library = seed_app(admin_db, actors["user"], actors["other"], with_package=False)
    doc = active_chunk(client, admin_db, library.app, library.owner, "maintenance")
    reset()
    first_job = jobs_of(admin_db, doc["version_id"])[0].id
    again = reset()
    assert again["chunks_deleted"] == 0
    jobs = jobs_of(admin_db, doc["version_id"])
    assert len(jobs) == 1 and jobs[0].id != first_job
    assert version_state(admin_db, doc["version_id"]).status == "PENDING"


def test_stale_claim_cannot_stage_or_activate_after_reset(client, admin_db, actors, reset):
    library = seed_app(admin_db, actors["user"], actors["other"], with_package=False)
    doc = active_chunk(client, admin_db, library.app, library.owner, "maintenance")
    with admin_db.begin() as db:
        revision = db.scalar(text(
            "SELECT indexed_embedding_revision FROM cap_ai.document_versions WHERE id=:ver"
        ), {"ver": doc["version_id"]})
        token = uuid4()
        db.execute(text("""
            UPDATE cap_ai.ingestion_jobs SET state='INDEXING',lease_token=:token,
                lease_until=now()+interval '5 minutes',target_embedding_revision=:rev,
                delegation_hash=:delegation
            WHERE id=:job
        """), {
            "token": token, "rev": revision, "job": doc["job_id"],
            "delegation": sha256(b"stale").hexdigest(),
        })
    stale = ingestion.Claim(doc["job_id"], token, "stale", revision, 0, 2)

    reset()

    assert ingestion.claim_job(doc["job_id"]) is None
    with pytest.raises(ingestion.ClaimLost):
        ingestion.stage_chunks(stale, [Chunk("maintenance", (), (), ())])
    with pytest.raises(ingestion.ClaimLost):
        ingestion.persist_embedding_batch(
            stale, [0], ingestion.EmbeddingResult(revision, 2, [[1.0, 0.0]]),
        )
    assert active_version(admin_db, doc["document_id"]) is None
    assert version_state(admin_db, doc["version_id"]).status == "PENDING"


def test_uncertain_attempts_stay_blocked_until_accepted(client, admin_db, actors, reset):
    library = seed_app(admin_db, actors["user"], actors["other"], with_package=False)
    doc = active_chunk(client, admin_db, library.app, library.owner, "maintenance")
    with admin_db.begin() as db:
        revision = db.scalar(text(
            "SELECT indexed_embedding_revision FROM cap_ai.document_versions WHERE id=:ver"
        ), {"ver": doc["version_id"]})
        db.execute(text("""
            UPDATE cap_ai.document_chunks SET embedding=NULL,dimension=NULL,model_revision=NULL
            WHERE version_id=:ver
        """), {"ver": doc["version_id"]})
        db.execute(text("""
            UPDATE cap_ai.ingestion_jobs SET target_embedding_revision=:rev WHERE id=:job
        """), {"rev": revision, "job": doc["job_id"]})
        db.execute(text("""
            INSERT INTO cap_ai.model_operations(operation_key,revision,purpose,state)
            VALUES (:key,:rev,'EMBEDDING','MAY_HAVE_SENT')
        """), {
            "key": sha256(
                f"EMBEDDING:ingest:{doc['job_id']}:embedding:{revision}:0:0".encode()
            ).hexdigest(),
            "rev": revision,
        })
        assert db.scalar(text("SELECT cap_ai.embedding_attempt_uncertain(:job)"),
                         {"job": doc["job_id"]})

    blocked = reset()
    assert doc["version_id"] in blocked["blocked_uncertain"]
    assert doc["version_id"] not in blocked["reset_versions"]
    # Nothing was deleted or rekeyed for the blocked version.
    assert str(jobs_of(admin_db, doc["version_id"])[0].id) == doc["job_id"]
    assert version_state(admin_db, doc["version_id"]).status == "READY"

    accepted = reset(accept_uncertain=True)
    assert doc["version_id"] in accepted["accepted_uncertain"]
    job = jobs_of(admin_db, doc["version_id"])
    assert len(job) == 1 and str(job[0].id) != doc["job_id"]
    with admin_db.connect() as db:
        # The old ledger row is preserved and cannot be reached from the new job.
        assert db.scalar(text("""
            SELECT state FROM cap_ai.model_operations
            WHERE operation_key=:key
        """), {
            "key": sha256(
                f"EMBEDDING:ingest:{doc['job_id']}:embedding:{revision}:0:0".encode()
            ).hexdigest(),
        }) == "MAY_HAVE_SENT"
        assert not db.scalar(text(
            "SELECT cap_ai.embedding_attempt_uncertain(:job)"
        ), {"job": job[0].id})
    assert ingestion.embedding_key(job[0].id, revision, 0, 0) != ingestion.embedding_key(
        doc["job_id"], revision, 0, 0,
    )


def test_original_stays_reachable_while_the_v1_citation_is_gone(client, admin_db, actors, reset):
    library = seed_app(admin_db, actors["user"], actors["other"], with_package=False)
    doc = active_chunk(client, admin_db, library.app, library.owner, "maintenance")
    headers = client.actor_headers(library.owner)
    original = f"/api/cap/ai/documents/{doc['document_id']}/original"
    citation = (
        f"/api/cap/ai/documents/{doc['document_id']}/citations/{doc['chunk_id']}"
        f"?version_id={doc['version_id']}"
    )
    assert client.get(citation, headers=headers).status_code == 200
    assert client.get(original, headers=headers, follow_redirects=False).status_code == 307

    reset()

    assert client.get(citation, headers=headers).status_code == 404
    # COALESCE(active_version, desired_version) keeps the verified bytes reachable.
    assert client.get(original, headers=headers, follow_redirects=False).status_code == 307


def test_same_version_memory_returns_only_after_ready_and_permission(
    client, admin_db, actors, reset,
):
    library = seed_app(admin_db, actors["user"], actors["other"], with_package=False)
    doc = active_chunk(client, admin_db, library.app, library.owner, "maintenance")
    actor = library.owner
    sources = (SourceRef(doc["document_id"], doc["version_id"]),)
    with admin_db.begin() as db:
        conversation = db.scalar(text("""
            INSERT INTO cap_ai.conversations(owner_id,title,summary,summary_sources,
                summarized_through_seq) VALUES (:actor,'Memory',:summary,
                CAST(:sources AS jsonb),1) RETURNING id
        """), {
            "actor": actor.user_id, "summary": "Earlier safety summary",
            "sources": pack_sources(sources),
        })
        revision = db.scalar(text(
            "SELECT indexed_embedding_revision FROM cap_ai.document_versions WHERE id=:ver"
        ), {"ver": doc["version_id"]})

    def summary():
        with Session(admin_db) as session:
            return load_memory(session, actor, conversation, 10).summary

    assert summary() == "Earlier safety summary"

    reset()
    assert summary() == ""

    # Rebuilt: the same version is searchable again once it is READY and permitted.
    with admin_db.begin() as db:
        db.execute(text("""
            UPDATE cap_ai.document_versions SET status='READY',chunk_count=1,
                indexed_embedding_revision=:rev,index_profile=cap_ai.current_index_profile()
            WHERE id=:ver
        """), {"ver": doc["version_id"], "rev": revision})
        db.execute(text(
            "UPDATE cap_ai.documents SET active_version=:ver WHERE id=:doc"
        ), {"ver": doc["version_id"], "doc": doc["document_id"]})
        db.execute(text("""
            INSERT INTO cap_ai.document_chunks(
                version_id,ordinal,body,provenance,index_text,lexical_body,embedding,
                dimension,model_revision
            ) VALUES (:ver,0,'maintenance','{}','maintenance','maintenance','[0,1]',2,:rev)
        """), {"ver": doc["version_id"], "rev": revision})
    assert summary() == "Earlier safety summary"

    with admin_db.begin() as db:
        db.execute(text(
            "DELETE FROM core.user_roles WHERE user_id=:actor AND role_name=:role"
        ), {"actor": actor.user_id, "role": actor.role})
    assert summary() == ""


def test_rebuild_guard_refuses_a_user_database(admin_db, monkeypatch):
    monkeypatch.delenv(ALLOW_DESTRUCTIVE_ENV, raising=False)
    with disposable_database("cap_ai_guard", test_name=False) as (name, url, engine):
        assert not name.endswith("_test")
        with Session(engine) as session:
            with pytest.raises(ResetRefused, match="does not end in '_test'"):
                reset_development_index(session, confirm=name)
        monkeypatch.setenv(ALLOW_DESTRUCTIVE_ENV, "1")
        with Session(engine) as session:
            with pytest.raises(ResetRefused, match="does not match"):
                reset_development_index(session, confirm=f"{name}_typo")


def test_rebuild_always_requires_the_database_name_as_confirmation(admin_db):
    with admin_db.connect() as db:
        name = db.scalar(text("SELECT current_database()"))
    with Session(admin_db) as session:
        with pytest.raises(ResetRefused, match="does not match"):
            reset_development_index(session, confirm="something-else")
    with Session(admin_db) as session:
        assert reset_development_index(session, confirm=name, dry_run=True)["database"] == name
