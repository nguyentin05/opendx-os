// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 DX-OS Open-Core Contributors
package planner

import (
	"encoding/json"
	"slices"
	"strings"
	"testing"

	"github.com/opendx-os/opendx-os/operator/internal/manifest"
)

func TestPrivateHasuraLiveGuards(t *testing.T) {
	a := &manifest.DXApplication{Metadata: manifest.AppMetadata{Name: "library"}, Spec: manifest.AppSpec{Knowledge: &manifest.KnowledgeDef{Version: 1, PersonalLibrary: &manifest.PersonalLibraryDef{Enabled: true, AllowedRoles: []string{"role_library_user"}}}}}
	raw, _ := json.Marshal(sharedFilter(a, "core.files", "role_library_user"))
	s := string(raw)
	for _, required := range []string{"read_policy", "OWNER_ONLY", "APP_ATTACHMENT", "ACTIVE", "Ready", "user_roles", "role_library_user", "X-Hasura-User-Id"} {
		if !strings.Contains(s, required) {
			t.Fatalf("private metadata lacks %s: %s", required, s)
		}
	}
}

// An application without a personal library still checks current authority on
// every permission, so it needs the same tracking and column grants; only the
// private-file path adds core.apps and core.capabilities.
func TestAuthorityPredicateWithoutPersonalLibrary(t *testing.T) {
	app := loadApp(t, "timesheet")
	if app.Spec.Knowledge != nil {
		t.Fatal("fixture must have no knowledge policy")
	}
	if slices.Contains(SharedTablesRead(app), "core.files") {
		t.Fatal("fixture must not share core.files")
	}

	ddl, err := GenerateDDL(app)
	if err != nil {
		t.Fatal(err)
	}
	for _, grant := range []string{
		"GRANT SELECT (id, status) ON core.users TO dxos_hasura;",
		"GRANT SELECT (user_id, role_name) ON core.user_roles TO dxos_hasura;",
	} {
		if !strings.Contains(ddl, grant) {
			t.Errorf("DDL missing %q", grant)
		}
	}
	if strings.Contains(ddl, "ON core.apps TO dxos_hasura") || strings.Contains(ddl, "ON core.capabilities TO dxos_hasura") {
		t.Error("core.apps and core.capabilities belong to the private-file path only")
	}

	ops, err := GenerateHasuraOperations(app)
	if err != nil {
		t.Fatal(err)
	}
	tracked := map[string]bool{}
	selects := 0
	for _, op := range ops {
		args := op.Args.(map[string]any)
		ref := args["table"].(TableRef)
		if op.Type == "pg_track_table" {
			tracked[ref.Schema+"."+ref.Name] = true
		}
		if op.Type != "pg_create_select_permission" {
			continue
		}
		selects++
		filter, _ := args["permission"].(map[string]any)["filter"].(map[string]any)
		raw, _ := json.Marshal(filter)
		for _, required := range []string{`"_exists"`, `"user_roles"`, `"role_name"`, `"users"`, `"ACTIVE"`} {
			if !strings.Contains(string(raw), required) {
				t.Errorf("select permission for %s on %s.%s lacks %s: %s", args["role"], ref.Schema, ref.Name, required, raw)
			}
		}
	}
	if selects == 0 {
		t.Fatal("the fixture generates no select permissions")
	}
	for _, table := range []string{"core.users", "core.user_roles"} {
		if !tracked[table] {
			t.Errorf("table %s is not tracked", table)
		}
	}
	for _, table := range []string{"core.apps", "core.capabilities"} {
		if tracked[table] {
			t.Errorf("table %s belongs to the private-file path only", table)
		}
	}
}
