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
	"encoding/json"
	"errors"
	"fmt"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
	"time"

	"github.com/opendx-os/opendx-os/capabilities/internal/auth"
)

const alice = "22222222-2222-4222-8222-222222222222"

// fakeAuthn accepts the token "good" as alice, whose email is verified
// unless unverified is set. "good" carries the roles in roles; "refreshed"
// carries refreshed, standing for the token obtained after a client refresh.
type fakeAuthn struct {
	name       string
	unverified bool
	roles      []string
	refreshed  []string
}

func (f *fakeAuthn) Authenticate(_ context.Context, token string) (*auth.Principal, error) {
	var roles []string
	switch token {
	case "good":
		roles = f.roles
	case "refreshed":
		roles = f.refreshed
	default:
		return nil, errors.New("bad token")
	}
	return &auth.Principal{Subject: alice, Email: "alice@example.test", Name: f.name, EmailVerified: !f.unverified, Roles: roles}, nil
}

type fakeStore struct {
	status  string
	grants  []Grant
	mirrors int
	reads   int
	err     error
	apps    []App
	asked   []string
}

func (f *fakeStore) Apps(_ context.Context, ids []string) ([]App, error) {
	f.asked = ids
	var out []App
	for _, a := range f.apps {
		for _, id := range ids {
			if a.AppID == id {
				out = append(out, a)
			}
		}
	}
	return out, f.err
}

func (f *fakeStore) Mirror(context.Context, auth.Principal) (string, error) {
	f.mirrors++
	return f.status, f.err
}

func (f *fakeStore) Grants(context.Context, string) ([]Grant, error) {
	f.reads++
	return f.grants, f.err
}

func call(t *testing.T, h http.Handler, path, token, role string) (int, map[string]any) {
	t.Helper()
	req := httptest.NewRequest(http.MethodGet, path, nil)
	if token != "" {
		req.Header.Set("Authorization", "Bearer "+token)
	}
	if role != "" {
		req.Header.Set("X-Hasura-Role", role)
	}
	w := httptest.NewRecorder()
	h.ServeHTTP(w, req)
	var body map[string]any
	_ = json.Unmarshal(w.Body.Bytes(), &body)
	return w.Code, body
}

func TestDisabledAccountAndStoreFailure(t *testing.T) {
	disabled := &fakeStore{status: "DISABLED", grants: []Grant{{Role: "role_review"}}}
	if code, _ := call(t, Handler(NewResolver(&fakeAuthn{name: "Alice"}, disabled, time.Minute)), "/api/auth/me", "good", ""); code != http.StatusUnauthorized {
		t.Fatalf("disabled account: status %d, want 401", code)
	}
	broken := &fakeStore{err: errors.New("connection refused")}
	if code, _ := call(t, Handler(NewResolver(&fakeAuthn{name: "Alice"}, broken, time.Minute)), "/api/auth/me", "good", ""); code != http.StatusServiceUnavailable {
		t.Fatalf("store failure: status %d, want 503", code)
	}
}

func TestGrantsAreCachedForTheTTLOnly(t *testing.T) {
	store := &fakeStore{status: "ACTIVE", grants: []Grant{{Role: "role_review"}}}
	authn := &fakeAuthn{name: "Alice"}
	r := NewResolver(authn, store, 5*time.Second)
	now := time.Unix(1_800_000_000, 0)
	r.now = func() time.Time { return now }

	for i := 0; i < 3; i++ {
		if _, err := r.Resolve(context.Background(), "good"); err != nil {
			t.Fatal(err)
		}
	}
	if store.reads != 1 || store.mirrors != 1 {
		t.Fatalf("reads=%d mirrors=%d within the TTL, want 1 each", store.reads, store.mirrors)
	}

	// A revoked role stops working once the entry expires.
	store.grants = nil
	now = now.Add(6 * time.Second)
	s, err := r.Resolve(context.Background(), "good")
	if err != nil || s.Holds("role_review") {
		t.Fatalf("revocation must apply after the TTL: %+v, %v", s, err)
	}

	// A changed name in the token is mirrored at once.
	authn.name = "Alice Tran"
	if _, err := r.Resolve(context.Background(), "good"); err != nil || store.mirrors != 3 {
		t.Fatalf("mirrors = %d, want 3 after the name changed (%v)", store.mirrors, err)
	}
}

func TestMeListsIdentityAndRoles(t *testing.T) {
	store := &fakeStore{status: "ACTIVE", grants: []Grant{{Role: "role_review", AppID: "process_fixture", Description: "Creates review requests"}}}
	code, body := call(t, Handler(NewResolver(&fakeAuthn{name: "Alice", roles: []string{"role_review"}}, store, time.Minute)), "/api/auth/me", "good", "")
	if code != http.StatusOK || body["id"] != alice || body["display_name"] != "Alice" {
		t.Fatalf("me: %d %v", code, body)
	}
	roles, _ := body["roles"].([]any)
	if len(roles) != 1 || roles[0].(map[string]any)["app_id"] != "process_fixture" {
		t.Fatalf("roles = %v", body["roles"])
	}
}

// QA finding: a role named admin is privileged in Hasura; it is never handed
// out, even if a registry row held it.
func TestPrivilegedRoleNamesAreNeverGranted(t *testing.T) {
	store := &fakeStore{status: "ACTIVE", grants: []Grant{{Role: "admin"}, {Role: "role_review"}}}
	r := NewResolver(&fakeAuthn{name: "Alice"}, store, time.Minute)
	if _, err := r.Authorize(context.Background(), "good", "admin"); !errors.Is(err, auth.ErrForbidden) {
		t.Fatalf("admin role: %v, want ErrForbidden", err)
	}
	only := &fakeStore{status: "ACTIVE", grants: []Grant{{Role: "admin"}}}
	if _, err := NewResolver(&fakeAuthn{name: "Alice"}, only, time.Minute).Authorize(context.Background(), "good", ""); !errors.Is(err, auth.ErrForbidden) {
		t.Fatalf("single admin grant used implicitly: %v, want ErrForbidden", err)
	}
}

type fakeDirectory struct {
	// mirror, when set, answers the role mirror's reads and records its writes.
	mirror    *fakeMirrorStore
	recorded  []string
	calls     []string
	bootstrap []string
	err       error
}

func (d *fakeDirectory) Roles(context.Context) ([]Grant, error) {
	return []Grant{{Role: "role_review", AppID: "process_fixture"}}, d.err
}
func (d *fakeDirectory) Users(context.Context) ([]User, error) {
	return []User{{ID: alice, Email: "alice@example.test", DisplayName: "Alice", Status: "ACTIVE", Roles: []string{"role_review"}}}, d.err
}
func (d *fakeDirectory) GrantRole(_ context.Context, actor, user, role string) error {
	d.calls = append(d.calls, "grant:"+actor+":"+user+":"+role)
	return d.err
}
func (d *fakeDirectory) RevokeRole(_ context.Context, actor, user, role string) error {
	d.calls = append(d.calls, "revoke:"+actor+":"+user+":"+role)
	return d.err
}
func (d *fakeDirectory) UserIDs(ctx context.Context) ([]string, error) {
	if d.mirror != nil {
		return d.mirror.UserIDs(ctx)
	}
	return d.recorded, d.err
}
func (d *fakeDirectory) RoleNames(ctx context.Context) ([]string, error) {
	if d.mirror == nil {
		return nil, d.err
	}
	return d.mirror.RoleNames(ctx)
}
func (d *fakeDirectory) RecordedAssignments(ctx context.Context) (map[string][]string, error) {
	if d.mirror == nil {
		return nil, d.err
	}
	return d.mirror.RecordedAssignments(ctx)
}
func (d *fakeDirectory) MirrorRoles(ctx context.Context, user string, roles []string) error {
	if d.mirror == nil {
		return d.err
	}
	return d.mirror.MirrorRoles(ctx, user, roles)
}

// fakeIDP is Keycloak in tests: role mappings, role membership and accounts.
type fakeIDP struct {
	*recordingMappings
	*fakeRoleDirectory
	*fakeAccounts
}

// newIDP fills the parts a test leaves nil with empty ones.
func newIDP(m *recordingMappings, roles *fakeRoleDirectory, accounts *fakeAccounts) *fakeIDP {
	if m == nil {
		m = &recordingMappings{}
	}
	if roles == nil {
		roles = &fakeRoleDirectory{}
	}
	if accounts == nil {
		accounts = &fakeAccounts{}
	}
	return &fakeIDP{m, roles, accounts}
}
func (d *fakeDirectory) MirrorStatus(_ context.Context, user string, enabled bool) (bool, error) {
	d.calls = append(d.calls, fmt.Sprintf("status:%s:%t", user, enabled))
	return true, d.err
}
func (d *fakeDirectory) BootstrapOperator(_ context.Context, user string) (bool, error) {
	d.bootstrap = append(d.bootstrap, user)
	return len(d.bootstrap) == 1, d.err
}

func do(t *testing.T, h http.Handler, method, path, token string) int {
	t.Helper()
	req := httptest.NewRequest(method, path, nil)
	if token != "" {
		req.Header.Set("Authorization", "Bearer "+token)
	}
	w := httptest.NewRecorder()
	h.ServeHTTP(w, req)
	return w.Code
}

// Only a platform operator manages role assignments, and some assignments are
// not theirs to change.
func TestRoleAdministrationIsForOperators(t *testing.T) {
	const bob = "33333333-3333-4333-8333-333333333333"
	path := "/api/auth/users/" + bob + "/roles/role_review"
	admin := func(grants ...Grant) (http.Handler, *fakeDirectory, *fakeStore) {
		store := &fakeStore{status: "ACTIVE", grants: grants}
		dir := &fakeDirectory{}
		r := NewResolver(&fakeAuthn{name: "Alice"}, store, time.Minute)
		r.Administer(dir, newIDP(nil, nil, nil), "")
		return Handler(r), dir, store
	}

	// Without role_operator every endpoint is closed.
	h, dir, _ := admin(Grant{Role: "role_review", AppID: "process_fixture"})
	for _, c := range []struct{ method, path string }{
		{"GET", "/api/auth/roles"}, {"GET", "/api/auth/users"}, {"PUT", path}, {"DELETE", path},
	} {
		if code := do(t, h, c.method, c.path, "good"); code != http.StatusForbidden {
			t.Errorf("%s %s without role_operator: %d, want 403", c.method, c.path, code)
		}
		if code := do(t, h, c.method, c.path, ""); code != http.StatusUnauthorized {
			t.Errorf("%s %s without a token: %d, want 401", c.method, c.path, code)
		}
	}
	if len(dir.calls) != 0 {
		t.Fatalf("a caller without role_operator reached the directory: %v", dir.calls)
	}

	h, dir, _ = admin(Grant{Role: OperatorRole})
	if code, body := call(t, h, "/api/auth/roles", "good", ""); code != http.StatusOK || len(body["roles"].([]any)) != 1 {
		t.Fatalf("roles: %d %v", code, body)
	}
	if code, body := call(t, h, "/api/auth/users", "good", ""); code != http.StatusOK || body["users"].([]any)[0].(map[string]any)["email"] != "alice@example.test" {
		t.Fatalf("users: %d %v", code, body)
	}
	if code := do(t, h, "PUT", path, "good"); code != http.StatusNoContent {
		t.Fatalf("grant: %d", code)
	}
	if code := do(t, h, "DELETE", path, "good"); code != http.StatusNoContent {
		t.Fatalf("revoke: %d", code)
	}
	if got := strings.Join(dir.calls, " "); got != "grant:"+alice+":"+bob+":role_review revoke:"+alice+":"+bob+":role_review" {
		t.Fatalf("directory calls = %q (the operator is the recorded actor)", got)
	}

	// Assignments nobody changes here, and names that are not roles or users.
	for name, c := range map[string]struct {
		method, path string
		want         int
	}{
		"the workflow role is granted":  {"PUT", "/api/auth/users/" + bob + "/roles/role_workflow", http.StatusConflict},
		"the workflow role is revoked":  {"DELETE", "/api/auth/users/" + bob + "/roles/role_workflow", http.StatusConflict},
		"an operator revokes their own": {"DELETE", "/api/auth/users/" + alice + "/roles/" + OperatorRole, http.StatusConflict},
		"a privileged Hasura name":      {"PUT", "/api/auth/users/" + bob + "/roles/admin", http.StatusNotFound},
		"a user id that is not a UUID":  {"PUT", "/api/auth/users/bob/roles/role_review", http.StatusNotFound},
		"another operator is revoked":   {"DELETE", "/api/auth/users/" + bob + "/roles/" + OperatorRole, http.StatusNoContent},
		"an operator grants operator":   {"PUT", "/api/auth/users/" + bob + "/roles/" + OperatorRole, http.StatusNoContent},
	} {
		if code := do(t, h, c.method, c.path, "good"); code != c.want {
			t.Errorf("%s: %d, want %d", name, code, c.want)
		}
	}
	dir.err = ErrNotFound
	if code := do(t, h, "PUT", path, "good"); code != http.StatusNotFound {
		t.Fatalf("a role that is not in force: %d, want 404", code)
	}
	dir.err = errors.New("database down")
	if code := do(t, h, "PUT", path, "good"); code != http.StatusServiceUnavailable {
		t.Fatalf("a directory failure: %d, want 503", code)
	}

	// Without administration configured the endpoints do not exist.
	plain := Handler(NewResolver(&fakeAuthn{name: "Alice"}, &fakeStore{status: "ACTIVE", grants: []Grant{{Role: OperatorRole}}}, time.Minute))
	if code := do(t, plain, "GET", "/api/auth/users", "good"); code != http.StatusNotFound {
		t.Fatalf("admin endpoint without administration: %d, want 404", code)
	}
}

// A change applies to the user's next request: their cached grants are dropped.
func TestRoleChangeDropsTheCachedGrants(t *testing.T) {
	store := &fakeStore{status: "ACTIVE", grants: []Grant{{Role: OperatorRole}}}
	r := NewResolver(&fakeAuthn{name: "Alice"}, store, time.Minute)
	r.Administer(&fakeDirectory{}, newIDP(nil, nil, nil), "")
	h := Handler(r)
	if code, _ := call(t, h, "/api/auth/me", "good", ""); code != http.StatusOK || store.reads != 1 {
		t.Fatalf("first request: %d reads=%d", code, store.reads)
	}
	if code, _ := call(t, h, "/api/auth/me", "good", ""); code != http.StatusOK || store.reads != 1 {
		t.Fatalf("grants must be cached: reads=%d", store.reads)
	}
	// Alice (an operator) grants herself another role: her cache is dropped.
	if code := do(t, h, "PUT", "/api/auth/users/"+alice+"/roles/role_review", "good"); code != http.StatusNoContent {
		t.Fatalf("grant: %d", code)
	}
	if code, _ := call(t, h, "/api/auth/me", "good", ""); code != http.StatusOK || store.reads != 2 {
		t.Fatalf("the changed user's grants must be read again: reads=%d", store.reads)
	}
}

// The UI may act only as the roles this request's token carries (ADR 0017). A
// grant in the mirror that the token lacks yet is not listed; the token a client
// refresh returns lists it, even while the grants themselves stay cached.
func TestOffersOnlyTheRolesOfThisToken(t *testing.T) {
	store := &fakeStore{status: "ACTIVE",
		grants: []Grant{
			{Role: "role_review", AppID: "review"},
			{Role: "role_review_lead", AppID: "review"},
		},
		apps: []App{{AppID: "review", DisplayName: "Review", Version: "1", Spec: json.RawMessage(`{"tables":[{"name":"domain.review_requests"}]}`)}},
	}
	authn := &fakeAuthn{name: "Alice", roles: []string{"role_member", "role_review"}, refreshed: []string{"role_member", "role_review", "role_review_lead"}}
	r := NewResolver(authn, store, time.Minute)
	h := Handler(r)

	roleNames := func(body map[string]any) string {
		t.Helper()
		granted, _ := body["roles"].([]any)
		names := []string{}
		for _, g := range granted {
			names = append(names, g.(map[string]any)["name"].(string))
		}
		return strings.Join(names, ",")
	}

	code, body := call(t, h, "/api/auth/me", "good", "")
	if code != http.StatusOK || roleNames(body) != "role_review" {
		t.Fatalf("me = %d %v, want only the role the token carries", code, body)
	}
	code, body = call(t, h, "/api/registry/apps", "good", "")
	apps, _ := body["apps"].([]any)
	if code != http.StatusOK || len(apps) != 1 {
		t.Fatalf("apps = %d %v", code, body)
	}
	if roles := apps[0].(map[string]any)["roles"].([]any); len(roles) != 1 || roles[0].(map[string]any)["name"] != "role_review" {
		t.Fatalf("app roles = %v, want only role_review", apps[0].(map[string]any)["roles"])
	}

	// The grant was written to the mirror after the first request. The same
	// account keeps its cached grants, but the refreshed token carries the new
	// role, so it is listed from now on.
	if store.reads != 1 {
		t.Fatalf("grants must stay cached: reads=%d", store.reads)
	}
	code, body = call(t, h, "/api/auth/me", "refreshed", "")
	if code != http.StatusOK || roleNames(body) != "role_review,role_review_lead" || store.reads != 1 {
		t.Fatalf("me after refresh = %d %v reads=%d, want both roles and cached grants", code, body, store.reads)
	}

	// The old token still lists only what it carries.
	if code, body = call(t, h, "/api/auth/me", "good", ""); code != http.StatusOK || roleNames(body) != "role_review" {
		t.Fatalf("me with the old token = %d %v", code, body)
	}
}

// A new installation has no operator. The first sign-in of the configured
// account becomes it; nobody else triggers the bootstrap.
func TestFirstOperatorIsBootstrappedByEmail(t *testing.T) {
	dir := &fakeDirectory{}
	r := NewResolver(&fakeAuthn{name: "Alice"}, &fakeStore{status: "ACTIVE"}, 0)
	r.Administer(dir, newIDP(nil, nil, nil), "  ALICE@example.test ")
	h := Handler(r)
	if code, _ := call(t, h, "/api/auth/me", "good", ""); code != http.StatusOK || len(dir.bootstrap) != 1 || dir.bootstrap[0] != alice {
		t.Fatalf("the configured account must be bootstrapped: %d %v", code, dir.bootstrap)
	}
	// The bootstrap also maps role_operator in Keycloak, or the mirror would revoke it.
	mapped := &recordingMappings{}
	r = NewResolver(&fakeAuthn{name: "Alice"}, &fakeStore{status: "ACTIVE"}, 0)
	r.Administer(&fakeDirectory{}, newIDP(mapped, nil, nil), "alice@example.test")
	if code, _ := call(t, Handler(r), "/api/auth/me", "good", ""); code != http.StatusOK || len(mapped.order) != 1 || mapped.order[0] != "keycloak:map:"+alice+":"+OperatorRole {
		t.Fatalf("the bootstrap operator must be mapped in Keycloak: %d %v", code, mapped.order)
	}
	other := &fakeDirectory{}
	r = NewResolver(&fakeAuthn{name: "Alice"}, &fakeStore{status: "ACTIVE"}, 0)
	r.Administer(other, newIDP(nil, nil, nil), "someone.else@example.org")
	if code, _ := call(t, Handler(r), "/api/auth/me", "good", ""); code != http.StatusOK || len(other.bootstrap) != 0 {
		t.Fatalf("another account must not be bootstrapped: %d %v", code, other.bootstrap)
	}
	none := &fakeDirectory{}
	r = NewResolver(&fakeAuthn{name: "Alice"}, &fakeStore{status: "ACTIVE"}, 0)
	r.Administer(none, newIDP(nil, nil, nil), "")
	if _, _ = call(t, Handler(r), "/api/auth/me", "good", ""); len(none.bootstrap) != 0 {
		t.Fatal("without BOOTSTRAP_OPERATOR_EMAIL nobody is bootstrapped")
	}
	// A user who types the configured address as their own email gets a
	// token with email_verified false.
	unverified := &fakeDirectory{}
	r = NewResolver(&fakeAuthn{name: "Alice", unverified: true}, &fakeStore{status: "ACTIVE"}, 0)
	r.Administer(unverified, newIDP(nil, nil, nil), "alice@example.test")
	if code, _ := call(t, Handler(r), "/api/auth/me", "good", ""); code != http.StatusOK || len(unverified.bootstrap) != 0 {
		t.Fatalf("an unverified email must not be bootstrapped: %d %v", code, unverified.bootstrap)
	}
}
