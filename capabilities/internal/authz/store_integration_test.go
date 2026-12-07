//go:build integration

// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 DX-OS Open-Core Contributors
//
// Licensed under the Apache License, Version 2.0 (the "License");
// you may not use this file except in compliance with the License.
// You may obtain a copy of the License at
//
//     http://www.apache.org/licenses/LICENSE-2.0
//
// Unless required by applicable law or agreed to in writing, software
// distributed under the License is distributed on an "AS IS" BASIS,
// WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
// See the License for the specific language governing permissions and
// limitations under the License.

package authz

import (
	"context"
	"database/sql"
	"errors"
	"os"
	"path/filepath"
	"strings"
	"testing"

	"github.com/opendx-os/opendx-os/capabilities/internal/auth"
	"github.com/opendx-os/opendx-os/capabilities/internal/testutil"
)

// authzGrants mirrors the dxos_authz grants in 06_runtime_roles.sql.
const authzGrants = `
DO $$ BEGIN
  IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'dxos_authz') THEN
    CREATE ROLE dxos_authz LOGIN NOSUPERUSER NOBYPASSRLS NOCREATEDB NOCREATEROLE NOINHERIT;
  END IF;
END $$;
GRANT USAGE ON SCHEMA core TO dxos_authz;
GRANT SELECT ON core.roles, core.user_roles, core.apps, core.capabilities TO dxos_authz;
GRANT SELECT, INSERT ON core.users TO dxos_authz;
GRANT UPDATE (email, display_name) ON core.users TO dxos_authz;
GRANT EXECUTE ON FUNCTION core.grant_role(UUID, TEXT, UUID, TEXT) TO dxos_authz;
GRANT EXECUTE ON FUNCTION core.revoke_role(UUID, TEXT, UUID, TEXT) TO dxos_authz;
GRANT EXECUTE ON FUNCTION core.bootstrap_operator(UUID) TO dxos_authz;
`

func platformDB(t *testing.T) *sql.DB {
	t.Helper()
	db := testutil.Database(t)
	for _, f := range []string{"01_core_schema.sql", "02_capability_registry.sql", "03_app_registry.sql", "07_app_definitions.sql"} {
		b, err := os.ReadFile(filepath.Join("..", "..", "..", "platform", "postgres", "init", f))
		if err != nil {
			t.Fatal(err)
		}
		if _, err := db.Exec(string(b)); err != nil {
			t.Fatalf("%s: %v", f, err)
		}
	}
	if _, err := db.Exec(authzGrants); err != nil {
		t.Fatal(err)
	}
	// Core migrations after the init files, as 09_core_migrations.sh applies them.
	for _, m := range []string{"0008_account_status.sql", "0012_member_role.sql", "0013_mirror_user_roles.sql"} {
		b, err := os.ReadFile(filepath.Join("..", "..", "..", "platform", "postgres", "migrations", "core", m))
		if err != nil {
			t.Fatal(err)
		}
		if _, err := db.Exec(string(b)); err != nil {
			t.Fatalf("%s: %v", m, err)
		}
	}
	return db
}

// asAuthz runs fn on a connection acting as dxos_authz, so missing grants fail.
func asAuthz(t *testing.T, db *sql.DB, fn func(store PostgresStore)) {
	t.Helper()
	db.SetMaxOpenConns(1)
	defer db.SetMaxOpenConns(0)
	// The session itself is dxos_authz, as in production: the role
	// administration functions check session_user.
	if _, err := db.Exec(`SET SESSION AUTHORIZATION dxos_authz`); err != nil {
		t.Fatal(err)
	}
	defer func() { _, _ = db.Exec(`RESET SESSION AUTHORIZATION`) }()
	var who string
	if err := db.QueryRow(`SELECT session_user`).Scan(&who); err != nil || who != "dxos_authz" {
		t.Fatalf("running as %q, want dxos_authz (%v)", who, err)
	}
	fn(PostgresStore{DB: db})
}

func TestPostgresStoreMirrorsIdentityIntegration(t *testing.T) {
	db := platformDB(t)
	ctx := context.Background()
	p := auth.Principal{Subject: "22222222-2222-4222-8222-222222222222", Email: "alice@example.test", Name: "Alice"}

	asAuthz(t, db, func(store PostgresStore) {
		if status, err := store.Mirror(ctx, p); err != nil || status != "ACTIVE" {
			t.Fatalf("first mirror: %q, %v", status, err)
		}
		if status, err := store.Mirror(ctx, p); err != nil || status != "ACTIVE" {
			t.Fatalf("unchanged mirror: %q, %v", status, err)
		}
		p.Name = "Alice Tran"
		if _, err := store.Mirror(ctx, p); err != nil {
			t.Fatal(err)
		}
	})

	// QA finding: an account recreated in Keycloak with the same email gets a
	// new subject. It must not be locked out by the stale row: that row
	// releases the address.
	recreated := auth.Principal{Subject: "33333333-3333-4333-8333-333333333333", Email: "ALICE@example.test", Name: "Alice"}
	asAuthz(t, db, func(store PostgresStore) {
		if status, err := store.Mirror(ctx, recreated); err != nil || status != "ACTIVE" {
			t.Fatalf("recreated account: %q, %v", status, err)
		}
	})
	var released string
	if err := db.QueryRow(`SELECT email FROM core.users WHERE id = $1`, p.Subject).Scan(&released); err != nil || !strings.HasSuffix(released, "@released.invalid") {
		t.Fatalf("stale row kept the address: %q, %v", released, err)
	}
	// The old account, if it were still live, takes its address back.
	asAuthz(t, db, func(store PostgresStore) {
		if _, err := store.Mirror(ctx, p); err != nil {
			t.Fatal(err)
		}
	})
	if err := db.QueryRow(`SELECT email FROM core.users WHERE id = $1`, recreated.Subject).Scan(&released); err != nil || !strings.HasSuffix(released, "@released.invalid") {
		t.Fatalf("addresses must move with the latest sign-in: %q, %v", released, err)
	}
	var name string
	if err := db.QueryRow(`SELECT display_name FROM core.users WHERE id = $1`, p.Subject).Scan(&name); err != nil || name != "Alice Tran" {
		t.Fatalf("display_name = %q, %v", name, err)
	}
	p.Name = "Alice Tran"

	// Disabling is Keycloak's decision, mirrored by an administrator or sync;
	// the webhook only reads it and never re-enables the account.
	if _, err := db.Exec(`UPDATE core.users SET status = 'DISABLED' WHERE id = $1`, p.Subject); err != nil {
		t.Fatal(err)
	}
	asAuthz(t, db, func(store PostgresStore) {
		if status, err := store.Mirror(ctx, p); err != nil || status != "DISABLED" {
			t.Fatalf("disabled account: %q, %v", status, err)
		}
	})
}

func TestPostgresStoreGrantsOnlyRolesInForceIntegration(t *testing.T) {
	db := platformDB(t)
	ctx := context.Background()
	const user = "22222222-2222-4222-8222-222222222222"
	setup := `
INSERT INTO core.users (id, email, display_name) VALUES ('` + user + `', 'alice@example.test', 'Alice');
INSERT INTO core.capabilities (cap_id, display_name, category_hpdi, base_route, enabled) VALUES
  ('cap-on', 'On', 'P', '/api/cap/on', true), ('cap-off', 'Off', 'P', '/api/cap/off', false);
INSERT INTO core.apps (app_id, display_name, version, spec, status) VALUES
  ('ready_app', 'Ready', '1', '{}', 'Ready'), ('gone_app', 'Gone', '1', '{}', 'Removed');
INSERT INTO core.roles (name, app_id, cap_id) VALUES
  ('role_ready', 'ready_app', NULL), ('role_gone', 'gone_app', NULL),
  ('role_cap_on', NULL, 'cap-on'), ('role_cap_off', NULL, 'cap-off');
INSERT INTO core.user_roles (user_id, role_name) VALUES
  ('` + user + `', 'role_ready'), ('` + user + `', 'role_gone'), ('` + user + `', 'role_cap_on'),
  ('` + user + `', 'role_cap_off'), ('` + user + `', 'role_auditor');`
	if _, err := db.Exec(setup); err != nil {
		t.Fatal(err)
	}
	asAuthz(t, db, func(store PostgresStore) {
		grants, err := store.Grants(ctx, user)
		if err != nil {
			t.Fatal(err)
		}
		var names []string
		for _, g := range grants {
			names = append(names, g.Role)
		}
		if got := strings.Join(names, ","); got != "role_auditor,role_cap_on,role_ready" {
			t.Fatalf("grants = %s, want platform, enabled-capability and Ready-app roles only", got)
		}
		apps, err := store.Apps(ctx, []string{"ready_app", "gone_app", "missing_app"})
		if err != nil || len(apps) != 1 || apps[0].AppID != "ready_app" || apps[0].DisplayName != "Ready" || string(apps[0].Spec) != "{}" {
			t.Fatalf("apps = %+v %v, want the Ready application only", apps, err)
		}
		if apps, err := store.Apps(ctx, nil); err != nil || len(apps) != 0 {
			t.Fatalf("no applications asked: %+v %v", apps, err)
		}
	})
}

// Role assignments change only through the audited functions: dxos_authz has
// no write access to core.user_roles, and every change lands in the core chain.
func TestPostgresStoreAdministersRolesIntegration(t *testing.T) {
	db := platformDB(t)
	ctx := context.Background()
	const admin, user = "11111111-1111-4111-8111-111111111111", "22222222-2222-4222-8222-222222222222"
	setup := `
INSERT INTO core.users (id, email, display_name) VALUES ('` + admin + `', 'admin@example.test', 'Admin'), ('` + user + `', 'alice@example.test', 'Alice');
INSERT INTO core.apps (app_id, display_name, version, spec, status) VALUES
  ('ready_app', 'Ready', '1', '{}', 'Ready'), ('gone_app', 'Gone', '1', '{}', 'Removed');
INSERT INTO core.roles (name, app_id, description) VALUES ('role_ready', 'ready_app', 'Uses the ready application'), ('role_gone', 'gone_app', '');`
	if _, err := db.Exec(setup); err != nil {
		t.Fatal(err)
	}
	audit := func() string {
		t.Helper()
		var got sql.NullString
		if err := db.QueryRow(`SELECT string_agg(action || ':' || (payload ->> 'role') || ':' || coalesce(acting_role, '-'), ',' ORDER BY seq)
			FROM core.audit_logs WHERE chain = 'core' AND entity_type = 'core.user_roles'`).Scan(&got); err != nil {
			t.Fatal(err)
		}
		return got.String
	}

	asAuthz(t, db, func(store PostgresStore) {
		// The first sign-in of the configured account becomes the operator, once.
		if made, err := store.BootstrapOperator(ctx, admin); err != nil || !made {
			t.Fatalf("bootstrap: %v %v", made, err)
		}
		if made, err := store.BootstrapOperator(ctx, user); err != nil || made {
			t.Fatalf("a second bootstrap must be refused: %v %v", made, err)
		}

		if err := store.GrantRole(ctx, admin, user, "role_ready"); err != nil {
			t.Fatal(err)
		}
		if err := store.GrantRole(ctx, admin, user, "role_ready"); err != nil {
			t.Fatalf("granting a held role must be a no-op: %v", err)
		}
		for what, err := range map[string]error{
			"a role of a removed application": store.GrantRole(ctx, admin, user, "role_gone"),
			"an unknown role":                 store.GrantRole(ctx, admin, user, "role_none"),
			"an unknown user":                 store.GrantRole(ctx, admin, "33333333-3333-4333-8333-333333333333", "role_ready"),
			"revoking from an unknown user":   store.RevokeRole(ctx, admin, "33333333-3333-4333-8333-333333333333", "role_ready"),
		} {
			if !errors.Is(err, ErrNotFound) {
				t.Errorf("%s: %v, want ErrNotFound", what, err)
			}
		}
		grants, err := store.Grants(ctx, user)
		if err != nil || len(grants) != 1 || grants[0].Role != "role_ready" {
			t.Fatalf("grants after granting = %+v %v", grants, err)
		}

		users, err := store.Users(ctx)
		if err != nil || len(users) < 2 {
			t.Fatalf("users = %+v %v", users, err)
		}
		byID := map[string]User{}
		for _, u := range users {
			byID[u.ID] = u
		}
		if got := strings.Join(byID[user].Roles, ","); got != "role_ready" || byID[admin].Roles[0] != "role_operator" || byID[user].Email != "alice@example.test" {
			t.Fatalf("users listing: %+v", byID)
		}
		// The workflow service account (03_app_registry.sql) is not a person.
		if _, listed := byID["22222222-2222-4222-8222-000000000005"]; listed {
			t.Fatal("the workflow service account must not be listed")
		}
		roles, err := store.Roles(ctx)
		if err != nil {
			t.Fatal(err)
		}
		names := map[string]string{}
		for _, r := range roles {
			names[r.Role] = r.AppID
		}
		if names["role_ready"] != "ready_app" || names["role_operator"] != "" {
			t.Fatalf("roles in force: %v", names)
		}
		// Every signed-in person holds role_member already (ADR 0017), so it is
		// not offered as a role an operator may assign.
		if _, listed := names["role_member"]; listed {
			t.Fatal("role_member must not be offered for assignment")
		}
		if _, listed := names["role_gone"]; listed {
			t.Fatal("a role of a removed application is not in force")
		}

		if err := store.RevokeRole(ctx, admin, user, "role_ready"); err != nil {
			t.Fatal(err)
		}
		if err := store.RevokeRole(ctx, admin, user, "role_ready"); err != nil {
			t.Fatalf("revoking a role that is not held must be a no-op: %v", err)
		}
		if grants, _ := store.Grants(ctx, user); len(grants) != 0 {
			t.Fatalf("grants after revoking = %+v", grants)
		}

		// The connection cannot write assignments itself.
		if _, err := store.DB.ExecContext(ctx, `INSERT INTO core.user_roles (user_id, role_name) VALUES ($1, 'role_operator')`, user); err == nil {
			t.Fatal("dxos_authz must not write core.user_roles directly")
		}
		if _, err := store.DB.ExecContext(ctx, `DELETE FROM core.user_roles`); err == nil {
			t.Fatal("dxos_authz must not delete from core.user_roles directly")
		}
	})

	// One audit row per change that happened; no-ops leave none.
	if got := audit(); got != "BOOTSTRAP_OPERATOR:role_operator:-,GRANT_ROLE:role_ready:role_operator,REVOKE_ROLE:role_ready:role_operator" {
		t.Fatalf("audit of role changes = %s", got)
	}
	var grantedBy string
	if err := db.QueryRow(`SELECT granted_by::text FROM core.user_roles WHERE role_name = 'role_operator' AND user_id = $1`, admin).Scan(&grantedBy); err != nil || grantedBy != admin {
		t.Fatalf("granted_by = %s %v", grantedBy, err)
	}
	// Another connection cannot use the functions, even a privileged one.
	if _, err := db.Exec(`SELECT core.grant_role($1, 'role_operator', $2, 'role_ready')`, admin, user); err == nil || !strings.Contains(err.Error(), "untrusted database connection") {
		t.Fatalf("role functions must refuse other connections, got %v", err)
	}
}

// The role mirror makes a user's rows equal to the desired set, restricted to
// roles that exist, never touching role_workflow or role_member, and audits
// one row per change with the identity provider as actor role.
func TestPostgresStoreMirrorsRoleAssignmentsIntegration(t *testing.T) {
	db := platformDB(t)
	ctx := context.Background()
	const person = "55555555-5555-4555-8555-555555555555"
	if _, err := db.Exec(`
INSERT INTO core.users (id, email, display_name) VALUES ('` + person + `', 'lan@example.test', 'Lan');
INSERT INTO core.roles (name, description) VALUES ('role_ready', ''), ('role_gone', '') ON CONFLICT DO NOTHING;
INSERT INTO core.user_roles (user_id, role_name) VALUES
  ('` + person + `', 'role_gone'), ('` + person + `', 'role_member'), ('` + person + `', 'role_workflow');`); err != nil {
		t.Fatal(err)
	}
	if _, err := db.Exec(`SELECT core.mirror_user_roles($1, ARRAY['role_ready'])`, person); err == nil ||
		!strings.Contains(err.Error(), "untrusted database connection") {
		t.Fatalf("mirror_user_roles outside dxos_authz: %v", err)
	}
	asAuthz(t, db, func(store PostgresStore) {
		// Grant role_ready, revoke role_gone; role_member and role_workflow
		// stay, and an unknown role is ignored.
		if err := store.MirrorRoles(ctx, person, []string{"role_ready", "role_member", "role_unknown"}); err != nil {
			t.Fatal(err)
		}
		recorded, err := store.RecordedAssignments(ctx)
		if err != nil {
			t.Fatal(err)
		}
		if got := strings.Join(recorded["role_ready"], ","); got != person {
			t.Fatalf("role_ready = %q, want the user", got)
		}
		if _, kept := recorded["role_gone"]; kept {
			t.Fatalf("role_gone = %v, want it revoked", recorded["role_gone"])
		}
		// Running again changes nothing.
		if err := store.MirrorRoles(ctx, person, []string{"role_ready"}); err != nil {
			t.Fatal(err)
		}
		names, err := store.RoleNames(ctx)
		if err != nil {
			t.Fatal(err)
		}
		for _, name := range names {
			if name == "role_member" || name == "role_workflow" {
				t.Fatalf("RoleNames must exclude %s: %v", name, names)
			}
		}
	})
	var rows, actions string
	if err := db.QueryRow(`SELECT coalesce(string_agg(role_name, ',' ORDER BY role_name), '') FROM core.user_roles WHERE user_id = $1`, person).Scan(&rows); err != nil {
		t.Fatal(err)
	}
	if rows != "role_member,role_ready,role_workflow" {
		t.Fatalf("rows = %q, want role_member, role_workflow and role_ready (the two excluded roles stay)", rows)
	}
	if err := db.QueryRow(`SELECT string_agg(action || ':' || (payload ->> 'role') || ':' || (payload ->> 'source') || ':' || coalesce(acting_role, '-'), ',' ORDER BY seq)
		FROM core.audit_logs WHERE entity_id = $1`, person).Scan(&actions); err != nil {
		t.Fatalf("audit = %q (%v)", actions, err)
	}
	if actions != "MIRROR_GRANT:role_ready:keycloak:identity_provider,MIRROR_REVOKE:role_gone:keycloak:identity_provider" {
		t.Fatalf("audit = %q", actions)
	}
	var held int
	if err := db.QueryRow(`SELECT count(*) FROM core.user_roles ur JOIN core.users u ON u.id = ur.user_id
		WHERE ur.role_name = 'role_workflow' AND u.email LIKE '%@dxos.internal'`).Scan(&held); err != nil || held != 1 {
		t.Fatalf("the workflow account's role changed: %d (%v)", held, err)
	}
}

// Account status follows the identity provider, audited, and never touches the
// platform's own service accounts.
func TestPostgresStoreMirrorsAccountStatusIntegration(t *testing.T) {
	db := platformDB(t)
	ctx := context.Background()
	const person, service = "55555555-5555-4555-8555-555555555555", "22222222-2222-4222-8222-000000000005"
	if _, err := db.Exec(`INSERT INTO core.users (id, email, display_name) VALUES ('` + person + `', 'lan@example.test', 'Lan')
		ON CONFLICT DO NOTHING`); err != nil {
		t.Fatal(err)
	}
	if _, err := db.Exec(`SELECT core.mirror_account_status($1, false)`, person); err == nil ||
		!strings.Contains(err.Error(), "untrusted database connection") {
		t.Fatalf("mirror_account_status outside dxos_authz: %v", err)
	}
	asAuthz(t, db, func(store PostgresStore) {
		ids, err := store.UserIDs(ctx)
		if err != nil || len(ids) < 2 {
			t.Fatalf("user ids = %v %v", ids, err)
		}
		if changed, err := store.MirrorStatus(ctx, person, false); err != nil || !changed {
			t.Fatalf("disable: %v %v", changed, err)
		}
		if changed, err := store.MirrorStatus(ctx, person, false); err != nil || changed {
			t.Fatalf("disabling twice must not change: %v %v", changed, err)
		}
		// A disabled account is refused at its next request.
		if status, err := store.Mirror(ctx, auth.Principal{Subject: person, Email: "lan@example.test", Name: "Lan"}); err != nil || status != "DISABLED" {
			t.Fatalf("status after disable = %q %v", status, err)
		}
		if changed, err := store.MirrorStatus(ctx, person, true); err != nil || !changed {
			t.Fatalf("enable again: %v %v", changed, err)
		}
		// The workflow service account (03_app_registry.sql) is not in Keycloak.
		if changed, err := store.MirrorStatus(ctx, service, false); err != nil || changed {
			t.Fatalf("a platform service account changed: %v %v", changed, err)
		}
	})
	var actions string
	if err := db.QueryRow(`SELECT string_agg(action || ':' || acting_role, ',' ORDER BY seq) FROM core.audit_logs
		WHERE entity_type = 'core.users' AND entity_id = $1`, person).Scan(&actions); err != nil ||
		actions != "DISABLE_ACCOUNT:identity_provider,ENABLE_ACCOUNT:identity_provider" {
		t.Fatalf("audit = %q (%v)", actions, err)
	}
	var status string
	if err := db.QueryRow(`SELECT status FROM core.users WHERE id = $1`, service).Scan(&status); err != nil || status != "ACTIVE" {
		t.Fatalf("workflow service status = %q (%v)", status, err)
	}
}
