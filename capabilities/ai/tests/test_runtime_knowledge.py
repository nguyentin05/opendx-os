# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 DX-OS Open-Core Contributors

import json
import os
import subprocess
from hashlib import sha256
from pathlib import Path
from uuid import uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError


def seed_runtime(db, uploader, reader, *, mode="RESTRICTED"):
    app = "runtime_" + uuid4().hex[:12]
    manage, read = f"role_{app}_manager", f"role_{app}_reader"
    spec = {
        "knowledge": {
            "version": 1,
            "application": {
                "allowedRoles": [read],
                "manageRoles": [manage],
            },
        }
    }
    args = {
        "app": app,
        "manage": manage,
        "read": read,
        "actor": uploader,
        "reader": reader,
        "spec": json.dumps(spec),
        "file": uuid4(),
        "doc": uuid4(),
        "ver": uuid4(),
        "hash": sha256(b"# Runtime knowledge").hexdigest(),
        "mode": mode,
    }
    for query in (
        """INSERT INTO core.apps(
               app_id, display_name, version, status, spec, publication_generation)
           VALUES (:app,:app,'1','Ready',CAST(:spec AS jsonb),1)""",
        "INSERT INTO core.app_capabilities (app_id,cap_id) "
        "VALUES (:app,'cap-ai'),(:app,'cap-process')",
        "INSERT INTO core.roles(name,app_id) VALUES (:manage,:app),(:read,:app)",
        "INSERT INTO core.user_roles (user_id,role_name) VALUES (:actor,:manage),(:reader,:read)",
        """INSERT INTO core.files(id,app_id,bucket,object_key,file_name,scan_status,sha256_hash,
                                 uploaded_by,mime_type,size_bytes,read_policy)
           VALUES (:file,:app,'test',:app,'runtime.md','CLEAN',:hash,:actor,'text/markdown',19,
                   'APP_KNOWLEDGE')""",
        """INSERT INTO cap_ai.documents (id,app_id,file_id,title,access_mode,allowed_roles)
           VALUES (:doc,:app,:file,'Runtime knowledge',:mode,ARRAY[:read])""",
        """INSERT INTO cap_ai.document_versions(id,document_id,sha256,size_bytes,media_type)
           VALUES (:ver,:doc,:hash,19,'text/markdown')""",
        "UPDATE cap_ai.documents SET desired_version=:ver WHERE id=:doc",
    ):
        db.execute(text(query), args)
    return args | {"policy": spec}


def test_runtime_source_authority(admin_db, actors):
    with admin_db.begin() as db:
        args = seed_runtime(db, actors["user"].user_id, actors["other"].user_id, mode="ROLE")

        def check(query):
            return db.scalar(text(f"SELECT {query}"), args)

        assert check("cap_ai.source_current(:doc,:ver)")
        db.execute(text("UPDATE cap_ai.document_versions SET size_bytes=20 WHERE id=:ver"), args)
        assert not check("cap_ai.source_current(:doc,:ver)")
        db.execute(text("UPDATE cap_ai.document_versions SET size_bytes=19 WHERE id=:ver"), args)
        db.execute(text("UPDATE core.files SET scan_status='QUARANTINED' WHERE id=:file"), args)
        assert not check("cap_ai.source_current(:doc,:ver)")
        db.execute(text("UPDATE core.files SET scan_status='CLEAN' WHERE id=:file"), args)
        assert check("cap_ai.source_access(:actor,:manage,:doc,:ver,true)")
        assert not check("cap_ai.source_access(:actor,:manage,:doc,:ver,false)")
        assert check("cap_ai.source_access(:reader,:read,:doc,:ver,false)")
        assert not check("cap_ai.source_access(:reader,:read,:doc,:ver,true)")
        assert check("EXISTS (SELECT FROM cap_ai.app_knowledge_file(:actor,:manage,:file))")
        assert not check("EXISTS (SELECT FROM cap_ai.app_knowledge_file(:reader,:read,:file))")
        db.execute(
            text("DELETE FROM core.user_roles WHERE user_id=:actor AND role_name=:manage"), args
        )
        assert check("cap_ai.source_current(:doc,:ver)")
        assert not check("cap_ai.source_access(:actor,:manage,:doc,:ver,true)")
        db.execute(text("UPDATE core.apps SET status='Removed' WHERE app_id=:app"), args)
        assert not check("cap_ai.source_current(:doc,:ver)")
        assert not check("cap_ai.source_access(:reader,:read,:doc,:ver,false)")


def test_app_grant_fences(admin_db, actors):
    with admin_db.begin() as db:
        args = seed_runtime(db, actors["user"].user_id, actors["other"].user_id)

        def grant():
            db.execute(
                text("""
                INSERT INTO cap_ai.document_grants (
                    document_id,user_id,incarnation,authority_generation,granted_by)
                SELECT d.id,:reader,d.access_epoch,a.publication_generation,:actor
                FROM cap_ai.documents d JOIN core.apps a USING (app_id) WHERE d.id=:doc
                ON CONFLICT (document_id,user_id) DO UPDATE SET incarnation=EXCLUDED.incarnation,
                    authority_generation=EXCLUDED.authority_generation
            """),
                args,
            )

        def read():
            return db.scalar(
                text("SELECT cap_ai.source_access(:reader,:read,:doc,:ver,false)"), args
            )

        assert db.scalar(text("SELECT cap_ai.grant_eligible(:doc,:reader)"), args)
        assert not read()
        grant()
        assert read()
        db.execute(text("UPDATE cap_ai.documents SET access_mode='ROLE' WHERE id=:doc"), args)
        db.execute(text("UPDATE cap_ai.documents SET access_mode='RESTRICTED' WHERE id=:doc"), args)
        assert not read()
        grant()
        assert read()
        initial = args["policy"]
        for ceiling in ([args["read"], args["manage"]], [args["read"]]):
            initial["knowledge"]["application"]["allowedRoles"] = ceiling
            db.execute(
                text("""
                UPDATE core.apps SET spec=CAST(:updated AS jsonb),
                    publication_generation=publication_generation+1
                WHERE app_id=:app
            """),
                args | {"updated": json.dumps(initial)},
            )
        assert not read()
        grant()
        assert read()


def test_runtime_schema_upgrade_preserves_personal():
    from test_index_rebuild import (
        add_version,
        disposable_database,
        local_actors,
        migrate_to,
        migration_database,
        provision_core,
    )
    from test_knowledge_access import seed_app, seed_file

    with disposable_database("runtime_upgrade") as (_, url, db):
        provision_core(db)
        with migration_database(url):
            migrate_to("0014")
        actors = local_actors(db)
        app = seed_app(db, actors["user"], actors["other"], with_application=False)
        file = seed_file(db, app.app, app.owner)
        personal = {"owner": app.owner.user_id, "app": app.app, "file": file, "doc": uuid4()}
        legacy = {"app": app.app, "doc": uuid4(), "ver": uuid4()}
        with db.begin() as connection:
            connection.execute(
                text("""
                INSERT INTO cap_ai.documents(id,app_id,owner_id,file_id,title)
                VALUES (:doc,:app,:owner,:file,'Personal notes')
            """),
                personal,
            )
            connection.execute(
                text("""
                INSERT INTO cap_ai.documents(id,app_id,source_id,title)
                VALUES (:doc,:app,'handbook','Old package')
            """),
                legacy,
            )
            connection.execute(
                text("""
                INSERT INTO cap_ai.document_versions(id,document_id,sha256,size_bytes,media_type)
                VALUES (:ver,:doc,repeat('a',64),1,'text/markdown')
            """),
                legacy,
            )
            connection.execute(
                text("UPDATE cap_ai.documents SET desired_version=:ver WHERE id=:doc"), legacy
            )
            connection.execute(
                text("""
                INSERT INTO cap_ai.ingestion_jobs(version_id,state,lease_until)
                VALUES (:ver,'INDEXING',clock_timestamp()+interval '1 hour')
            """),
                legacy,
            )
            connection.execute(
                text("""
                INSERT INTO cap_ai.model_operations(operation_key,revision,purpose,state)
                VALUES ('retain-ledger',:ver,'EMBEDDING','UNCERTAIN')
            """),
                legacy,
            )
            connection.execute(
                text("""
                INSERT INTO cap_ai.conversations(owner_id,title,summary_sources)
                VALUES (:owner,'Retained history',jsonb_build_array(CAST(:doc AS text)))
            """),
                personal,
            )
        from test_knowledge_access import PRIVATE

        original = add_version(
            db,
            personal["doc"],
            {
                "incarnation": None,
                "declaration_hash": None,
                "artifact_ref": None,
                "sha256": sha256(PRIVATE).hexdigest(),
                "size_bytes": len(PRIVATE),
            },

            chunks=1,
        )
        with db.begin() as connection:
            connection.execute(
                text("""
                UPDATE cap_ai.documents SET desired_version=:version,active_version=:version
                WHERE id=:doc
            """),
                personal | original,
            )
            chunk = connection.execute(
                text("""
                SELECT id,embedding::text,body FROM cap_ai.document_chunks WHERE version_id=:version
            """),
                original,
            ).one()
        with (
            migration_database(url),
            pytest.raises(DBAPIError, match="Legacy package knowledge remains"),
        ):
            migrate_to("head")

        cleanup = Path(__file__).resolve().parents[3] / "scripts/cleanup-package-knowledge.sql"

        def run_cleanup(*flags):
            return subprocess.run(
                ["psql", "-X", "-f", str(cleanup), *flags],
                env=os.environ
                | {
                    "PGUSER": url.username,
                    "PGHOST": url.host,
                    "PGPORT": str(url.port),
                    "PGDATABASE": url.database,
                    "PGPASSWORD": url.password,
                },
                capture_output=True,
                text=True,
            )

        preview = run_cleanup()
        assert preview.returncode == 0 and str(legacy["doc"]) in preview.stdout
        fenced = run_cleanup("-v", "apply=true")
        assert fenced.returncode != 0 and "let their leases expire" in fenced.stderr
        with db.begin() as connection:
            assert connection.scalar(text("SELECT count(*) FROM cap_ai.documents")) == 2
            connection.execute(
                text("""
                UPDATE cap_ai.ingestion_jobs SET lease_until=clock_timestamp() WHERE version_id=:ver
            """),
                legacy,
            )
        applied = run_cleanup("-v", "apply=true")
        assert applied.returncode == 0, applied.stderr
        with migration_database(url):
            migrate_to("head")
        with db.connect() as connection:
            assert (
                connection.scalar(text("SELECT version_num FROM cap_ai.alembic_version")) == "0021"
            )
            assert connection.execute(
                text("""
                SELECT id,owner_id,file_id,active_version FROM cap_ai.documents
            """)
            ).one() == (personal["doc"], personal["owner"], personal["file"], original["version"])
            assert (
                connection.execute(
                    text("""
                SELECT id,embedding::text,body FROM cap_ai.document_chunks WHERE version_id=:version
            """),
                    original,
                ).one()
                == chunk
            )
            assert connection.scalar(
                text("SELECT cap_ai.source_current(:doc,:version)"), personal | original
            )
            assert not connection.scalar(text("SELECT cap_ai.source_current(:doc,:ver)"), legacy)
            assert (
                connection.scalar(text("SELECT state FROM cap_ai.model_operations")) == "UNCERTAIN"
            )
            assert (
                connection.scalar(text("SELECT title FROM cap_ai.conversations"))
                == "Retained history"
            )
            assert (
                connection.scalar(
                    text("SELECT read_policy FROM core.files WHERE id=:file"), personal
                )
                == "OWNER_ONLY"
            )


@pytest.mark.parametrize("defect", ["foreign", "missing", "duplicate", "wrong_version"])
def test_malformed_installed_policy_denies_all_application_authority(admin_db, actors, defect):
    with admin_db.begin() as db:
        args = seed_runtime(db, actors["user"].user_id, actors["other"].user_id, mode="ROLE")
        policy = args["policy"]["knowledge"]
        if defect == "wrong_version":
            policy["version"] = "1"
        elif defect == "duplicate":
            policy["application"]["allowedRoles"].append(args["read"])
        elif defect == "foreign":
            policy["application"]["manageRoles"].append("role_operator")
        else:
            policy["application"]["manageRoles"].append("role_missing")
        db.execute(text("UPDATE core.apps SET spec=CAST(:malformed AS jsonb) WHERE app_id=:app"),
                   args | {"malformed": json.dumps(args["policy"])})
        assert not db.scalar(text("SELECT cap_ai.source_current(:doc,:ver)"), args)
        assert not db.scalar(text(
            "SELECT cap_ai.app_knowledge_role(:actor,:app,:manage,true)"
        ), args)
        assert not db.scalar(text(
            "SELECT cap_ai.source_access(:reader,:read,:doc,:ver,false)"
        ), args)
