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
    db.execute(text("UPDATE cap_ai.model_slots SET revision=:rev WHERE purpose='EMBEDDING'"),
               {"rev": revision})
    return provider, revision


def test_readiness_requires_complete_current_revision(client, admin_db, actors):
    user = actors["user"]
    library = seed_app(admin_db, user, actors["other"], with_package=False)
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
                indexed_embedding_revision=:rev WHERE id=:version
        """), args)
        db.execute(text("""
            INSERT INTO cap_ai.document_chunks(
                version_id,ordinal,body,provenance,embedding,dimension,model_revision
            ) VALUES (:version,0,'first','{}','[1,0]',2,:rev)
        """), args)
        assert not ready()
        db.execute(text("""
            INSERT INTO cap_ai.document_chunks(version_id,ordinal,body,provenance)
            VALUES (:version,1,'second','{}')
        """), args)
        assert not ready()
        db.execute(text("""
            UPDATE cap_ai.document_chunks SET embedding='[0,1]',dimension=2,model_revision=:rev
            WHERE version_id=:version AND ordinal=1
        """), args)
        assert ready()
        db.execute(text("UPDATE cap_ai.model_providers SET enabled=false WHERE id=:id"),
                   {"id": provider})
        assert not ready()


def test_worker_grants_are_narrow(admin_db):
    with admin_db.connect() as db:
        assert db.scalar(text("""
            SELECT has_column_privilege('dxos_ai_worker','cap_ai.document_chunks','embedding',
                'UPDATE')
            AND NOT has_column_privilege('dxos_ai_worker','cap_ai.document_chunks','body','UPDATE')
            AND NOT has_table_privilege('dxos_ai_worker','cap_ai.model_operations','SELECT,UPDATE')
            AND has_function_privilege('dxos_ai_worker',
                'cap_ai.model_operation_state(text)','EXECUTE')
            AND NOT has_function_privilege('dxos_ai_broker',
                'cap_ai.model_operation_state(text)','EXECUTE')
        """))

