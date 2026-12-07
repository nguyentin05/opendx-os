// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 DX-OS Open-Core Contributors

package authz

import (
	"context"
	"strings"
	"time"

	"github.com/opendx-os/opendx-os/capabilities/internal/auth"
)

// Person is one account of the identity provider.
type Person struct {
	auth.Principal
	Enabled bool
	// Service marks a client's service account: it counts as present, but is
	// not a person to mirror.
	Service bool
}

// Accounts reads the people of the identity provider, which holds every
// account (ADR 0017): an operator creates them through dxos-identity or in
// Keycloak, or Keycloak federates them from a directory.
type Accounts interface {
	// List returns every account of the realm, or an error when it could not
	// read all of them: a partial list must never disable anyone.
	List(ctx context.Context) ([]Person, error)
}

// accountSync is the least time between two reads of the identity provider
// on request.
const accountSync = 10 * time.Second

// RunAccountSync mirrors the identity provider every interval until ctx ends:
// one read of its accounts drives both the account and the role mirror.
func (r *Resolver) RunAccountSync(ctx context.Context, interval time.Duration) {
	ticker := time.NewTicker(interval)
	defer ticker.Stop()
	for {
		if people, ok := r.syncAccounts(ctx, true); ok {
			r.mirrorRoleAssignments(ctx, people)
		}
		select {
		case <-ctx.Done():
			return
		case <-ticker.C:
		}
	}
}

// SyncAccounts mirrors the identity provider's accounts on request, at most
// once per accountSync.
func (r *Resolver) SyncAccounts(ctx context.Context) {
	r.syncAccounts(ctx, false)
}

// syncAccounts mirrors the identity provider into core.users: every person is
// recorded as their first sign-in would record them, and their status follows
// the identity provider. Accounts missing from a complete read are disabled;
// platform service accounts are never touched (the database refuses it).
// Failures are logged and the recorded state stays. It returns the accounts
// read, if it read them.
func (r *Resolver) syncAccounts(ctx context.Context, force bool) ([]Person, bool) {
	if r.directory == nil {
		return nil, false
	}
	r.syncMu.Lock()
	defer r.syncMu.Unlock()
	if !force && !r.synced.IsZero() && r.now().Sub(r.synced) < accountSync {
		return nil, false
	}
	r.synced = r.now()
	people, err := r.idp.List(ctx)
	if err != nil {
		logf("reading the identity provider's accounts failed: %v", err)
		return nil, false
	}
	present := make(map[string]bool, len(people))
	changed := false
	for _, p := range people {
		present[strings.ToLower(p.Subject)] = true
		if p.Service || p.Email == "" {
			continue
		}
		if _, err := r.store.Mirror(ctx, p.Principal); err != nil {
			logf("mirroring account %s failed: %v", p.Subject, err)
			continue
		}
		if moved, err := r.directory.MirrorStatus(ctx, p.Subject, p.Enabled); err != nil {
			logf("mirroring the status of account %s failed: %v", p.Subject, err)
		} else if moved {
			changed = true
			r.forget(p.Subject)
		}
	}
	recorded, err := r.directory.UserIDs(ctx)
	if err != nil {
		logf("listing recorded accounts failed: %v", err)
		return people, true
	}
	for _, id := range recorded {
		if present[strings.ToLower(id)] {
			continue
		}
		if moved, err := r.directory.MirrorStatus(ctx, id, false); err != nil {
			logf("disabling deleted account %s failed: %v", id, err)
		} else if moved {
			changed = true
			r.forget(id)
		}
	}
	if changed {
		logf("account status follows the identity provider (%d accounts read)", len(people))
	}
	return people, true
}
