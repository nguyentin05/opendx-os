//go:build envtest && integration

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

package controller

import (
	"context"
	"database/sql"
	"net/http"
	"net/http/httptest"
	"path/filepath"
	"strings"
	"testing"
	"time"

	eventsv1 "k8s.io/api/events/v1"
	apierrors "k8s.io/apimachinery/pkg/api/errors"
	"k8s.io/apimachinery/pkg/api/meta"
	metav1 "k8s.io/apimachinery/pkg/apis/meta/v1"
	ctrl "sigs.k8s.io/controller-runtime"
	"sigs.k8s.io/controller-runtime/pkg/client"
	"sigs.k8s.io/controller-runtime/pkg/config"
	metricsserver "sigs.k8s.io/controller-runtime/pkg/metrics/server"

	dxosv1alpha1 "github.com/opendx-os/opendx-os/operator/api/v1alpha1"
	"github.com/opendx-os/opendx-os/operator/internal/apply"
	"github.com/opendx-os/opendx-os/operator/internal/crdconv"
	"github.com/opendx-os/opendx-os/operator/internal/testutil"
	"github.com/opendx-os/opendx-os/operator/internal/workflows"
)

func waitFor(t *testing.T, what string, cond func() bool) {
	t.Helper()
	deadline := time.Now().Add(30 * time.Second)
	for time.Now().Before(deadline) {
		if cond() {
			return
		}
		time.Sleep(100 * time.Millisecond)
	}
	t.Fatalf("timed out waiting for %s", what)
}

func condition(app *dxosv1alpha1.DXApplication, condType string) *metav1.Condition {
	return meta.FindStatusCondition(app.Status.Conditions, condType)
}

func observed(app *dxosv1alpha1.DXApplication, condType string, status metav1.ConditionStatus) bool {
	c := condition(app, condType)
	return c != nil && c.Status == status && app.Status.ObservedGeneration == app.Generation
}

func count(t *testing.T, db *sql.DB, query string, args ...any) int {
	t.Helper()
	var n int
	if err := db.QueryRow(query, args...).Scan(&n); err != nil {
		t.Fatal(err)
	}
	return n
}

func appRow(t *testing.T, db *sql.DB, app string) (version, status string) {
	t.Helper()
	if err := db.QueryRow(`SELECT version, status FROM core.apps WHERE app_id = $1`, app).Scan(&version, &status); err != nil && err != sql.ErrNoRows {
		t.Fatal(err)
	}
	return version, status
}

func TestReconcileLifecycle(t *testing.T) {
	db := testutil.NewDatabase(t)
	hasura := testutil.NewFakeHasura()
	srv := httptest.NewServer(hasura)
	defer srv.Close()

	mgr, err := ctrl.NewManager(testCfg, ctrl.Options{
		Scheme:                 testScheme,
		Metrics:                metricsserver.Options{BindAddress: "0"},
		HealthProbeBindAddress: "0",
	})
	if err != nil {
		t.Fatal(err)
	}
	engine := testutil.NewFakeKestra("admin@dxos.local", "secret")
	engineSrv := httptest.NewServer(engine)
	defer engineSrv.Close()
	kestra, err := workflows.NewKestra(engineSrv.URL, "admin@dxos.local", "secret", engineSrv.Client())
	if err != nil {
		t.Fatal(err)
	}
	applier := apply.NewRunner(db, apply.Config{HasuraURL: srv.URL}, srv.Client())
	applier.DeployWorkflowsTo(kestra)
	rec := &DXApplicationReconciler{
		Client:  mgr.GetClient(),
		Scheme:  mgr.GetScheme(),
		Applier: applier,
		// Short period so the test observes drift repair and the absence of churn.
		RequeueInterval: 300 * time.Millisecond,
		EventRecorder:   mgr.GetEventRecorder("dxos-controller"),
	}
	if err := rec.SetupWithManager(mgr); err != nil {
		t.Fatal(err)
	}
	ctx, cancel := context.WithCancel(context.Background())
	done := make(chan struct{})
	go func() {
		defer close(done)
		if err := mgr.Start(ctx); err != nil {
			t.Error(err)
		}
	}()
	t.Cleanup(func() { cancel(); <-done })

	k8s := testClient
	get := func(name string) *dxosv1alpha1.DXApplication {
		var app dxosv1alpha1.DXApplication
		if err := k8s.Get(ctx, client.ObjectKey{Name: name}, &app); err != nil {
			t.Fatal(err)
		}
		return &app
	}
	const insertPerm = "insert:domain.procurement_requests:role_procurement_requester"

	// 1. Create: Ready, registered with its roles and capabilities, grants created.
	cr, err := crdconv.FromPackage(filepath.Join("..", "..", "..", "apps", "procurement"))
	if err != nil {
		t.Fatal(err)
	}
	if err := k8s.Create(ctx, cr); err != nil {
		t.Fatal(err)
	}
	waitFor(t, "Ready after create", func() bool { return observed(get(cr.Name), dxosv1alpha1.ConditionReady, metav1.ConditionTrue) })
	if v, st := appRow(t, db, "procurement"); v != "0.3.0" || st != "Ready" {
		t.Fatalf("core.apps = %s %s, want 0.3.0 Ready", v, st)
	}
	waitFor(t, "Applied event", func() bool {
		var list eventsv1.EventList
		if err := k8s.List(ctx, &list); err != nil {
			t.Fatal(err)
		}
		for _, e := range list.Items {
			if e.Regarding.UID == get(cr.Name).UID && e.Reason == EventApplied {
				return true
			}
		}
		return false
	})
	if n := count(t, db, `SELECT count(*) FROM core.roles WHERE app_id = 'procurement'`); n != 3 {
		t.Fatalf("roles = %d, want 3", n)
	}
	if n := count(t, db, `SELECT count(*) FROM core.app_capabilities WHERE app_id = 'procurement'`); n != 3 {
		t.Fatalf("capabilities = %d, want 3", n)
	}
	// The flow the resource carries inline is deployed and recorded as the
	// route of the application's events; a flow deleted in the engine comes back.
	const flow = "dxos.apps.procurement/procurement_approval_flow"
	if _, ok := engine.Source(flow); !ok || count(t, db, `SELECT count(*) FROM core.app_workflows WHERE app_id = 'procurement'`) != 1 {
		t.Fatal("the application's workflow must be deployed and recorded")
	}
	engine.Remove(flow)
	waitFor(t, "workflow redeployed", func() bool { _, ok := engine.Source(flow); return ok })
	if !hasura.Has(insertPerm) {
		t.Fatal("Hasura permission not created")
	}
	if got := get(cr.Name); got.Status.ActiveVersion != "0.3.0" {
		t.Fatalf("status.activeVersion = %q", got.Status.ActiveVersion)
	}

	// 1a. In sync: several requeues later no metadata was rewritten.
	writes := hasura.Writes()
	time.Sleep(1200 * time.Millisecond)
	if after := hasura.Writes(); after != writes {
		t.Fatalf("in-sync requeues rewrote Hasura metadata: %d -> %d writes", writes, after)
	}

	// 1b. Manual drift: a permission removed out of band is restored by requeue.
	hasura.Drop(insertPerm)
	waitFor(t, "drift repaired", func() bool { return hasura.Has(insertPerm) })

	// 1c. A table grant revoked by hand is restored by requeue.
	const hasuraInsert = `SELECT count(*) FROM information_schema.role_table_grants
	  WHERE table_schema = 'domain' AND table_name = 'procurement_requests' AND grantee = 'dxos_hasura' AND privilege_type = $1`
	if _, err := db.Exec(`REVOKE INSERT ON domain.procurement_requests FROM dxos_hasura`); err != nil {
		t.Fatal(err)
	}
	waitFor(t, "grant restored", func() bool { return count(t, db, hasuraInsert, "INSERT") == 1 })

	// 1d. A permission and a grant the plan does not declare are removed.
	const extraDelete = "delete:domain.procurement_requests:role_procurement_requester"
	resp, err := http.Post(srv.URL, "application/json", strings.NewReader(`{"type":"pg_create_delete_permission","args":{"source":"default",
	  "table":{"schema":"domain","name":"procurement_requests"},"role":"role_procurement_requester","permission":{"filter":{}}}}`))
	if err != nil {
		t.Fatal(err)
	}
	_ = resp.Body.Close()
	if _, err := db.Exec(`GRANT DELETE ON domain.procurement_requests TO dxos_hasura`); err != nil {
		t.Fatal(err)
	}
	waitFor(t, "undeclared permission and grant removed", func() bool {
		return !hasura.Has(extraDelete) && count(t, db, hasuraInsert, "DELETE") == 0
	})
	waitFor(t, "DriftRepaired event", func() bool {
		var list eventsv1.EventList
		if err := k8s.List(ctx, &list); err != nil {
			t.Fatal(err)
		}
		for _, e := range list.Items {
			// Repeated repairs form one event series, which keeps the first
			// repair's note; the log names every repair.
			if e.Reason == EventDriftRepaired && strings.HasPrefix(e.Note, "repaired drift at version 0.3.0: ") {
				return true
			}
		}
		return false
	})

	// 2. Breaking schema change: blocked, previous version keeps serving.
	latest := get(cr.Name)
	latest.Spec.Version = "0.4.0"
	latest.Spec.Tables[0].Columns[0].Nullable = !latest.Spec.Tables[0].Columns[0].Nullable
	if err := k8s.Update(ctx, latest); err != nil {
		t.Fatal(err)
	}
	waitFor(t, "SchemaInSync=False", func() bool {
		return observed(get(cr.Name), dxosv1alpha1.ConditionSchemaInSync, metav1.ConditionFalse)
	})
	got := get(cr.Name)
	if c := condition(got, dxosv1alpha1.ConditionReady); c == nil || c.Status != metav1.ConditionFalse {
		t.Fatalf("Ready should be False while blocked: %+v", c)
	}
	if c := condition(got, dxosv1alpha1.ConditionSchemaInSync); c.Reason != ReasonSchemaBlocked || !strings.Contains(c.Message, "vendor_name") {
		t.Fatalf("SchemaInSync condition = %+v", c)
	}
	if v, st := appRow(t, db, "procurement"); v != "0.3.0" || st != "Ready" {
		t.Fatalf("prior version not preserved: %s %s", v, st)
	}

	// Revert: Ready again.
	latest = get(cr.Name)
	latest.Spec.Version = "0.3.0"
	latest.Spec.Tables[0].Columns[0].Nullable = !latest.Spec.Tables[0].Columns[0].Nullable
	if err := k8s.Update(ctx, latest); err != nil {
		t.Fatal(err)
	}
	waitFor(t, "Ready after revert", func() bool { return observed(get(cr.Name), dxosv1alpha1.ConditionReady, metav1.ConditionTrue) })

	// 3. Invalid spec on another resource: reported, zero side effects.
	bad, err := crdconv.FromPackage(filepath.Join("..", "..", "..", "apps", "process-fixture"))
	if err != nil {
		t.Fatal(err)
	}
	bad.Spec.Capabilities = []string{"cap-ai"}
	if err := k8s.Create(ctx, bad); err != nil {
		t.Fatal(err)
	}
	waitFor(t, "Valid=False", func() bool { return observed(get(bad.Name), dxosv1alpha1.ConditionValid, metav1.ConditionFalse) })
	if n := count(t, db, `SELECT count(*) FROM core.apps WHERE app_id <> 'procurement'`); n != 0 {
		t.Fatalf("invalid resource must not be registered; rows = %d", n)
	}

	// 4. Registry conflict: the resource becomes valid but needs a disabled
	// capability; it installs once the capability is enabled.
	latestBad := get(bad.Name)
	latestBad.Spec.Capabilities = []string{"cap-process", "cap-work", "cap-data"}
	if _, err := db.Exec(`UPDATE core.capabilities SET enabled = false WHERE cap_id = 'cap-data'`); err != nil {
		t.Fatal(err)
	}
	if err := k8s.Update(ctx, latestBad); err != nil {
		t.Fatal(err)
	}
	waitFor(t, "RegistryConflict", func() bool {
		c := condition(get(bad.Name), dxosv1alpha1.ConditionValid)
		return c != nil && c.Reason == ReasonRegistryConflict && strings.Contains(c.Message, "cap-data is not enabled")
	})
	if _, err := db.Exec(`UPDATE core.capabilities SET enabled = true WHERE cap_id = 'cap-data'`); err != nil {
		t.Fatal(err)
	}
	waitFor(t, "Ready after enabling cap-data", func() bool { return observed(get(bad.Name), dxosv1alpha1.ConditionReady, metav1.ConditionTrue) })
	if err := k8s.Delete(ctx, get(bad.Name)); err != nil {
		t.Fatal(err)
	}
	waitFor(t, "second resource deleted", func() bool {
		return apierrors.IsNotFound(k8s.Get(ctx, client.ObjectKey{Name: bad.Name}, &dxosv1alpha1.DXApplication{}))
	})

	// 5. Delete: grants revoked, core.apps marked Removed, data and roles retained.
	if err := k8s.Delete(ctx, get(cr.Name)); err != nil {
		t.Fatal(err)
	}
	waitFor(t, "resource deleted", func() bool {
		return apierrors.IsNotFound(k8s.Get(ctx, client.ObjectKey{Name: cr.Name}, &dxosv1alpha1.DXApplication{}))
	})
	if _, st := appRow(t, db, "procurement"); st != "Removed" {
		t.Fatalf("core.apps status after delete = %s, want Removed", st)
	}
	if hasura.Has(insertPerm) {
		t.Fatal("Hasura permission must be revoked on delete")
	}
	if _, ok := engine.Source(flow); ok || count(t, db, `SELECT count(*) FROM core.app_workflows`) != 0 {
		t.Fatal("the workflow and its route must be removed on delete")
	}
	if n := count(t, db, `SELECT count(*) FROM information_schema.tables WHERE table_schema = 'domain' AND table_name = 'procurement_requests'`); n != 1 {
		t.Fatal("domain table must be retained after delete")
	}
	if n := count(t, db, `SELECT count(*) FROM core.roles WHERE app_id = 'procurement'`); n != 3 {
		t.Fatal("roles must be retained after delete")
	}
}

// TestReconcileScheduling covers the API-level interval validation (the CEL rule
// is enforced by the API server installing this CRD) and that spec.suspend
// pauses drift repair until the resource is unsuspended.
func TestReconcileScheduling(t *testing.T) {
	skipNameValidation := true
	db := testutil.NewDatabase(t)
	hasura := testutil.NewFakeHasura()
	srv := httptest.NewServer(hasura)
	defer srv.Close()

	mgr, err := ctrl.NewManager(testCfg, ctrl.Options{
		Scheme:                 testScheme,
		Metrics:                metricsserver.Options{BindAddress: "0"},
		HealthProbeBindAddress: "0",
		// A second manager in this package (see TestReconcileLifecycle).
		Controller: config.Controller{SkipNameValidation: &skipNameValidation},
	})
	if err != nil {
		t.Fatal(err)
	}
	// No workflow engine: SyncWorkflows is a no-op without one.
	applier := apply.NewRunner(db, apply.Config{HasuraURL: srv.URL}, srv.Client())
	rec := &DXApplicationReconciler{
		Client:  mgr.GetClient(),
		Scheme:  mgr.GetScheme(),
		Applier: applier,
		// Short period so the test observes drift repair and the absence of churn.
		RequeueInterval: 300 * time.Millisecond,
	}
	if err := rec.SetupWithManager(mgr); err != nil {
		t.Fatal(err)
	}
	ctx, cancel := context.WithCancel(context.Background())
	done := make(chan struct{})
	go func() {
		defer close(done)
		if err := mgr.Start(ctx); err != nil {
			t.Error(err)
		}
	}()
	t.Cleanup(func() { cancel(); <-done })

	k8s := testClient
	get := func(name string) *dxosv1alpha1.DXApplication {
		var app dxosv1alpha1.DXApplication
		if err := k8s.Get(ctx, client.ObjectKey{Name: name}, &app); err != nil {
			t.Fatal(err)
		}
		return &app
	}
	const insertPerm = "insert:domain.procurement_requests:role_procurement_requester"

	cr, err := crdconv.FromPackage(filepath.Join("..", "..", "..", "apps", "procurement"))
	if err != nil {
		t.Fatal(err)
	}

	// A zero interval is rejected by the API server before the controller sees it.
	invalid := cr.DeepCopy()
	invalid.Spec.Interval = &metav1.Duration{}
	if err := k8s.Create(ctx, invalid); !apierrors.IsInvalid(err) {
		t.Fatalf("interval 0s must be rejected, got %v", err)
	}

	// A valid interval is accepted and does not stop the application becoming Ready.
	cr.Spec.Interval = &metav1.Duration{Duration: time.Hour}
	if err := k8s.Create(ctx, cr); err != nil {
		t.Fatal(err)
	}
	waitFor(t, "Ready with spec.interval set", func() bool { return observed(get(cr.Name), dxosv1alpha1.ConditionReady, metav1.ConditionTrue) })

	// Suspend pauses drift repair: the permission stays gone while suspended.
	latest := get(cr.Name)
	latest.Spec.Suspend = true
	if err := k8s.Update(ctx, latest); err != nil {
		t.Fatal(err)
	}
	// Wait until the controller has observed the pause; otherwise a reconcile
	// started before the update can still repair the permission below.
	waitFor(t, "suspend observed", func() bool {
		app := get(cr.Name)
		return app.Spec.Suspend && app.Status.ObservedGeneration == app.Generation
	})
	hasura.Drop(insertPerm)
	// Longer than several default requeues; a suspended resource must not act.
	time.Sleep(1400 * time.Millisecond)
	if hasura.Has(insertPerm) {
		t.Fatal("suspended resource repaired drift")
	}
	// Unsuspend: the next reconciliation repairs the drift.
	latest = get(cr.Name)
	latest.Spec.Suspend = false
	if err := k8s.Update(ctx, latest); err != nil {
		t.Fatal(err)
	}
	waitFor(t, "drift repaired after unsuspend", func() bool { return hasura.Has(insertPerm) })
}
