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

package keycloak

import (
	"context"
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"sort"
	"strings"
	"sync"
	"testing"
)

// fakeKeycloak serves the token endpoint and the client-role endpoints of the
// runtime client. failList makes listing fail with the given status.
type fakeKeycloak struct {
	mu       sync.Mutex
	roles    map[string]string
	failList int
	clientID string
}

func newFakeKeycloak(t *testing.T, roles map[string]string) (*fakeKeycloak, *httptest.Server) {
	t.Helper()
	fk := &fakeKeycloak{roles: roles, clientID: "runtime-uuid"}
	srv := httptest.NewServer(http.HandlerFunc(fk.serve))
	t.Cleanup(srv.Close)
	return fk, srv
}

func (f *fakeKeycloak) snapshot() map[string]string {
	f.mu.Lock()
	defer f.mu.Unlock()
	out := make(map[string]string, len(f.roles))
	for k, v := range f.roles {
		out[k] = v
	}
	return out
}

func (f *fakeKeycloak) serve(w http.ResponseWriter, r *http.Request) {
	f.mu.Lock()
	defer f.mu.Unlock()
	switch {
	case r.URL.Path == "/realms/dxos/protocol/openid-connect/token":
		if err := r.ParseForm(); err != nil || r.Form.Get("grant_type") != "client_credentials" ||
			r.Form.Get("client_id") != OperatorClientID || r.Form.Get("client_secret") != "s3cret" {
			w.WriteHeader(http.StatusUnauthorized)
			return
		}
		w.Header().Set("Content-Type", "application/json")
		_, _ = w.Write([]byte(`{"access_token":"t","token_type":"Bearer","expires_in":300}`))
	case r.URL.Path == "/admin/realms/dxos/clients":
		_, _ = w.Write([]byte(`[{"id":"` + f.clientID + `","clientId":"` + RuntimeClientID + `"}]`))
	case r.URL.Path == "/admin/realms/dxos/clients/"+f.clientID+"/roles" && r.Method == http.MethodGet:
		if f.failList != 0 {
			w.WriteHeader(f.failList)
			return
		}
		names := make([]string, 0, len(f.roles))
		for name := range f.roles {
			names = append(names, name)
		}
		sort.Strings(names)
		var out []role
		for _, name := range names {
			out = append(out, role{Name: name, Description: f.roles[name]})
		}
		_ = json.NewEncoder(w).Encode(out)
	case r.URL.Path == "/admin/realms/dxos/clients/"+f.clientID+"/roles" && r.Method == http.MethodPost:
		var in role
		_ = json.NewDecoder(r.Body).Decode(&in)
		if _, exists := f.roles[in.Name]; exists {
			w.WriteHeader(http.StatusConflict)
			return
		}
		f.roles[in.Name] = in.Description
		w.WriteHeader(http.StatusCreated)
	case strings.HasPrefix(r.URL.Path, "/admin/realms/dxos/clients/"+f.clientID+"/roles/"):
		name := strings.TrimPrefix(r.URL.Path, "/admin/realms/dxos/clients/"+f.clientID+"/roles/")
		if _, exists := f.roles[name]; !exists {
			w.WriteHeader(http.StatusNotFound)
			return
		}
		switch r.Method {
		case http.MethodPut:
			var in role
			_ = json.NewDecoder(r.Body).Decode(&in)
			f.roles[name] = in.Description
		case http.MethodDelete:
			delete(f.roles, name)
			w.WriteHeader(http.StatusNoContent)
		default:
			w.WriteHeader(http.StatusMethodNotAllowed)
		}
	default:
		w.WriteHeader(http.StatusNotFound)
	}
}

func newTestClient(t *testing.T, srv *httptest.Server) *Client {
	t.Helper()
	client, err := New(srv.URL, "s3cret", srv.Client())
	if err != nil {
		t.Fatal(err)
	}
	return client
}

func TestSyncRolesCreatesUpdatesAndDeletes(t *testing.T) {
	fk, srv := newFakeKeycloak(t, map[string]string{
		"role_keep":    "same",
		"role_changed": "old",
		"role_stale":   "gone soon",
	})
	client := newTestClient(t, srv)

	res, err := client.SyncRoles(context.Background(), map[string]string{
		"role_keep":    "same",
		"role_changed": "new",
		"role_new":     "created",
	})
	if err != nil {
		t.Fatalf("sync: %v", err)
	}
	if got := strings.Join(res.Created, ","); got != "role_new" {
		t.Fatalf("created = %q", got)
	}
	if got := strings.Join(res.Updated, ","); got != "role_changed" {
		t.Fatalf("updated = %q", got)
	}
	if got := strings.Join(res.Deleted, ","); got != "role_stale" {
		t.Fatalf("deleted = %q", got)
	}
	if len(res.Foreign) != 0 {
		t.Fatalf("foreign = %v, want none", res.Foreign)
	}

	final := fk.snapshot()
	want := map[string]string{"role_keep": "same", "role_changed": "new", "role_new": "created"}
	if len(final) != len(want) {
		t.Fatalf("roles = %v, want %v", final, want)
	}
	for name, description := range want {
		if final[name] != description {
			t.Fatalf("role %s = %q, want %q", name, final[name], description)
		}
	}
}

// role_member belongs to the realm's default roles: it survives a sync whose
// core.roles lacks it, such as one that runs before migration 0012.
func TestSyncRolesKeepsTheRealmDefaultRole(t *testing.T) {
	fk, srv := newFakeKeycloak(t, map[string]string{"role_member": "default", "role_stale": "gone"})
	res, err := newTestClient(t, srv).SyncRoles(context.Background(), map[string]string{})
	if err != nil {
		t.Fatalf("sync: %v", err)
	}
	if got := strings.Join(res.Deleted, ","); got != "role_stale" {
		t.Fatalf("deleted = %q, want only role_stale", got)
	}
	if final := fk.snapshot(); len(final) != 1 || final["role_member"] != "default" {
		t.Fatalf("roles = %v, role_member must stay", final)
	}
}

func TestSyncRolesDeletesForeignRole(t *testing.T) {
	fk, srv := newFakeKeycloak(t, map[string]string{
		"role_member":    "keep",
		"admin":          "would grant Hasura admin",
		"offline_access": "not a platform role",
	})
	client := newTestClient(t, srv)

	res, err := client.SyncRoles(context.Background(), map[string]string{"role_member": "keep"})
	if err != nil {
		t.Fatalf("sync: %v", err)
	}
	if got := strings.Join(res.Foreign, ","); got != "admin,offline_access" {
		t.Fatalf("foreign = %q, want admin,offline_access", got)
	}
	if got := strings.Join(res.Deleted, ","); got != "admin,offline_access" {
		t.Fatalf("deleted = %q", got)
	}
	if final := fk.snapshot(); len(final) != 1 || final["role_member"] != "keep" {
		t.Fatalf("roles = %v, foreign roles survived", final)
	}
}

func TestSyncRolesFailsWhenKeycloakIsDown(t *testing.T) {
	fk, srv := newFakeKeycloak(t, map[string]string{"role_a": "a"})
	fk.mu.Lock()
	fk.failList = http.StatusServiceUnavailable
	fk.mu.Unlock()
	client := newTestClient(t, srv)

	_, err := client.SyncRoles(context.Background(), map[string]string{"role_b": "b"})
	if err == nil {
		t.Fatal("expected an error when Keycloak answers 503")
	}
	if strings.Contains(err.Error(), "s3cret") {
		t.Fatalf("error leaks the client secret: %v", err)
	}
}

func TestSyncRolesDeletesNothingWhenListingFails(t *testing.T) {
	fk, srv := newFakeKeycloak(t, map[string]string{"role_a": "a", "admin": "x"})
	fk.mu.Lock()
	fk.failList = http.StatusInternalServerError
	fk.mu.Unlock()
	client := newTestClient(t, srv)

	res, err := client.SyncRoles(context.Background(), map[string]string{"role_b": "b"})
	if err == nil {
		t.Fatal("expected an error when the role list fails")
	}
	if len(res.Created)+len(res.Updated)+len(res.Deleted) != 0 {
		t.Fatalf("result = %+v, want no changes", res)
	}
	if final := fk.snapshot(); len(final) != 2 {
		t.Fatalf("roles = %v, want both untouched", final)
	}
}

func TestNewRejectsBadConfiguration(t *testing.T) {
	cases := map[string]struct{ url, secret string }{
		"no scheme": {"keycloak:8085", "s3cret"},
		"no host":   {"http://", "s3cret"},
		"no user":   {"http://user@keycloak:8085", "s3cret"},
		"no secret": {"http://keycloak:8085", ""},
	}
	for name, tc := range cases {
		if _, err := New(tc.url, tc.secret, nil); err == nil {
			t.Fatalf("%s: expected an error", name)
		}
	}
}

func TestErrorDoesNotLeakResponseBody(t *testing.T) {
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if strings.Contains(r.URL.Path, "/roles") {
			w.WriteHeader(http.StatusForbidden)
			_, _ = w.Write([]byte("denied: s3cret"))
			return
		}
		_, _ = w.Write([]byte(`{"access_token":"t","token_type":"Bearer","expires_in":300}`))
	}))
	defer srv.Close()

	_, err := newTestClient(t, srv).SyncRoles(context.Background(), map[string]string{"role_a": "a"})
	if err == nil {
		t.Fatal("expected an error")
	}
	if strings.Contains(err.Error(), "denied") || strings.Contains(err.Error(), "s3cret") {
		t.Fatalf("error leaks the response body: %v", err)
	}
}
