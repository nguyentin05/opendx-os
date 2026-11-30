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

package apply

import (
	"context"
	"net/http/httptest"
	"strings"
	"testing"

	"github.com/opendx-os/opendx-os/operator/internal/manifest"
	"github.com/opendx-os/opendx-os/operator/internal/planner"
	"github.com/opendx-os/opendx-os/operator/internal/testutil"
)

// Drift repair compares the grants on application tables with the plan in
// both directions: a declared grant revoked by hand comes back, and a grant
// the plan does not declare is revoked. Grants on shared tables are left alone.
func TestDriftRepairsTableGrantsInBothDirections(t *testing.T) {
	ctx := context.Background()
	db := testutil.NewDatabase(t)
	hasura := testutil.NewFakeHasura()
	srv := httptest.NewServer(hasura)
	defer srv.Close()
	runner := NewRunner(db, Config{HasuraURL: srv.URL}, srv.Client())
	app := parseApp(t, "procurement")
	plan, err := planner.BuildPlan([]manifest.DXApplication{app}, planner.ManagedState{})
	if err != nil {
		t.Fatal(err)
	}
	if err := runner.Run(ctx, plan, []string{"procurement"}); err != nil {
		t.Fatal(err)
	}
	// Repairs plan against the installed set, as the controller does.
	live, err := runner.ReadManagedState(ctx)
	if err != nil {
		t.Fatal(err)
	}
	if plan, err = planner.BuildApplyPlan(app, live); err != nil {
		t.Fatal(err)
	}
	assertDrift := func(want ...string) {
		t.Helper()
		got, err := runner.Drift(ctx, plan)
		if err != nil {
			t.Fatal(err)
		}
		if strings.Join(got, "\n") != strings.Join(want, "\n") {
			t.Fatalf("drift =\n%s\nwant\n%s", strings.Join(got, "\n"), strings.Join(want, "\n"))
		}
	}
	exec := func(stmt string) {
		t.Helper()
		if _, err := db.Exec(stmt); err != nil {
			t.Fatal(err)
		}
	}
	privileges := func(role string) string {
		t.Helper()
		got := textList(t, db, `SELECT privilege_type FROM information_schema.role_table_grants
		  WHERE table_schema = 'domain' AND table_name = 'procurement_requests' AND grantee = '`+role+`' ORDER BY 1`)
		return strings.Join(got, ",")
	}
	assertDrift()

	// A declared grant revoked by hand is restored.
	exec(`REVOKE INSERT ON domain.procurement_requests FROM dxos_hasura`)
	assertDrift("grant INSERT on domain.procurement_requests to dxos_hasura is missing")
	if err := runner.Run(ctx, plan, nil); err != nil {
		t.Fatal(err)
	}
	if got := privileges("dxos_hasura"); got != "INSERT,SELECT,UPDATE" {
		t.Fatalf("dxos_hasura privileges = %s, want INSERT,SELECT,UPDATE", got)
	}
	assertDrift()

	// Grants the plan does not declare are revoked: an undeclared privilege
	// kind, a column privilege, PUBLIC, a role the plan does not know and a
	// grant option. A grant on a shared table is not the application's.
	exec(`GRANT DELETE ON domain.procurement_requests TO dxos_hasura;
	      GRANT UPDATE (rejection_reason) ON domain.procurement_requests TO dxos_reader;
	      GRANT SELECT ON domain.procurement_requests TO PUBLIC;
	      GRANT SELECT ON domain.procurement_items TO dxos_authz;
	      GRANT INSERT ON domain.procurement_requests TO dxos_process WITH GRANT OPTION;
	      GRANT SELECT ON core.users TO dxos_authz`)
	assertDrift(
		"excess grant DELETE on domain.procurement_requests to dxos_hasura",
		"excess grant SELECT on domain.procurement_items to dxos_authz",
		"excess grant SELECT on domain.procurement_requests to PUBLIC",
		"excess grant UPDATE (rejection_reason) on domain.procurement_requests to dxos_reader",
		"excess grant option for INSERT on domain.procurement_requests to dxos_process",
	)
	if err := runner.Run(ctx, plan, nil); err != nil {
		t.Fatal(err)
	}
	assertDrift()
	if got := privileges("dxos_hasura"); got != "INSERT,SELECT,UPDATE" {
		t.Fatalf("dxos_hasura privileges = %s, want INSERT,SELECT,UPDATE", got)
	}
	if got := privileges("dxos_process"); got != "INSERT,SELECT,UPDATE" {
		t.Fatalf("dxos_process privileges = %s, want INSERT,SELECT,UPDATE", got)
	}
	if got := textList(t, db, `SELECT has_column_privilege('dxos_reader', 'domain.procurement_requests', 'rejection_reason', 'UPDATE')::text`); got[0] != "false" {
		t.Fatal("column privilege must be revoked")
	}
	if got := textList(t, db, `SELECT has_table_privilege('dxos_process', 'domain.procurement_requests', 'INSERT WITH GRANT OPTION')::text`); got[0] != "false" {
		t.Fatal("grant option must be revoked")
	}
	if got := textList(t, db, `SELECT has_table_privilege('dxos_authz', 'core.users', 'SELECT')::text`); got[0] != "true" {
		t.Fatal("a grant on a shared table must be left alone")
	}
}
