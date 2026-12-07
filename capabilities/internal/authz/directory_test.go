// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 DX-OS Open-Core Contributors

package authz

import (
	"context"
	"errors"
	"fmt"
	"net/http"
	"testing"
	"time"

	"github.com/opendx-os/opendx-os/capabilities/internal/auth"
)

type fakeAccounts struct {
	people []Person
	reads  int
	err    error
}

func (f *fakeAccounts) List(context.Context) ([]Person, error) {
	f.reads++
	return f.people, f.err
}

const (
	hoa     = "44444444-4444-4444-8444-444444444444"
	lan     = "55555555-5555-4555-8555-555555555555"
	worker  = "33333333-3333-4333-8333-000000000001"
	deleted = "66666666-6666-4666-8666-666666666666"
)

func person(id, email string, enabled, service bool) Person {
	return Person{Principal: auth.Principal{Subject: id, Email: email, Name: id[:4]}, Enabled: enabled, Service: service}
}

// The platform follows the identity provider: everyone read is mirrored with
// their status, accounts gone from a complete read are disabled, and a failed
// read changes nothing.
func TestAccountSyncFollowsTheIdentityProvider(t *testing.T) {
	store := &fakeStore{status: "ACTIVE", grants: []Grant{{Role: OperatorRole}}}
	accounts := &fakeAccounts{people: []Person{
		person(hoa, "hoa@example.org", true, false),
		person(lan, "lan@example.org", false, false),
		person(worker, "", true, true),
	}}
	dir := &fakeDirectory{recorded: []string{alice, hoa, lan, worker, deleted}}
	r := NewResolver(&fakeAuthn{name: "Alice"}, store, time.Minute)
	now := time.Date(2026, 11, 26, 9, 0, 0, 0, time.UTC)
	r.now = func() time.Time { return now }
	r.Administer(dir, newIDP(nil, nil, accounts), "")
	h := Handler(r)

	if code := do(t, h, "GET", "/api/auth/users", "good"); code != http.StatusOK {
		t.Fatalf("list: %d", code)
	}
	// The operator's own request, then Hoa and Lan; the service account is not a person.
	if accounts.reads != 1 || store.mirrors != 3 {
		t.Fatalf("reads=%d mirrors=%d, want 1 and 3", accounts.reads, store.mirrors)
	}
	want := []string{"status:" + hoa + ":true", "status:" + lan + ":false", "status:" + alice + ":false", "status:" + deleted + ":false"}
	if fmt.Sprint(dir.calls) != fmt.Sprint(want) {
		t.Fatalf("status calls = %v, want %v", dir.calls, want)
	}

	now = now.Add(accountSync / 2)
	do(t, h, "GET", "/api/auth/users", "good")
	if accounts.reads != 1 {
		t.Fatalf("read again within %s", accountSync)
	}

	now = now.Add(accountSync)
	dir.calls = nil
	accounts.err = errors.New("keycloak down")
	if code := do(t, h, "GET", "/api/auth/users", "good"); code != http.StatusOK || accounts.reads != 2 {
		t.Fatalf("a failed read must still list what is recorded: %d, reads=%d", code, accounts.reads)
	}
	if len(dir.calls) != 0 {
		t.Fatalf("a failed read changed statuses: %v", dir.calls)
	}

	// Without role_operator the identity provider is never read on request.
	other := &fakeAccounts{}
	r2 := NewResolver(&fakeAuthn{name: "Alice"}, &fakeStore{status: "ACTIVE", grants: []Grant{{Role: "role_review", AppID: "process_fixture"}}}, time.Minute)
	r2.Administer(&fakeDirectory{}, newIDP(nil, nil, other), "")
	if code := do(t, Handler(r2), "GET", "/api/auth/users", "good"); code != http.StatusForbidden || other.reads != 0 {
		t.Fatalf("non-operator: %d, reads=%d", code, other.reads)
	}
}

// The periodic sync runs at once, then every interval, until stopped.
func TestRunAccountSync(t *testing.T) {
	accounts := &fakeAccounts{}
	r := NewResolver(&fakeAuthn{}, &fakeStore{status: "ACTIVE"}, time.Minute)
	r.Administer(&fakeDirectory{}, newIDP(nil, nil, accounts), "")
	ctx, cancel := context.WithCancel(context.Background())
	done := make(chan struct{})
	go func() { r.RunAccountSync(ctx, time.Hour); close(done) }()
	for i := 0; i < 100 && func() bool { r.syncMu.Lock(); defer r.syncMu.Unlock(); return r.synced.IsZero() }(); i++ {
		time.Sleep(10 * time.Millisecond)
	}
	cancel()
	<-done
	if accounts.reads != 1 {
		t.Fatalf("reads = %d, want 1 at start", accounts.reads)
	}
}
