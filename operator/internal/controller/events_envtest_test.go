//go:build envtest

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
	"os"
	"path/filepath"
	"testing"
	"time"

	corev1 "k8s.io/api/core/v1"
	eventsv1 "k8s.io/api/events/v1"
	rbacv1 "k8s.io/api/rbac/v1"
	metav1 "k8s.io/apimachinery/pkg/apis/meta/v1"
	"k8s.io/apimachinery/pkg/util/yaml"
	ctrl "sigs.k8s.io/controller-runtime"
	"sigs.k8s.io/controller-runtime/pkg/client"
	"sigs.k8s.io/controller-runtime/pkg/envtest"
	metricsserver "sigs.k8s.io/controller-runtime/pkg/metrics/server"
)

// TestEventsRecordedWithGeneratedRole records a transition as a user that holds
// only the generated manager ClusterRole, so the recorder's API group and the
// RBAC markers cannot drift apart again.
func TestEventsRecordedWithGeneratedRole(t *testing.T) {
	ctx := context.Background()
	f, err := os.Open(filepath.Join("..", "..", "config", "rbac", "role.yaml"))
	if err != nil {
		t.Fatal(err)
	}
	defer func() { _ = f.Close() }()
	// The licence header is an empty first document; decode until the role.
	var role rbacv1.ClusterRole
	for dec := yaml.NewYAMLOrJSONDecoder(f, 4096); role.Kind == ""; {
		if err := dec.Decode(&role); err != nil {
			t.Fatal(err)
		}
	}
	role.Name = "events-test-manager-role"
	const user = "events-test-controller"
	binding := &rbacv1.ClusterRoleBinding{
		ObjectMeta: metav1.ObjectMeta{Name: role.Name},
		RoleRef:    rbacv1.RoleRef{APIGroup: rbacv1.GroupName, Kind: "ClusterRole", Name: role.Name},
		Subjects:   []rbacv1.Subject{{APIGroup: rbacv1.GroupName, Kind: rbacv1.UserKind, Name: user}},
	}
	for _, obj := range []client.Object{&role, binding} {
		if err := testClient.Create(ctx, obj); err != nil {
			t.Fatal(err)
		}
		t.Cleanup(func() { _ = testClient.Delete(ctx, obj) })
	}
	authn, err := testEnv.AddUser(envtest.User{Name: user}, nil)
	if err != nil {
		t.Fatal(err)
	}

	app := minimalApp("events-recorded")
	if err := testClient.Create(ctx, app); err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() { _ = testClient.Delete(ctx, app) })

	mgr, err := ctrl.NewManager(authn.Config(), ctrl.Options{
		Scheme:                 testScheme,
		Metrics:                metricsserver.Options{BindAddress: "0"},
		HealthProbeBindAddress: "0",
	})
	if err != nil {
		t.Fatal(err)
	}
	rec := &DXApplicationReconciler{EventRecorder: mgr.GetEventRecorder("dxos-controller")}
	rec.event(app, corev1.EventTypeNormal, EventApplied, "applied version 0.1.0")

	deadline := time.Now().Add(30 * time.Second)
	for time.Now().Before(deadline) {
		var list eventsv1.EventList
		if err := testClient.List(ctx, &list); err != nil {
			t.Fatal(err)
		}
		for _, e := range list.Items {
			if e.Regarding.UID == app.UID && e.Reason == EventApplied {
				return
			}
		}
		time.Sleep(200 * time.Millisecond)
	}
	t.Fatal("no events.k8s.io event recorded with the generated manager role")
}
