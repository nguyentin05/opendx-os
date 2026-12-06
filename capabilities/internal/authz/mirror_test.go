// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 DX-OS Open-Core Contributors

package authz

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"net/http"
	"strings"
	"sync"
	"testing"
	"time"

	"github.com/opendx-os/opendx-os/capabilities/internal/auth"
)

// fakeRoleDirectory answers RoleMembers per role and lists the client roles.
type fakeRoleDirectory struct {
	members     map[string][]string
	clientRoles []string
	err         error
	roleErr     map[string]error
	asked       []string
}

func (f *fakeRoleDirectory) RoleMembers(_ context.Context, role string) ([]string, error) {
	f.asked = append(f.asked, role)
	if err := f.roleErr[role]; err != nil {
		return nil, err
	}
	return f.members[role], f.err
}

func (f *fakeRoleDirectory) ClientRoles(context.Context) ([]string, error) {
	return f.clientRoles, f.err
}

// fakeMirrorStore holds the recorded mirror and what the mirror wrote.
type fakeMirrorStore struct {
	names    []string
	users    []string
	recorded map[string][]string
	err      error

	mu      sync.Mutex
	applied map[string][]string
	writes  []string
}

func (f *fakeMirrorStore) RoleNames(context.Context) ([]string, error) {
	return f.names, f.err
}

func (f *fakeMirrorStore) UserIDs(context.Context) ([]string, error) {
	return f.users, f.err
}

func (f *fakeMirrorStore) RecordedAssignments(context.Context) (map[string][]string, error) {
	return f.recorded, f.err
}

func (f *fakeMirrorStore) MirrorRoles(_ context.Context, user string, roles []string) error {
	f.mu.Lock()
	defer f.mu.Unlock()
	if f.applied == nil {
		f.applied = map[string][]string{}
	}
	f.applied[user] = roles
	f.writes = append(f.writes, user)
	return f.err
}

var mirrorNow = time.Date(2026, 12, 6, 9, 0, 0, 0, time.UTC)

// mirrorFixture wires a resolver whose account cache holds both users, so a
// write can be shown to drop their cached grants.
func mirrorFixture(t *testing.T, roles *fakeRoleDirectory, store *fakeMirrorStore, mode string) (*Resolver, http.Handler) {
	t.Helper()
	r := NewResolver(&fakeAuthn{name: "Alice"}, &fakeStore{status: "ACTIVE"}, time.Minute)
	r.Administer(&fakeDirectory{}, "")
	r.now = func() time.Time { return mirrorNow }
	r.MirrorAssignments(roles, store, mode)
	return r, Handler(r)
}

func TestRoleMirrorShadowReportsWithoutWriting(t *testing.T) {
	roles := &fakeRoleDirectory{
		members: map[string][]string{
			"role_review": {hoa, lan},
			// A user Keycloak knows but core.users does not: never mirrored.
			"role_audit": {deleted},
		},
		clientRoles: []string{"role_review", "role_audit"},
	}
	store := &fakeMirrorStore{
		names: []string{"role_review", "role_audit", "role_operator"},
		users: []string{hoa, lan, alice},
		recorded: map[string][]string{
			"role_review":   {hoa},
			"role_operator": {alice},
		},
	}
	r, h := mirrorFixture(t, roles, store, MirrorShadow)
	r.MirrorRoleAssignments(context.Background())

	report, ok := r.MirrorHealth()
	if !ok {
		t.Fatal("a report must be kept after the first run")
	}
	// role_audit is held in Keycloak by an account core.users does not know.
	if report.Mode != MirrorShadow || report.ToGrant != 1 || report.ToRevoke != 1 || report.Applied {
		t.Fatalf("report = %+v, want one shadow grant of role_review and one revoke of role_operator", report)
	}
	if report.CheckedAt == nil || !report.CheckedAt.Equal(mirrorNow) {
		t.Fatalf("checked_at = %v", report.CheckedAt)
	}
	want := []MirrorExample{
		{User: lan, Role: "role_review", Action: "grant"},
		{User: alice, Role: "role_operator", Action: "revoke"},
	}
	if len(report.Examples) != len(want) || report.Examples[0] != want[0] || report.Examples[1] != want[1] {
		t.Fatalf("examples = %+v, want %+v", report.Examples, want)
	}
	if len(store.writes) != 0 {
		t.Fatalf("shadow mode wrote %v", store.writes)
	}
	code, body := call(t, h, "/healthz", "", "")
	if code != http.StatusOK {
		t.Fatalf("healthz: %d", code)
	}
	mirror := body["role_mirror"].(map[string]any)
	if mirror["mode"] != MirrorShadow || mirror["to_grant"].(float64) != 1 || mirror["to_revoke"].(float64) != 1 {
		t.Fatalf("role_mirror = %v", mirror)
	}
	if _, leaked := mirror["checked_at"]; !leaked {
		t.Errorf("role_mirror must carry checked_at: %v", mirror)
	}
}

func TestRoleMirrorJWTAppliesAndForgetsTheCache(t *testing.T) {
	roles := &fakeRoleDirectory{
		members: map[string][]string{
			"role_review": {hoa, lan},
			"role_audit":  {hoa},
		},
		clientRoles: []string{"role_review", "role_audit", "role_operator"},
	}
	store := &fakeMirrorStore{
		names: []string{"role_review", "role_audit", "role_operator"},
		users: []string{hoa, lan, alice},
		recorded: map[string][]string{
			// Hoa holds role_audit; Lan must lose role_operator.
			"role_audit":    {hoa},
			"role_operator": {lan},
		},
	}
	r, _ := mirrorFixture(t, roles, store, MirrorApply)
	// Cache a session for both users, to observe forget.
	r.mu.Lock()
	r.cache[hoa] = cached{session: Session{User: auth.Principal{Subject: hoa}}, expires: mirrorNow.Add(time.Minute)}
	r.cache[lan] = cached{session: Session{User: auth.Principal{Subject: lan}}, expires: mirrorNow.Add(time.Minute)}
	r.mu.Unlock()

	r.MirrorRoleAssignments(context.Background())

	report, _ := r.MirrorHealth()
	if report.ToGrant != 2 || report.ToRevoke != 1 || !report.Applied {
		t.Fatalf("report = %+v, want 2 grants, 1 revoke and applied", report)
	}
	if got := strings.Join(store.applied[hoa], ","); got != "role_audit,role_review" {
		t.Fatalf("hoa = %q, want role_audit,role_review", got)
	}
	if got := strings.Join(store.applied[lan], ","); got != "role_review" {
		t.Fatalf("lan = %q, want role_review only", got)
	}
	r.mu.Lock()
	defer r.mu.Unlock()
	if len(r.cache) != 0 {
		t.Fatalf("the changed users must leave the cache: %v", r.cache)
	}
}

// A desired role restricted to core.roles and to users core.users knows: a
// client role the platform never defined, role_member and an unknown user are
// not mirrored, and the columns the mirror never touches stay untouched.
func TestRoleMirrorExclusions(t *testing.T) {
	roles := &fakeRoleDirectory{
		members: map[string][]string{
			"role_review": {hoa, deleted}, // deleted is not a recorded account
		},
		clientRoles: []string{"role_review", "role_member"},
	}
	store := &fakeMirrorStore{
		names:    []string{"role_review", "role_member", "role_workflow"},
		users:    []string{hoa},
		recorded: map[string][]string{"role_member": {hoa}, "role_workflow": {hoa}},
	}
	r, _ := mirrorFixture(t, roles, store, MirrorApply)
	r.MirrorRoleAssignments(context.Background())

	report, _ := r.MirrorHealth()
	if report.ToGrant != 1 || report.ToRevoke != 0 {
		t.Fatalf("report = %+v, want only the known user and role", report)
	}
	if got := strings.Join(store.applied[hoa], ","); got != "role_review" {
		t.Fatalf("hoa = %q, want role_review only", got)
	}
	if _, wrote := store.applied[deleted]; wrote {
		t.Fatal("an unknown user was mirrored")
	}
}

// A user is reconciled only when the identity provider knows the account:
// the account directory lists it, or it appears in a client role's
// membership. Without the directory, fall back to every recorded account so
// behaviour is unchanged where the directory is not wired.
func TestRoleMirrorLeavesAccountsKeycloakDoesNotKnow(t *testing.T) {
	// service is a platform service principal and fixture is a user that never
	// signs in; neither is a real Keycloak account, so their SQL rows stay.
	const service = "33333333-3333-4333-8333-000000000001"
	const fixture = "77777777-7777-4777-8777-777777777777"
	roles := &fakeRoleDirectory{
		members:     map[string][]string{"role_review": {hoa}},
		clientRoles: []string{"role_review"},
	}
	store := &fakeMirrorStore{
		names: []string{"role_review"},
		users: []string{hoa, service, fixture},
		recorded: map[string][]string{
			"role_review": {service, fixture},
		},
	}
	r, _ := mirrorFixture(t, roles, store, MirrorApply)
	// The account directory lists only the real person; the other two are not
	// accounts Keycloak knows.
	r.MirrorAccounts(&fakeAccounts{people: []Person{person(hoa, "hoa@example.org", true, false)}})
	r.MirrorRoleAssignments(context.Background())

	report, _ := r.MirrorHealth()
	if report.ToGrant != 1 || report.ToRevoke != 0 {
		t.Fatalf("report = %+v, want one grant and no revoke", report)
	}
	if _, wrote := store.applied[service]; wrote {
		t.Fatal("a platform service principal's rows must stay SQL-only")
	}
	if _, wrote := store.applied[fixture]; wrote {
		t.Fatal("a fixture-only account's rows must stay SQL-only")
	}
}

// A foreign client role fails health until it is gone, without changing the
// status for mere differences.
func TestForeignRoleHealth(t *testing.T) {
	roles := &fakeRoleDirectory{
		members:     map[string][]string{"role_review": {hoa}},
		clientRoles: []string{"role_review", "admin"},
	}
	store := &fakeMirrorStore{names: []string{"role_review"}, users: []string{hoa}}
	r, h := mirrorFixture(t, roles, store, MirrorShadow)
	r.MirrorRoleAssignments(context.Background())

	code, body := call(t, h, "/healthz", "", "")
	if code != http.StatusServiceUnavailable {
		t.Fatalf("healthz with a foreign role: %d, want 503", code)
	}
	if names, _ := body["foreign_roles"].([]any); len(names) != 1 || names[0] != "admin" {
		t.Fatalf("foreign_roles = %v", body["foreign_roles"])
	}
	if body["status"] != "degraded" {
		t.Fatalf("status = %v", body["status"])
	}

	// Once the operator deletes it, health recovers and differences alone do
	// not fail it.
	roles.clientRoles = []string{"role_review"}
	store.recorded = map[string][]string{"role_operator": {hoa}}
	r.MirrorRoleAssignments(context.Background())
	code, body = call(t, h, "/healthz", "", "")
	if code != http.StatusOK {
		t.Fatalf("healthz after the foreign role is gone: %d %v", code, body)
	}
	if _, leaked := body["foreign_roles"]; leaked {
		t.Fatalf("foreign_roles = %v, want it gone", body["foreign_roles"])
	}
}

// A failed read keeps the last report and changes nothing.
func TestRoleMirrorFailureKeepsTheLastReport(t *testing.T) {
	roles := &fakeRoleDirectory{members: map[string][]string{}, clientRoles: []string{}}
	store := &fakeMirrorStore{names: []string{"role_review"}, users: []string{hoa}}
	var logs strings.Builder
	previous := logf
	logf = func(format string, args ...any) { _, _ = fmt.Fprintf(&logs, format+"\n", args...) }
	defer func() { logf = previous }()

	r, _ := mirrorFixture(t, roles, store, MirrorApply)
	r.MirrorRoleAssignments(context.Background())
	before, _ := r.MirrorHealth()

	store.err = errors.New("database down")
	r.MirrorRoleAssignments(context.Background())
	after, _ := r.MirrorHealth()
	if !after.CheckedAt.Equal(*before.CheckedAt) {
		t.Fatalf("a failed run replaced the report: %+v -> %+v", before, after)
	}
	if !strings.Contains(logs.String(), "role mirror failed") {
		t.Fatalf("a failed run must be logged: %q", logs.String())
	}
	if len(store.writes) != 0 {
		t.Fatalf("a failed read wrote %v", store.writes)
	}
}

// A role Keycloak does not know yet is skipped, not treated as held by nobody.
func TestUnavailableRoleIsSkipped(t *testing.T) {
	roles := &fakeRoleDirectory{
		members:     map[string][]string{"role_review": {hoa}},
		clientRoles: []string{"role_review"},
		roleErr:     map[string]error{"role_pending": ErrRoleUnavailable},
	}
	store := &fakeMirrorStore{
		names:    []string{"role_review", "role_pending"},
		users:    []string{hoa},
		recorded: map[string][]string{"role_pending": {hoa}},
	}
	r, _ := mirrorFixture(t, roles, store, MirrorApply)
	r.MirrorRoleAssignments(context.Background())

	report, _ := r.MirrorHealth()
	if report.ToRevoke != 0 || report.ToGrant != 1 {
		t.Fatalf("report = %+v, want the unavailable role skipped", report)
	}
	if got := strings.Join(store.applied[hoa], ","); got != "role_pending,role_review" {
		t.Fatalf("hoa = %q, the existing assignment must stay", got)
	}
}

func TestParseAuthMode(t *testing.T) {
	for value, want := range map[string]string{"": MirrorShadow, MirrorShadow: MirrorShadow, MirrorApply: MirrorApply} {
		if got, err := ParseAuthMode(value); err != nil || got != want {
			t.Errorf("ParseAuthMode(%q) = %q, %v", value, got, err)
		}
	}
	for _, value := range []string{"jwt-mode", "shadow", "JWT", "webhook"} {
		if _, err := ParseAuthMode(value); err == nil {
			t.Errorf("ParseAuthMode(%q) must fail", value)
		}
	}
}

// The health report is JSON the way /healthz advertises it.
func TestMirrorReportJSON(t *testing.T) {
	checked := mirrorNow
	encoded, err := json.Marshal(MirrorReport{Mode: MirrorApply, ToGrant: 2, ToRevoke: 1,
		Examples: []MirrorExample{{User: hoa, Role: "role_review", Action: "grant"}}, CheckedAt: &checked})
	if err != nil {
		t.Fatal(err)
	}
	for _, field := range []string{`"mode":"jwt"`, `"to_grant":2`, `"to_revoke":1`, `"checked_at":"2026-12-06T09:00:00Z"`} {
		if !strings.Contains(string(encoded), field) {
			t.Errorf("report %s lacks %s", encoded, field)
		}
	}
}
