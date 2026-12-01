//go:build integration

// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 DX-OS Open-Core Contributors
package apply

import (
	"context"
	"strings"
	"testing"

	"github.com/opendx-os/opendx-os/operator/internal/manifest"
	"github.com/opendx-os/opendx-os/operator/internal/planner"
	"github.com/opendx-os/opendx-os/operator/internal/testutil"
)

func knowledgeApp(t *testing.T) manifest.DXApplication {
	t.Helper()
	a := parseApp(t, "personal-library")
	a.Metadata.Name = "procurement"
	a.Metadata.DisplayName = "Procurement"
	a.Spec.Roles = []manifest.RoleDef{{Name: "role_procurement_manager"}, {Name: "role_procurement_reader"}}
	a.Spec.SharedAccess = nil
	a.Spec.Knowledge = &manifest.KnowledgeDef{Version: 1, Application: &manifest.ApplicationKnowledgeDef{
		AllowedRoles: []string{"role_procurement_reader"},
		ManageRoles:  []string{"role_procurement_manager"},
	}}
	return a
}

func TestRuntimeKnowledgeReconcileWithoutDispatcher(t *testing.T) {
	db := testutil.NewDatabase(t)
	ctx := context.Background()
	runner := NewRunner(db, Config{}, nil)
	app := knowledgeApp(t)
	for _, capability := range []string{"cap-process", "cap-ai"} {
		if _, err := db.Exec(`INSERT INTO core.capabilities(cap_id,display_name,category_hpdi,base_route,enabled) VALUES($1,$1,'I','/api',true) ON CONFLICT(cap_id) DO UPDATE SET enabled=true`, capability); err != nil {
			t.Fatal(err)
		}
	}
	run := func(app manifest.DXApplication) {
		t.Helper()
		live, err := runner.ReadManagedState(ctx)
		if err != nil {
			t.Fatal(err)
		}
		plan, err := planner.BuildPlan([]manifest.DXApplication{app}, live)
		if err != nil {
			t.Fatal(err)
		}
		if err = runner.Run(ctx, plan, []string{app.Metadata.Name}); err != nil {
			t.Fatal(err)
		}
	}
	generation := func() int64 {
		t.Helper()
		var value int64
		if err := db.QueryRow(`SELECT publication_generation FROM core.apps WHERE app_id=$1`, app.Metadata.Name).Scan(&value); err != nil {
			t.Fatal(err)
		}
		return value
	}

	run(app)
	if got := generation(); got != 1 {
		t.Fatalf("new application policy generation = %d, want 1", got)
	}
	run(app)
	if got := generation(); got != 1 {
		t.Fatalf("identical policy generation = %d, want 1", got)
	}

	app.Spec.Knowledge.Application.AllowedRoles = []string{"role_procurement_manager"}
	run(app)
	if got := generation(); got != 2 {
		t.Fatalf("effective policy change generation = %d, want 2", got)
	}
	app.Spec.Knowledge.Application.AllowedRoles = []string{"role_procurement_reader"}
	run(app)
	if got := generation(); got != 3 {
		t.Fatalf("A to B to A generation = %d, want 3", got)
	}

	live, err := runner.ReadManagedState(ctx)
	if err != nil {
		t.Fatal(err)
	}
	remove, err := planner.BuildRemovePlan(app.Metadata.Name, live)
	if err != nil {
		t.Fatal(err)
	}
	if err = runner.Run(ctx, remove, nil); err != nil {
		t.Fatal(err)
	}
	if got := generation(); got != 4 {
		t.Fatalf("removal generation = %d, want 4", got)
	}
	run(app)
	if got := generation(); got != 5 {
		t.Fatalf("reintroduction generation = %d, want 5", got)
	}
	var legacyEvents int
	if err := db.QueryRow(`SELECT count(*) FROM core.outbox_events
		WHERE event_type='knowledge.publication' AND app_id=$1`, app.Metadata.Name).Scan(&legacyEvents); err != nil || legacyEvents != 0 {
		t.Fatalf("runtime policy published %d package events: %v", legacyEvents, err)
	}
}

func TestRuntimeKnowledgeFailedApplyKeepsLivePolicy(t *testing.T) {
	db := testutil.NewDatabase(t)
	ctx := context.Background()
	runner := NewRunner(db, Config{}, nil)
	app := knowledgeApp(t)
	for _, capability := range []string{"cap-process", "cap-ai"} {
		if _, err := db.Exec(`INSERT INTO core.capabilities(cap_id,display_name,category_hpdi,base_route,enabled) VALUES($1,$1,'I','/api',true) ON CONFLICT(cap_id) DO UPDATE SET enabled=true`, capability); err != nil {
			t.Fatal(err)
		}
	}
	plan, err := planner.BuildPlan([]manifest.DXApplication{app}, planner.ManagedState{})
	if err != nil {
		t.Fatal(err)
	}
	if err = runner.Run(ctx, plan, []string{app.Metadata.Name}); err != nil {
		t.Fatal(err)
	}

	app.Spec.Knowledge.Application.AllowedRoles = []string{"role_procurement_manager"}
	app.Spec.Roles = append(app.Spec.Roles, manifest.RoleDef{Name: "role_owned_elsewhere"})
	if _, err = db.Exec(`
		INSERT INTO core.apps(app_id,display_name,version,status,spec) VALUES('other','Other','1','Ready','{}');
		INSERT INTO core.roles(name,app_id) VALUES('role_owned_elsewhere','other')`); err != nil {
		t.Fatal(err)
	}
	live, err := runner.ReadManagedState(ctx)
	if err != nil {
		t.Fatal(err)
	}
	plan, err = planner.BuildPlan([]manifest.DXApplication{app}, live)
	if err != nil {
		t.Fatal(err)
	}
	if err = runner.Run(ctx, plan, []string{app.Metadata.Name}); err == nil || !strings.Contains(err.Error(), "belongs to") {
		t.Fatalf("expected registry refusal, got %v", err)
	}
	var generation int64
	var raw []byte
	if err = db.QueryRow(`SELECT publication_generation,spec FROM core.apps WHERE app_id=$1`, app.Metadata.Name).Scan(&generation, &raw); err != nil {
		t.Fatal(err)
	}
	stored, err := manifest.DecodeStoredSpec(raw)
	if err != nil {
		t.Fatal(err)
	}
	if generation != 1 || stored.Knowledge == nil || stored.Knowledge.Application == nil || stored.Knowledge.Application.AllowedRoles[0] != "role_procurement_reader" {
		t.Fatalf("failed apply replaced live policy: generation=%d spec=%s", generation, raw)
	}
}
