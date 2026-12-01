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

func TestMetadataDrift(t *testing.T) {
	ctx := context.Background()
	hasura := testutil.NewFakeHasura()
	srv := httptest.NewServer(hasura)
	defer srv.Close()
	runner := NewRunner(nil, Config{HasuraURL: srv.URL}, srv.Client())
	plan := loadTestPlan(t)

	drift, err := runner.MetadataDrift(ctx, plan)
	if err != nil {
		t.Fatal(err)
	}
	if len(drift) == 0 {
		t.Fatal("empty Hasura must report the whole plan as drift")
	}

	if err := runner.Run(ctx, plan, nil); err != nil {
		t.Fatalf("apply: %v", err)
	}
	if drift, err = runner.MetadataDrift(ctx, plan); err != nil || len(drift) != 0 {
		t.Fatalf("after apply drift = %v (err=%v), want none", drift, err)
	}

	insert := testutil.PermKey("insert", "domain", "procurement_requests", "role_procurement_requester")
	hasura.Drop(insert)
	drift, err = runner.MetadataDrift(ctx, plan)
	if err != nil {
		t.Fatal(err)
	}
	if len(drift) != 1 || !strings.Contains(drift[0], "insert permission for role_procurement_requester on domain.procurement_requests is missing") {
		t.Fatalf("drift = %v", drift)
	}

	// A changed column allowlist is drift even when the permission exists.
	app := plan.Apps[0]
	app.Spec.Tables[0].Access.Insert = append([]manifest.AccessRule(nil), app.Spec.Tables[0].Access.Insert...)
	app.Spec.Tables[0].Access.Insert[0].Columns = app.Spec.Tables[0].Access.Insert[0].Columns[:len(app.Spec.Tables[0].Access.Insert[0].Columns)-1]
	narrowed, err := planner.BuildPlan([]manifest.DXApplication{app}, planner.ManagedState{})
	if err != nil {
		t.Fatal(err)
	}
	if err := runner.Run(ctx, plan, nil); err != nil {
		t.Fatal(err)
	}
	drift, err = runner.MetadataDrift(ctx, narrowed)
	if err != nil {
		t.Fatal(err)
	}
	if len(drift) != 1 || !strings.Contains(drift[0], "insert permission for role_procurement_requester on domain.procurement_requests differs") {
		t.Fatalf("drift = %v", drift)
	}

	// A permission the plan does not declare on one of its tables is drift,
	// for an undeclared kind and for an undeclared role, and Run drops it.
	if err := runner.Run(ctx, plan, nil); err != nil {
		t.Fatal(err)
	}
	extraKind := testutil.PermKey("delete", "domain", "procurement_requests", "role_procurement_requester")
	extraRole := testutil.PermKey("select", "domain", "procurement_requests", "role_unknown")
	for _, op := range []planner.HasuraMetadataPayload{
		{Type: "pg_create_delete_permission", Args: map[string]any{"source": "default", "table": planner.TableRef{Schema: "domain", Name: "procurement_requests"}, "role": "role_procurement_requester", "permission": map[string]any{"filter": map[string]any{}}}},
		{Type: "pg_create_select_permission", Args: map[string]any{"source": "default", "table": planner.TableRef{Schema: "domain", Name: "procurement_requests"}, "role": "role_unknown", "permission": map[string]any{"columns": []string{"id"}, "filter": map[string]any{}}}},
	} {
		if err := runner.callHasuraIdempotent(ctx, op, false); err != nil {
			t.Fatal(err)
		}
	}
	drift, err = runner.MetadataDrift(ctx, plan)
	if err != nil {
		t.Fatal(err)
	}
	wantExcess := []string{
		"excess delete permission for role_procurement_requester on domain.procurement_requests",
		"excess select permission for role_unknown on domain.procurement_requests",
	}
	if strings.Join(drift, "\n") != strings.Join(wantExcess, "\n") {
		t.Fatalf("drift = %v, want %v", drift, wantExcess)
	}
	if err := runner.Run(ctx, plan, nil); err != nil {
		t.Fatal(err)
	}
	if hasura.Has(extraKind) || hasura.Has(extraRole) {
		t.Fatal("Run must drop permissions the plan does not declare")
	}
	if drift, err = runner.MetadataDrift(ctx, plan); err != nil || len(drift) != 0 {
		t.Fatalf("after repair drift = %v (err=%v), want none", drift, err)
	}

	// A permission the plan drops but Hasura still has is drift.
	removal, err := planner.BuildPlan(nil, planner.ManagedState{ActiveApps: plan.Apps})
	if err != nil {
		t.Fatal(err)
	}
	drift, err = runner.MetadataDrift(ctx, removal)
	if err != nil {
		t.Fatal(err)
	}
	if len(drift) == 0 || !strings.HasPrefix(drift[0], "excess ") {
		t.Fatalf("drift = %v, want excess permissions", drift)
	}
}

func TestMetadataDriftWithoutHasura(t *testing.T) {
	runner := NewRunner(nil, Config{}, nil)
	drift, err := runner.MetadataDrift(context.Background(), loadTestPlan(t))
	if err != nil || drift != nil {
		t.Fatalf("drift = %v err = %v, want none", drift, err)
	}
}

func TestNormalizePermissionIgnoresDefaultsAndColumnOrder(t *testing.T) {
	a, _ := normalizePermission(map[string]any{"columns": []string{"b", "a"}, "filter": map[string]any{"x": 1}, "allow_aggregations": false})
	b, _ := normalizePermission(map[string]any{"columns": []any{"a", "b"}, "filter": map[string]any{"x": 1}, "check": map[string]any{}})
	if a != b {
		t.Fatalf("%s != %s", a, b)
	}
}
