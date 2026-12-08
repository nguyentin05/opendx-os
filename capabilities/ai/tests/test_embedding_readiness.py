# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 DX-OS Open-Core Contributors

from sqlalchemy import text
from test_knowledge_access import register_file, seed_app, seed_file


def bind_embedding(db, execution="LOCAL"):
    provider = db.scalar(text("""
        INSERT INTO cap_ai.model_providers(name, execution, endpoint, protocol)
        VALUES (gen_random_uuid()::text,:execution,'http://localhost','openai') RETURNING id
    """), {"execution": execution})
    revision = db.scalar(text("""
        INSERT INTO cap_ai.models(provider_id,purpose,name,dimension,input_chars,output_tokens)
        VALUES (:provider,'EMBEDDING','test',2,1000,1) RETURNING revision
    """), {"provider": provider})
    if db.scalar(text("SELECT to_regclass('cap_ai.model_deployments')")) is not None:
        db.execute(text("""
            INSERT INTO cap_ai.model_deployments(revision, provider_id) VALUES (:rev, :provider)
        """), {"rev": revision, "provider": provider})
    db.execute(text("UPDATE cap_ai.model_slots SET revision=:rev WHERE purpose='EMBEDDING'"),
               {"rev": revision})
    return provider, revision


def test_readiness_requires_complete_current_revision(client, admin_db, actors):
    user = actors["user"]
    library = seed_app(admin_db, user, actors["other"], with_application=False)
    doc = register_file(
        client, library.owner, seed_file(admin_db, library.app, library.owner, b"test"),
    )
    with admin_db.begin() as db:
        provider, revision = bind_embedding(db)
        args = {"version": doc["version_id"], "rev": revision}

        def ready():
            return db.scalar(text("SELECT cap_ai.embedding_ready(:version)"), args)

        assert not ready()
        db.execute(text("""
            UPDATE cap_ai.document_versions SET status='READY',chunk_count=2,
                indexed_embedding_revision=:rev,
                index_profile=cap_ai.current_index_profile() WHERE id=:version
        """), args)
        db.execute(text("""
            INSERT INTO cap_ai.document_chunks(
                version_id,ordinal,body,provenance,index_text,lexical_body,
                embedding,dimension,model_revision
            ) VALUES (:version,0,'first','{}','first','first','[1,0]',2,:rev)
        """), args)
        assert not ready()
        db.execute(text("""
            INSERT INTO cap_ai.document_chunks(
                version_id,ordinal,body,provenance,index_text,lexical_body
            ) VALUES (:version,1,'second','{}','second','second')
        """), args)
        assert not ready()
        db.execute(text("""
            UPDATE cap_ai.document_chunks SET embedding='[0,1]',dimension=2,model_revision=:rev
            WHERE version_id=:version AND ordinal=1
        """), args)
        db.execute(text("""
            UPDATE cap_ai.document_chunks SET embedding='[0,0]'
            WHERE version_id=:version AND ordinal=1
        """), args)
        assert not ready()
        db.execute(text("""
            UPDATE cap_ai.document_chunks SET embedding='[0,1]'
            WHERE version_id=:version AND ordinal=1
        """), args)
        assert ready()
        db.execute(text(
            "UPDATE cap_ai.document_versions SET index_profile='legacy' WHERE id=:version"
        ), args)
        assert not ready()
        db.execute(text("""
            UPDATE cap_ai.document_versions SET index_profile=cap_ai.current_index_profile()
            WHERE id=:version
        """), args)
        assert ready()
        db.execute(text("UPDATE cap_ai.model_providers SET enabled=false WHERE id=:id"),
                   {"id": provider})
        assert not ready()
        # This provider is the shared EMBEDDING slot's binding, so leaving it disabled
        # would make every later test in this database unready.
        db.execute(text("UPDATE cap_ai.model_providers SET enabled=true WHERE id=:id"),
                   {"id": provider})
        assert ready()


def test_worker_grants_are_narrow(admin_db):
    with admin_db.connect() as db:
        assert db.scalar(text("""
            SELECT has_column_privilege('dxos_ai_worker','cap_ai.document_chunks','embedding',
                'UPDATE')
            AND NOT has_column_privilege('dxos_ai_worker','cap_ai.document_chunks','body','UPDATE')
            AND NOT has_table_privilege('dxos_ai_worker','cap_ai.model_operations','SELECT,UPDATE')
            AND has_function_privilege('dxos_ai_worker',
                'cap_ai.model_operation_state(text)','EXECUTE')
            AND has_function_privilege('dxos_ai_worker','cap_ai.current_index_profile()','EXECUTE')
            AND has_column_privilege('dxos_ai_worker','cap_ai.document_versions','index_profile',
                'UPDATE')
            AND NOT has_table_privilege('dxos_ai_worker','cap_ai.document_chunks','DELETE')
            AND NOT has_table_privilege('dxos_ai_worker','cap_ai.document_versions','DELETE')
            AND NOT has_function_privilege('dxos_ai_broker',
                'cap_ai.model_operation_state(text)','EXECUTE')
        """))



def test_legacy_ready_migration_preserves_content(admin_db, actors):
    import pytest
    from alembic import command
    from alembic.config import Config

    with admin_db.connect() as db:
        if db.scalar(text("SELECT version_num FROM cap_ai.alembic_version")) != "0007":
            pytest.skip("requires a separate disposable database migrated to revision 0007")
    library = seed_app(admin_db, actors["user"], actors["other"], with_application=False)
    files = [
        seed_file(admin_db, library.app, library.owner, body)
        for body in (b"complete", b"partial", b"failed")
    ]
    with admin_db.begin() as db:
        # Seed the 0007 schema directly. Today's registration route needs newer columns.
        complete, partial, failed = [
            db.execute(text("""
                WITH document AS (
                    INSERT INTO cap_ai.documents(app_id,owner_id,file_id,title)
                    SELECT app_id,uploaded_by,id,file_name FROM core.files WHERE id=:file
                    RETURNING id
                ), version AS (
                    INSERT INTO cap_ai.document_versions(document_id,sha256,size_bytes,media_type)
                    SELECT document.id,f.sha256_hash,f.size_bytes,f.mime_type
                    FROM document JOIN core.files f ON f.id=:file
                    RETURNING id,document_id
                )
                INSERT INTO cap_ai.ingestion_jobs(version_id)
                SELECT id FROM version RETURNING id AS job_id,version_id,
                    (SELECT id FROM document) AS document_id
            """), {"file": file_id}).mappings().one()
            for file_id in files
        ]
        _, revision = bind_embedding(db)
        ledger = db.scalar(text("""
            INSERT INTO cap_ai.model_operations(operation_key,revision,purpose,state)
            VALUES ('legacy-uncertain',:rev,'EMBEDDING','UNCERTAIN') RETURNING operation_key
        """), {"rev": revision})
        conversation = db.scalar(text("""
            INSERT INTO cap_ai.conversations(owner_id,title) VALUES (:actor,'History') RETURNING id
        """), {"actor": library.owner.user_id})
        message = db.scalar(text("""
            INSERT INTO cap_ai.messages(conversation_id,seq,role,content,status,client_turn_id)
            VALUES (:id,1,'user','private question','SUCCEEDED',gen_random_uuid()) RETURNING id
        """), {"id": conversation})
        chunks = []
        for doc, state, vector in (
            (complete, "READY", "[1,0]"), (partial, "READY", None), (failed, "FAILED", None),
        ):
            args = {
                "doc": doc["document_id"], "ver": doc["version_id"], "state": state,
                "vector": vector, "rev": revision if vector else None,
                "dim": 2 if vector else None,
            }
            db.execute(text("""
                UPDATE cap_ai.documents SET active_version=:ver,desired_version=:ver WHERE id=:doc
            """), args)
            db.execute(text(
                "UPDATE cap_ai.document_versions SET status=:state WHERE id=:ver"
            ), args)
            db.execute(text("""
                UPDATE cap_ai.ingestion_jobs SET state=:state,attempts=2 WHERE version_id=:ver
            """), args)
            chunks.append(db.scalar(text("""
                INSERT INTO cap_ai.document_chunks(
                    version_id,ordinal,body,provenance,model_revision,dimension,embedding
                ) VALUES (:ver,0,'legacy text','{}',:rev,:dim,CAST(:vector AS public.vector))
                RETURNING id
            """), args))

    command.upgrade(Config("alembic.ini"), "head")

    with admin_db.connect() as db:
        for doc, expected in (
            # Revision 0013 requires the current index profile, so a legacy index is
            # preserved but is no longer searchable until an explicit rebuild.
            (complete, ("READY", 2, 1, False)), (partial, ("PENDING", 0, 1, False)),
            (failed, ("FAILED", 2, None, False)),
        ):
            assert db.execute(text("""
                SELECT j.state,j.attempts,v.chunk_count,cap_ai.embedding_ready(v.id)
                FROM cap_ai.ingestion_jobs j JOIN cap_ai.document_versions v ON v.id=j.version_id
                WHERE j.id=:job
            """), {"job": doc["job_id"]}).one() == expected
        assert db.scalars(text("""
            SELECT body FROM cap_ai.document_chunks WHERE id=ANY(:ids)
        """), {"ids": chunks}).all() == ["legacy text"] * 3
        assert db.scalar(text(
            "SELECT content FROM cap_ai.messages WHERE id=:id"
        ), {"id": message}) == "private question"
        assert db.scalar(text(
            "SELECT state FROM cap_ai.model_operations WHERE operation_key=:key"
        ), {"key": ledger}) == "UNCERTAIN"
