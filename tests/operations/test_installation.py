# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 DX-OS Open-Core Contributors
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

"""Operational packaging, out-of-tree installation, and backup verification tests."""

from __future__ import annotations

import os
import pathlib
import shutil
import subprocess
import tarfile
import tempfile
import unittest
import urllib.parse

ROOT = pathlib.Path(__file__).resolve().parents[2]


class TestInstallationAndPackaging(unittest.TestCase):
    def test_package_and_out_of_tree_install_with_spaces(self) -> None:
        res = subprocess.run(
            ["bash", str(ROOT / "scripts" / "package_release.sh"), "0.1.0-demo"],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(res.returncode, 0, res.stderr)

        archive = ROOT / "dist" / "dxos-open-core-0.1.0-demo.tar.gz"
        checksum = ROOT / "dist" / "dxos-open-core-0.1.0-demo.tar.gz.sha256"
        self.assertTrue(archive.is_file())
        self.assertTrue(checksum.is_file())

        with tarfile.open(archive, "r:gz") as tar:
            names = tar.getnames()
            self.assertIn("dxos-open-core-0.1.0-demo/contracts/manifest-v1.schema.json", names)
            # Example env files ship; generated ones (.env) never do.
            self.assertIn("dxos-open-core-0.1.0-demo/.env.models.example", names)
            self.assertIn("dxos-open-core-0.1.0-demo/deploy/compose/.env.example", names)
            self.assertNotIn("dxos-open-core-0.1.0-demo/.env", names)
            for excluded in (".agents", "AGENTS.md", "CLAUDE.md", "docs/superpowers"):
                self.assertFalse(
                    any(n.startswith(f"dxos-open-core-0.1.0-demo/{excluded}") for n in names),
                    f"Excluded path leaked into archive: {excluded}",
                )

            with tempfile.TemporaryDirectory() as tmp:
                tmp_path = pathlib.Path(tmp)
                extract_dir = tmp_path / "extracted source"
                extract_dir.mkdir()
                tar.extractall(extract_dir, filter="data")
                extracted_root = extract_dir / "dxos-open-core-0.1.0-demo"
                self.assertFalse((extracted_root / ".git").exists())

                target_dir = tmp_path / "install target with spaces"
                env = os.environ.copy()
                env["GOCACHE"] = "/tmp/opendx-install-gocache"
                inst = subprocess.run(
                    ["bash", str(extracted_root / "scripts" / "install.sh"), str(target_dir)],
                    cwd=extracted_root,
                    env=env,
                    capture_output=True,
                    text=True,
                    check=False,
                )
                self.assertEqual(inst.returncode, 0, inst.stderr)
                self.assertTrue((target_dir / "bin" / "dxos-operator").is_file())
                self.assertTrue((target_dir / "bin" / "cap-process").is_file())
                self.assertTrue((target_dir / "contracts" / "manifest-v1.schema.json").is_file())
                for compose_file in ("deploy/compose/compose.yaml", "deploy/compose/.env.example"):
                    self.assertTrue((target_dir / compose_file).is_file())

                # Missing prerequisite ('go' absent from PATH) must fail explicitly
                no_go_bin = tmp_path / "no-go-bin"
                no_go_bin.mkdir()
                for tool in ("bash", "sh", "dirname", "mkdir", "cp", "chmod", "cat", "rm"):
                    which = shutil.which(tool)
                    if which:
                        os.symlink(which, no_go_bin / tool)
                env_no_go = {"PATH": str(no_go_bin)}
                fail_go = subprocess.run(
                    [str(no_go_bin / "bash"), str(extracted_root / "scripts" / "install.sh"), str(tmp_path / "fail-go")],
                    cwd=extracted_root,
                    env=env_no_go,
                    capture_output=True,
                    text=True,
                    check=False,
                )
                self.assertNotEqual(fail_go.returncode, 0)

                # Missing runtime source directory must fail explicitly
                shutil.rmtree(extracted_root / "capabilities")
                fail_src = subprocess.run(
                    ["bash", str(extracted_root / "scripts" / "install.sh"), str(tmp_path / "fail-src")],
                    cwd=extracted_root,
                    env=env,
                    capture_output=True,
                    text=True,
                    check=False,
                )
                self.assertNotEqual(fail_src.returncode, 0)

    def test_restore_rejects_corrupted_object_digest(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = pathlib.Path(tmp)
            backup_dir = tmp_path / "backup"
            (backup_dir / "objects").mkdir(parents=True)
            (backup_dir / "database.sql").write_text("-- dummy\n", encoding="utf-8")
            obj_file = backup_dir / "objects" / "doc.pdf"
            obj_file.write_bytes(b"original-bytes")
            subprocess.run(
                ["bash", "-c", "find objects -type f -exec sha256sum {} + > objects.sha256 && sha256sum database.sql > database.sql.sha256"],
                cwd=backup_dir,
                check=True,
            )
            # Tamper with object bytes after checksum generation
            obj_file.write_bytes(b"tampered-bytes")

            env = os.environ.copy()
            env["DATABASE_URL"] = "postgres://invalid"
            env["OBJECTS_DIR"] = str(tmp_path / "restored-objects")
            res = subprocess.run(
                ["bash", str(ROOT / "scripts" / "restore.sh"), str(backup_dir)],
                cwd=ROOT,
                env=env,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertNotEqual(res.returncode, 0)


# The files scripts/ci/provision-test-db.sh applies: a freshly initialised installation.
PLATFORM_SQL = (
    "platform/postgres/init/01_core_schema.sql",
    "platform/postgres/init/02_capability_registry.sql",
    "platform/postgres/init/03_app_registry.sql",
    "platform/postgres/init/05_operator_deployments.sql",
    "platform/postgres/init/07_app_definitions.sql",
    "platform/postgres/capabilities/cap_hr.sql",
    "platform/postgres/capabilities/cap_work.sql",
    "platform/postgres/migrations/core/0007_work_item_source_version.sql",
    "platform/postgres/capabilities/cap_process.sql",
    "platform/postgres/capabilities/cap_data.sql",
    "platform/postgres/init/06_runtime_roles.sql",
    "platform/postgres/migrations/core/0008_account_status.sql",
    "platform/postgres/migrations/core/0009_app_knowledge_policy.sql",
)


@unittest.skipUnless(os.environ.get("TEST_DATABASE_URL"), "requires TEST_DATABASE_URL (disposable PostgreSQL 17)")
class TestBackupRestoreDatabase(unittest.TestCase):
    """backup.sh then restore.sh onto a fresh installation keeps what the runtime roles need."""

    def setUp(self) -> None:
        self.server = os.environ["TEST_DATABASE_URL"]
        suffix = str(os.getpid())
        self.source = self.database("backup_source_" + suffix)
        self.target = self.database("backup_target_" + suffix)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = pathlib.Path(tmp.name)
        (self.tmp / "objects").mkdir()
        self.install(self.source)
        self.psql(self.source, "INSERT INTO core.users (id, email, display_name) "
                  "VALUES ('00000000-0000-4000-8000-000000000001', 'restore@example.test', 'Restore Check')")
        # Hasura creates its catalog tables as dxos_hasura, the owner of hdb_catalog.
        self.psql(self.source, "SET ROLE dxos_hasura; CREATE TABLE hdb_catalog.hdb_metadata (id int)")

    def psql(self, url: str, sql: str) -> str:
        res = subprocess.run(["psql", "-X", "-q", "-At", "-v", "ON_ERROR_STOP=1", url, "-c", sql],
                             capture_output=True, text=True, check=False)
        self.assertEqual(res.returncode, 0, res.stderr)
        return res.stdout.strip()

    def database(self, name: str) -> str:
        self.psql(self.server, f"DROP DATABASE IF EXISTS {name} WITH (FORCE)")
        self.psql(self.server, f"CREATE DATABASE {name}")
        self.addCleanup(self.psql, self.server, f"DROP DATABASE IF EXISTS {name} WITH (FORCE)")
        return urllib.parse.urlparse(self.server)._replace(path="/" + name).geturl()

    def install(self, url: str) -> None:
        for file in PLATFORM_SQL:
            res = subprocess.run(["psql", "-X", "-q", "-v", "ON_ERROR_STOP=1", "-f", str(ROOT / file), url],
                                 capture_output=True, text=True, check=False)
            self.assertEqual(res.returncode, 0, file + ": " + res.stderr)

    def run_script(self, script: str, url: str, backup: pathlib.Path, **extra: str) -> subprocess.CompletedProcess:
        env = {k: v for k, v in os.environ.items()
               if k not in ("KESTRA_DATABASE_URL", "KEYCLOAK_DATABASE_URL", "KEYCLOAK_DATA_DIR")}
        env.update(DATABASE_URL=url, OBJECTS_DIR=str(self.tmp / "objects"), **extra)
        return subprocess.run(["bash", str(ROOT / "scripts" / script), str(backup)],
                              cwd=ROOT, env=env, capture_output=True, text=True, check=False)

    def test_runtime_roles_read_after_restore(self) -> None:
        backup = self.tmp / "backup"
        res = self.run_script("backup.sh", self.source, backup)
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(backup.stat().st_mode & 0o777, 0o700)
        for name in ("database.sql", "database.sql.sha256", "objects.sha256"):
            self.assertEqual((backup / name).stat().st_mode & 0o777, 0o600, name)

        self.install(self.target)
        res = self.run_script("restore.sh", self.target, backup)
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(self.psql(self.target, "SET ROLE dxos_authz; SELECT display_name FROM core.users "
                                   "WHERE email = 'restore@example.test'"), "Restore Check")
        self.psql(self.target, "SET ROLE dxos_hasura; SELECT 1 FROM hdb_catalog.hdb_metadata")

    def test_restore_names_role_that_cannot_read(self) -> None:
        self.psql(self.source, "REVOKE SELECT ON core.users FROM dxos_authz")
        backup = self.tmp / "backup"
        self.assertEqual(self.run_script("backup.sh", self.source, backup).returncode, 0)
        self.install(self.target)
        res = self.run_script("restore.sh", self.target, backup)
        self.assertNotEqual(res.returncode, 0)
        self.assertIn("refuses dxos_authz", res.stderr)

    def keycloak(self, name: str) -> str:
        """A stand-in for dxos_keycloak with the tables restore.sh checks."""
        url = self.database(name)
        self.psql(url, "CREATE TABLE realm (id text); CREATE TABLE user_entity (id text, username text)")
        return url

    def test_keycloak_database_round_trip(self) -> None:
        source, target = self.keycloak("kc_source_" + str(os.getpid())), self.keycloak("kc_target_" + str(os.getpid()))
        self.psql(source, "INSERT INTO realm VALUES ('dxos'); INSERT INTO user_entity VALUES ('u1', 'an.nguyen')")
        backup = self.tmp / "backup"
        res = self.run_script("backup.sh", self.source, backup, KEYCLOAK_DATABASE_URL=source)
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertNotIn("Keycloak accounts are not included", res.stderr)
        self.assertIn("keycloak.sql", (backup / "database.sql.sha256").read_text())

        self.install(self.target)
        res = self.run_script("restore.sh", self.target, backup)
        self.assertNotEqual(res.returncode, 0)
        self.assertIn("set KEYCLOAK_DATABASE_URL", res.stderr)

        res = self.run_script("restore.sh", self.target, backup, KEYCLOAK_DATABASE_URL=target)
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(self.psql(target, "SELECT username FROM user_entity"), "an.nguyen")

    def test_backup_warns_without_a_keycloak_store(self) -> None:
        res = self.run_script("backup.sh", self.source, self.tmp / "backup")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn("Keycloak accounts are not included", res.stderr)


if __name__ == "__main__":
    unittest.main()
