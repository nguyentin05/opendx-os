// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 DX-OS Open-Core Contributors

package authz

import (
	"context"
	"errors"
	"fmt"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
	"time"
)

const bob = "33333333-3333-4333-8333-333333333333"

// recordingMappings logs every identity-provider call to a shared order slice,
// so a test can check that Keycloak ran before the database.
type recordingMappings struct {
	order    []string
	err      error
	unmapErr error
}

func (m *recordingMappings) MapRole(_ context.Context, user, role string) error {
	m.order = append(m.order, "keycloak:map:"+user+":"+role)
	return m.err
}

func (m *recordingMappings) UnmapRole(_ context.Context, user, role string) error {
	m.order = append(m.order, "keycloak:unmap:"+user+":"+role)
	return m.unmapErr
}

// orderedDirectory wraps fakeDirectory so its calls land in the same order
// slice as the mapping calls.
type orderedDirectory struct {
	*fakeDirectory
	order *[]string
}

func (d orderedDirectory) GrantRole(ctx context.Context, actor, user, role string) error {
	*d.order = append(*d.order, "db:grant:"+user+":"+role)
	return d.fakeDirectory.GrantRole(ctx, actor, user, role)
}

func (d orderedDirectory) RevokeRole(ctx context.Context, actor, user, role string) error {
	*d.order = append(*d.order, "db:revoke:"+user+":"+role)
	return d.fakeDirectory.RevokeRole(ctx, actor, user, role)
}

func mappingFixture(mappings *recordingMappings) (http.Handler, *orderedDirectory) {
	store := &fakeStore{status: "ACTIVE", grants: []Grant{{Role: OperatorRole}}}
	dir := &orderedDirectory{fakeDirectory: &fakeDirectory{}, order: &mappings.order}
	r := NewResolver(&fakeAuthn{name: "Alice"}, store, time.Minute)
	r.Administer(dir, newIDP(mappings, nil, nil), "")
	return Handler(r), dir
}

func TestRoleChangeWritesKeycloakFirstThenMirror(t *testing.T) {
	mappings := &recordingMappings{}
	h, _ := mappingFixture(mappings)
	path := "/api/auth/users/" + bob + "/roles/role_review"
	if code := do(t, h, "PUT", path, "good"); code != http.StatusNoContent {
		t.Fatalf("grant: %d", code)
	}
	if code := do(t, h, "DELETE", path, "good"); code != http.StatusNoContent {
		t.Fatalf("revoke: %d", code)
	}
	want := "keycloak:map:" + bob + ":role_review db:grant:" + bob + ":role_review " +
		"keycloak:unmap:" + bob + ":role_review db:revoke:" + bob + ":role_review"
	if got := strings.Join(mappings.order, " "); got != want {
		t.Fatalf("order = %q, want %q", got, want)
	}
}

func TestKeycloakFailureLeavesTheDatabaseUntouched(t *testing.T) {
	for name, err := range map[string]error{
		"unreachable":     errors.New("keycloak down"),
		"409 unavailable": ErrRoleUnavailable,
		"unknown user":    ErrUnknownUser,
	} {
		mappings := &recordingMappings{err: err}
		h, dir := mappingFixture(mappings)
		path := "/api/auth/users/" + bob + "/roles/role_review"
		code := do(t, h, "PUT", path, "good")
		want := http.StatusServiceUnavailable
		switch {
		case errors.Is(err, ErrRoleUnavailable):
			want = http.StatusConflict
		case errors.Is(err, ErrUnknownUser):
			want = http.StatusNotFound
		}
		if code != want {
			t.Errorf("%s: %d, want %d", name, code, want)
		}
		if len(dir.calls) != 0 {
			t.Errorf("%s: the database was written after a Keycloak failure: %v", name, dir.calls)
		}
	}
}

func TestRoleUnavailableIsConflictWithItsOwnMessage(t *testing.T) {
	mappings := &recordingMappings{err: fmt.Errorf("wrapped: %w", ErrRoleUnavailable)}
	h, _ := mappingFixture(mappings)
	req := httptest.NewRequest(http.MethodPut, "/api/auth/users/"+bob+"/roles/role_review", nil)
	req.Header.Set("Authorization", "Bearer good")
	recorder := httptest.NewRecorder()
	h.ServeHTTP(recorder, req)
	if recorder.Code != http.StatusConflict {
		t.Fatalf("status = %d, want 409", recorder.Code)
	}
	if !strings.Contains(recorder.Body.String(), "role not yet available in the identity provider; try again shortly") {
		t.Fatalf("body = %s", recorder.Body.String())
	}
}

func TestMirrorFailureAfterKeycloakIsServiceUnavailable(t *testing.T) {
	var logs strings.Builder
	previous := logf
	logf = func(format string, args ...any) { _, _ = fmt.Fprintf(&logs, format+"\n", args...) }
	defer func() { logf = previous }()

	mappings := &recordingMappings{}
	h, dir := mappingFixture(mappings)
	dir.err = errors.New("database down")
	path := "/api/auth/users/" + bob + "/roles/role_review"
	if code := do(t, h, "PUT", path, "good"); code != http.StatusServiceUnavailable {
		t.Fatalf("mirror failure: %d, want 503", code)
	}
	if len(mappings.order) == 0 || mappings.order[0] != "keycloak:map:"+bob+":role_review" {
		t.Fatalf("Keycloak must have recorded the change first: %v", mappings.order)
	}
	if !strings.Contains(logs.String(), "converge") {
		t.Fatalf("the mirror-pending case must be logged: %q", logs.String())
	}
}

// A grant Keycloak accepted but the platform refused (role not in force, or
// unknown user) is taken back at the identity provider, and the caller still
// sees the 404.
func TestRefusedGrantIsUndoneInKeycloak(t *testing.T) {
	var logs strings.Builder
	previous := logf
	logf = func(format string, args ...any) { _, _ = fmt.Fprintf(&logs, format+"\n", args...) }
	defer func() { logf = previous }()

	path := "/api/auth/users/" + bob + "/roles/role_review"
	want := "keycloak:map:" + bob + ":role_review db:grant:" + bob + ":role_review keycloak:unmap:" + bob + ":role_review"

	mappings := &recordingMappings{}
	h, dir := mappingFixture(mappings)
	dir.err = ErrNotFound
	if code := do(t, h, "PUT", path, "good"); code != http.StatusNotFound {
		t.Fatalf("grant of a role not in force: %d, want 404", code)
	}
	if got := strings.Join(mappings.order, " "); got != want {
		t.Fatalf("order = %q, want %q", got, want)
	}

	// When the undo itself fails, the failure is logged and the 404 stands.
	logs.Reset()
	mappings = &recordingMappings{unmapErr: errors.New("keycloak down")}
	h, dir = mappingFixture(mappings)
	dir.err = ErrNotFound
	if code := do(t, h, "PUT", path, "good"); code != http.StatusNotFound {
		t.Fatalf("grant with a failed undo: %d, want 404", code)
	}
	if got := strings.Join(mappings.order, " "); got != want {
		t.Fatalf("order = %q, want a best-effort unmap after the map", got)
	}
	if !strings.Contains(logs.String(), "undoing the identity provider's mapping") {
		t.Fatalf("a failed undo must be logged: %q", logs.String())
	}
}

// A revoke the platform refused is not undone: the mapping stays removed, and
// the caller sees the same service-unavailable answer as any unconverged write.
func TestRefusedRevokeDoesNotUnmapAgain(t *testing.T) {
	mappings := &recordingMappings{}
	h, dir := mappingFixture(mappings)
	dir.err = ErrNotFound
	path := "/api/auth/users/" + bob + "/roles/role_review"
	if code := do(t, h, "DELETE", path, "good"); code != http.StatusServiceUnavailable {
		t.Fatalf("revoke of an unknown user: %d, want 503", code)
	}
	if got := strings.Join(mappings.order, " "); got != "keycloak:unmap:"+bob+":role_review db:revoke:"+bob+":role_review" {
		t.Fatalf("order = %q, want the unmap and then the refused database revoke", got)
	}
}

func TestRoleMemberIsRefusedBeforeKeycloak(t *testing.T) {
	for _, method := range []string{"PUT", "DELETE"} {
		mappings := &recordingMappings{}
		h, dir := mappingFixture(mappings)
		code := do(t, h, method, "/api/auth/users/"+bob+"/roles/"+memberRole, "good")
		if code != http.StatusConflict {
			t.Errorf("%s role_member: %d, want 409", method, code)
		}
		if len(mappings.order) != 0 || len(dir.calls) != 0 {
			t.Errorf("%s role_member reached Keycloak or the database: %v %v", method, mappings.order, dir.calls)
		}
	}
}

func TestGrantingARoleNobodyDefinesIsNotFound(t *testing.T) {
	mappings := &recordingMappings{err: ErrRoleUnavailable}
	h, dir := mappingFixture(mappings)
	// role_review is in force in the fake directory; role_director is not.
	if code := do(t, h, "PUT", "/api/auth/users/"+bob+"/roles/role_director", "good"); code != http.StatusNotFound {
		t.Fatalf("undefined role: %d, want 404", code)
	}
	if code := do(t, h, "PUT", "/api/auth/users/"+bob+"/roles/role_review", "good"); code != http.StatusConflict {
		t.Fatalf("defined role Keycloak lacks: %d, want 409", code)
	}
	dir.err = errors.New("database down")
	if code := do(t, h, "PUT", "/api/auth/users/"+bob+"/roles/role_director", "good"); code != http.StatusConflict {
		t.Fatalf("unreadable roles must keep the retryable answer: %d, want 409", code)
	}
}
