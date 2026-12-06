// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 DX-OS Open-Core Contributors

package identity

import (
	"context"
	"database/sql"
	"errors"
	"strings"

	"github.com/opendx-os/opendx-os/capabilities/internal/authz"
)

// The roles a migration never copies: role_workflow belongs to a service
// account that is not a Keycloak user, and role_member is held by everyone
// through the realm default roles. Accounts whose email ends in
// serviceDomain are platform services, not Keycloak users.
const (
	workflowRole  = "role_workflow"
	memberRole    = "role_member"
	serviceDomain = "@dxos.internal"
)

// Assignment is one core.user_roles row with the user's email.
type Assignment struct {
	UserID string
	Email  string
	Role   string
}

// migratable reports whether an assignment is copied to Keycloak.
func migratable(a Assignment) bool {
	if a.Role == workflowRole || a.Role == memberRole {
		return false
	}
	return !strings.HasSuffix(strings.ToLower(a.Email), serviceDomain)
}

// RoleAssignments lists the role assignments to migrate.
type RoleAssignments interface {
	Assignments(ctx context.Context) ([]Assignment, error)
}

// RoleMapper reads who holds a role and writes a mapping. KeycloakAdmin does
// both.
type RoleMapper interface {
	RoleMembers(ctx context.Context, role string) ([]string, error)
	MapRole(ctx context.Context, userID, role string) error
}

// RoleMigration copies the platform's role assignments into the identity
// provider. The database stays the record until the mirror converges; this is
// a one-time backfill, so re-running it adds nothing.
type RoleMigration struct {
	Assignments RoleAssignments
	Mappings    RoleMapper
}

// RoleMigrationReport counts what a migration found or changed.
type RoleMigrationReport struct {
	AlreadyMapped   int
	ToAdd           int
	Added           int
	UnknownUser     int
	RoleUnavailable int
}

// planRoleMigration returns the assignments that still need a mapping, and how
// many are already mapped or cannot be mapped because Keycloak has no such
// role. members maps a role to the ids that hold it directly; unavailable holds
// the roles Keycloak does not know.
func planRoleMigration(assignments []Assignment, members map[string]map[string]bool, unavailable map[string]bool) (toAdd []Assignment, already, roleUnavailable int) {
	for _, a := range assignments {
		if !migratable(a) {
			continue
		}
		switch {
		case unavailable[a.Role]:
			roleUnavailable++
		case members[a.Role][strings.ToLower(a.UserID)]:
			already++
		default:
			toAdd = append(toAdd, a)
		}
	}
	return toAdd, already, roleUnavailable
}

// Run reads the assignments, compares them with Keycloak, and with apply set
// writes the missing mappings. Counts are returned; nothing else is printed.
func (m *RoleMigration) Run(ctx context.Context, apply bool) (RoleMigrationReport, error) {
	var report RoleMigrationReport
	assignments, err := m.Assignments.Assignments(ctx)
	if err != nil {
		return report, err
	}
	members := map[string]map[string]bool{}
	unavailable := map[string]bool{}
	for _, a := range assignments {
		if !migratable(a) || unavailable[a.Role] {
			continue
		}
		if _, read := members[a.Role]; read {
			continue
		}
		ids, err := m.Mappings.RoleMembers(ctx, a.Role)
		if errors.Is(err, authz.ErrRoleUnavailable) {
			unavailable[a.Role] = true
			continue
		}
		if err != nil {
			return report, err
		}
		held := make(map[string]bool, len(ids))
		for _, id := range ids {
			held[strings.ToLower(id)] = true
		}
		members[a.Role] = held
	}

	toAdd, already, roleUnavailable := planRoleMigration(assignments, members, unavailable)
	report.AlreadyMapped, report.ToAdd, report.RoleUnavailable = already, len(toAdd), roleUnavailable
	if !apply {
		return report, nil
	}
	for _, a := range toAdd {
		switch err := m.Mappings.MapRole(ctx, a.UserID, a.Role); {
		case err == nil:
			report.Added++
		case errors.Is(err, authz.ErrUnknownUser):
			report.UnknownUser++
		case errors.Is(err, authz.ErrRoleUnavailable):
			unavailable[a.Role] = true
			report.RoleUnavailable++
		default:
			return report, err
		}
	}
	return report, nil
}

// PostgresAssignments reads core.user_roles with each user's email.
type PostgresAssignments struct{ DB *sql.DB }

// Assignments implements RoleAssignments.
func (s PostgresAssignments) Assignments(ctx context.Context) ([]Assignment, error) {
	rows, err := s.DB.QueryContext(ctx, `
		SELECT ur.user_id::text, u.email, ur.role_name
		  FROM core.user_roles ur
		  JOIN core.users u ON u.id = ur.user_id
		 ORDER BY ur.role_name, u.email`)
	if err != nil {
		return nil, err
	}
	defer func() { _ = rows.Close() }()
	var assignments []Assignment
	for rows.Next() {
		var a Assignment
		if err := rows.Scan(&a.UserID, &a.Email, &a.Role); err != nil {
			return nil, err
		}
		assignments = append(assignments, a)
	}
	return assignments, rows.Err()
}
