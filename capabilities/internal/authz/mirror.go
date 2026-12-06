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
	"errors"
	"fmt"
	"slices"
	"strings"
	"time"

	"github.com/lib/pq"
)

// Role assignments live in Keycloak (ADR 0016) and core.user_roles is their
// one-way mirror. The mirror runs on the account sync ticker: both modes
// compare, and only MirrorApply writes.
const (
	// MirrorShadow reports the differences and writes nothing.
	MirrorShadow = "webhook-shadow"
	// MirrorApply writes the differences through core.mirror_user_roles.
	MirrorApply = "jwt"
	// mirrorExamples bounds the examples carried in a report.
	mirrorExamples = 5
)

// ParseAuthMode reads the single switch AUTH_MODE. Unset means MirrorShadow;
// every other value is refused, so a mistyped mode cannot silently disable
// the mirror.
func ParseAuthMode(value string) (string, error) {
	switch value {
	case "", MirrorShadow:
		return MirrorShadow, nil
	case MirrorApply:
		return MirrorApply, nil
	}
	return "", fmt.Errorf("AUTH_MODE must be empty, %q or %q (got %q)", MirrorShadow, MirrorApply, value)
}

// RoleDirectory reads role assignments and role definitions from the
// identity provider.
type RoleDirectory interface {
	// RoleMembers returns the ids of the users who hold the client role
	// directly; ErrRoleUnavailable means Keycloak does not know the role.
	RoleMembers(ctx context.Context, role string) ([]string, error)
	// ClientRoles returns every client role of the runtime client. A name
	// that does not start with role_ is foreign and is reported as unhealthy.
	ClientRoles(ctx context.Context) ([]string, error)
}

// MirrorStore is the platform database side of the role mirror.
type MirrorStore interface {
	// RoleNames returns every role that exists in core.roles, except the ones
	// the mirror never touches (role_workflow and role_member).
	RoleNames(ctx context.Context) ([]string, error)
	// UserIDs returns the id of every recorded account.
	UserIDs(ctx context.Context) ([]string, error)
	// RecordedAssignments returns role name -> user ids from core.user_roles,
	// with the same exclusions.
	RecordedAssignments(ctx context.Context) (map[string][]string, error)
	// MirrorRoles makes the user's rows equal to roles in core.user_roles.
	MirrorRoles(ctx context.Context, user string, roles []string) error
}

// mirrorExcluded roles are never part of the mirror: role_workflow belongs to
// the workflow service account, and role_member is held by everyone through
// the realm default roles (ADR 0016).
var mirrorExcluded = map[string]bool{workflowRole: true, memberRole: true}

// mirrored reports whether role is part of the mirror.
func mirrored(role string) bool { return !mirrorExcluded[role] }

// MirrorExample is one assignment the mirror would grant or revoke.
type MirrorExample struct {
	User   string `json:"user"`
	Role   string `json:"role"`
	Action string `json:"action"`
}

// MirrorReport is the outcome of the last role mirror run.
type MirrorReport struct {
	Mode      string          `json:"mode"`
	ToGrant   int             `json:"to_grant"`
	ToRevoke  int             `json:"to_revoke"`
	Applied   bool            `json:"applied"`
	Examples  []MirrorExample `json:"examples,omitempty"`
	CheckedAt *time.Time      `json:"checked_at,omitempty"`
	// ForeignRoles are client roles of the runtime client whose names do not
	// match the platform's naming rule; they are deleted by the operator.
	ForeignRoles []string `json:"foreign_roles,omitempty"`
}

// MirrorAssignments turns role mirroring on. mode is MirrorShadow or
// MirrorApply; main refuses any other value before calling this.
func (r *Resolver) MirrorAssignments(roles RoleDirectory, store MirrorStore, mode string) {
	r.mirrorer, r.mirrorStore, r.mirrorMode = roles, store, mode
}

// roleMirror is nil unless MirrorAssignments was called.
func (r *Resolver) roleMirror() (RoleDirectory, MirrorStore, string, bool) {
	if r.mirrorer == nil || r.mirrorStore == nil {
		return nil, nil, "", false
	}
	return r.mirrorer, r.mirrorStore, r.mirrorMode, true
}

// MirrorRoleAssignments compares Keycloak's role assignments with
// core.user_roles. In MirrorShadow it reports; in MirrorApply it writes the
// difference through core.mirror_user_roles and drops the changed users'
// cached grants. Failures are logged and the previous report stays.
func (r *Resolver) MirrorRoleAssignments(ctx context.Context) {
	roles, store, mode, ok := r.roleMirror()
	if !ok {
		return
	}
	report, err := r.mirrorDiff(ctx, roles, store, mode)
	if err != nil {
		logf("role mirror failed: %v", err)
		return
	}
	r.mirrorMu.Lock()
	r.mirrorReport = &report
	r.mirrorMu.Unlock()

	switch {
	case len(report.ForeignRoles) > 0:
		logf("the identity provider has client roles that are not platform roles: %s", strings.Join(report.ForeignRoles, ", "))
	case report.ToGrant > 0 || report.ToRevoke > 0:
		logf("role mirror (%s): to grant %d, to revoke %d", mode, report.ToGrant, report.ToRevoke)
		for _, e := range report.Examples {
			logf("role mirror (%s): %s %s for user %s", mode, e.Action, e.Role, e.User)
		}
	}
}

// MirrorHealth returns the last report, so /healthz can show it.
func (r *Resolver) MirrorHealth() (MirrorReport, bool) {
	r.mirrorMu.Lock()
	defer r.mirrorMu.Unlock()
	if r.mirrorReport == nil {
		return MirrorReport{}, false
	}
	return *r.mirrorReport, true
}

// mirrorDiff computes the difference and, in MirrorApply, applies it.
func (r *Resolver) mirrorDiff(ctx context.Context, roles RoleDirectory, store MirrorStore, mode string) (MirrorReport, error) {
	report := MirrorReport{Mode: mode, Applied: mode == MirrorApply}
	names, err := store.RoleNames(ctx)
	if err != nil {
		return report, err
	}
	ids, err := store.UserIDs(ctx)
	if err != nil {
		return report, err
	}
	present := make(map[string]bool, len(ids))
	for _, id := range ids {
		present[strings.ToLower(id)] = true
	}
	recorded, err := store.RecordedAssignments(ctx)
	if err != nil {
		return report, err
	}
	// The users the identity provider knows. core.users also holds platform
	// service principals and fixture-only accounts that never sign in; their
	// rows stay SQL-only and are never reconciled against the provider. A user
	// the provider lists among a client role's members is known even when the
	// account directory is not wired.
	known, haveAccounts, err := r.knownAccounts(ctx)
	if err != nil {
		return report, err
	}

	desired := make(map[string]map[string]bool)
	checked := make([]string, 0, len(names))
	inRoleList := make(map[string]bool)
	for _, role := range names {
		if !mirrored(role) {
			continue
		}
		members, err := roles.RoleMembers(ctx, role)
		if errors.Is(err, ErrRoleUnavailable) {
			// The operator has not copied the definition yet. Skip the role
			// instead of revoking assignments the platform cannot confirm.
			logf("role mirror: the identity provider does not know %s yet; skipped", role)
			continue
		}
		if err != nil {
			return report, err
		}
		checked = append(checked, role)
		for _, id := range members {
			id = strings.ToLower(id)
			inRoleList[id] = true
			if !present[id] {
				continue
			}
			if desired[id] == nil {
				desired[id] = map[string]bool{}
			}
			desired[id][role] = true
		}
	}
	// A user is reconciled only when the identity provider knows the account:
	// the account directory lists it, or it appears in a client role's
	// membership. Without the directory, fall back to every recorded account so
	// behaviour is unchanged where the directory is not wired.
	reconcilable := func(id string) bool {
		if known[id] || inRoleList[id] {
			return true
		}
		return !haveAccounts && present[id]
	}

	current := make(map[string]map[string]bool)
	// Skipped rows stay as they are: a role Keycloak cannot confirm, or a user
	// Keycloak does not know, must not be revoked on the strength of a read.
	skipped := make(map[string]map[string]bool)
	for role, users := range recorded {
		if !mirrored(role) {
			continue
		}
		target := current
		if !slices.Contains(checked, role) {
			// A role core.roles no longer knows is outside the mirror's reach.
			if !slices.Contains(names, role) {
				continue
			}
			target = skipped
		}
		for _, id := range users {
			id = strings.ToLower(id)
			row := target
			if !reconcilable(id) {
				row = skipped
			}
			if row[id] == nil {
				row[id] = map[string]bool{}
			}
			row[id][role] = true
		}
	}

	grants, revokes := compareAssignments(desired, current)
	report.ToGrant, report.ToRevoke = len(grants), len(revokes)
	report.Examples = examples(grants, revokes)

	clientRoles, err := roles.ClientRoles(ctx)
	if err != nil {
		return report, err
	}
	for _, name := range clientRoles {
		if !roleName.MatchString(name) {
			report.ForeignRoles = append(report.ForeignRoles, name)
		}
	}

	now := r.now().UTC()
	report.CheckedAt = &now
	if mode != MirrorApply {
		return report, nil
	}
	for _, user := range sortedUnion(desired, current) {
		if sameSet(desired[user], current[user]) {
			continue
		}
		// Carry the rows a failed read could not confirm, so the database
		// function leaves them alone.
		if err := store.MirrorRoles(ctx, user, sortedUnion(desired[user], skipped[user])); err != nil {
			return report, fmt.Errorf("mirroring roles of user %s: %w", user, err)
		}
		r.forget(user)
	}
	return report, nil
}

// knownAccounts returns the accounts the identity provider knows and whether
// that list is available. It is only available when MirrorAccounts wired the
// account directory. A user the provider lists among a client role's members
// counts as known even without the directory, but a real account that holds no
// client role is only known through it.
func (r *Resolver) knownAccounts(ctx context.Context) (map[string]bool, bool, error) {
	if r.accounts == nil {
		return nil, false, nil
	}
	people, err := r.accounts.List(ctx)
	if err != nil {
		return nil, false, err
	}
	known := make(map[string]bool, len(people))
	for _, p := range people {
		known[strings.ToLower(p.Subject)] = true
	}
	return known, true, nil
}

// compareAssignments lists the assignments to grant and to revoke, sorted by
// user and role so a report is stable.
func compareAssignments(desired, current map[string]map[string]bool) (grants, revokes []MirrorExample) {
	for _, user := range sortedUnion(desired, current) {
		for _, role := range sortedKeys(desired[user]) {
			if !current[user][role] {
				grants = append(grants, MirrorExample{User: user, Role: role, Action: "grant"})
			}
		}
		for _, role := range sortedKeys(current[user]) {
			if !desired[user][role] {
				revokes = append(revokes, MirrorExample{User: user, Role: role, Action: "revoke"})
			}
		}
	}
	return grants, revokes
}

// examples returns at most mirrorExamples entries, grants first.
func examples(grants, revokes []MirrorExample) []MirrorExample {
	all := append(append([]MirrorExample{}, grants...), revokes...)
	if len(all) > mirrorExamples {
		all = all[:mirrorExamples]
	}
	return all
}

// sortedKeys returns the sorted keys of a map.
func sortedKeys[V any](m map[string]V) []string {
	keys := make([]string, 0, len(m))
	for k := range m {
		keys = append(keys, k)
	}
	slices.Sort(keys)
	return keys
}

// sortedUnion returns the sorted keys of both maps.
func sortedUnion[V any](a, b map[string]V) []string {
	seen := make(map[string]bool, len(a)+len(b))
	for k := range a {
		seen[k] = true
	}
	for k := range b {
		seen[k] = true
	}
	return sortedKeys(seen)
}

func sameSet(a, b map[string]bool) bool {
	if len(a) != len(b) {
		return false
	}
	for k := range a {
		if !b[k] {
			return false
		}
	}
	return true
}

// RoleNames implements MirrorStore.
func (s PostgresStore) RoleNames(ctx context.Context) ([]string, error) {
	rows, err := s.DB.QueryContext(ctx, `
		SELECT name FROM core.roles
		 WHERE name NOT IN ('role_workflow', 'role_member')
		 ORDER BY name`)
	if err != nil {
		return nil, err
	}
	defer func() { _ = rows.Close() }()
	names := []string{}
	for rows.Next() {
		var name string
		if err := rows.Scan(&name); err != nil {
			return nil, err
		}
		names = append(names, name)
	}
	return names, rows.Err()
}

// RecordedAssignments implements MirrorStore.
func (s PostgresStore) RecordedAssignments(ctx context.Context) (map[string][]string, error) {
	rows, err := s.DB.QueryContext(ctx, `
		SELECT ur.role_name, ur.user_id::text
		  FROM core.user_roles ur
		  JOIN core.users u ON u.id = ur.user_id
		 WHERE ur.role_name NOT IN ('role_workflow', 'role_member')
		 ORDER BY ur.role_name, ur.user_id`)
	if err != nil {
		return nil, err
	}
	defer func() { _ = rows.Close() }()
	recorded := map[string][]string{}
	for rows.Next() {
		var role, user string
		if err := rows.Scan(&role, &user); err != nil {
			return nil, err
		}
		recorded[role] = append(recorded[role], user)
	}
	return recorded, rows.Err()
}

// MirrorRoles implements MirrorStore.
func (s PostgresStore) MirrorRoles(ctx context.Context, user string, roles []string) error {
	_, err := s.DB.ExecContext(ctx, `SELECT core.mirror_user_roles($1, $2)`, user, pq.Array(roles))
	return err
}
