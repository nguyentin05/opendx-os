// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 DX-OS Open-Core Contributors

package identity

import (
	"context"
	"errors"
	"fmt"
	"testing"

	"github.com/opendx-os/opendx-os/capabilities/internal/authz"
)

type fakeAssignments struct {
	rows []Assignment
	err  error
}

func (f fakeAssignments) Assignments(context.Context) ([]Assignment, error) { return f.rows, f.err }

// fakeMapper records added mappings and answers RoleMembers from a fixed set.
type fakeMapper struct {
	members     map[string]map[string]bool
	unavailable map[string]bool
	added       []string
	unknown     map[string]bool
	err         error
}

func (f *fakeMapper) RoleMembers(_ context.Context, role string) ([]string, error) {
	if f.err != nil {
		return nil, f.err
	}
	if f.unavailable[role] {
		return nil, authz.ErrRoleUnavailable
	}
	var ids []string
	for id := range f.members[role] {
		ids = append(ids, id)
	}
	return ids, nil
}

func (f *fakeMapper) MapRole(_ context.Context, user, role string) error {
	if f.err != nil {
		return f.err
	}
	if f.unknown[user] {
		return authz.ErrUnknownUser
	}
	if f.unavailable[role] {
		return authz.ErrRoleUnavailable
	}
	f.added = append(f.added, user+" "+role)
	return nil
}

func assignments() []Assignment {
	return []Assignment{
		{UserID: aliceID, Email: "alice@example.test", Role: "role_review"},
		{UserID: bobID, Email: "bob@example.test", Role: "role_review"},
		{UserID: aliceID, Email: "alice@example.test", Role: "role_auditor"},
		{UserID: aliceID, Email: "alice@example.test", Role: workflowRole},
		{UserID: aliceID, Email: "alice@example.test", Role: memberRole},
		{UserID: serviceID, Email: "workflow@dxos.internal", Role: "role_review"},
	}
}

const (
	aliceID   = "44444444-4444-4444-8444-444444444444"
	bobID     = "55555555-5555-4555-8555-555555555555"
	serviceID = "22222222-2222-4222-8222-000000000005"
)

func TestPlanSkipsReservedAndServiceAccounts(t *testing.T) {
	members := map[string]map[string]bool{
		"role_review":  {aliceID: true},
		"role_auditor": {},
	}
	toAdd, already, roleUnavailable := planRoleMigration(assignments(), members, map[string]bool{})
	if already != 1 || roleUnavailable != 0 {
		t.Fatalf("already=%d roleUnavailable=%d", already, roleUnavailable)
	}
	// Only bob's role_review and alice's role_auditor remain: the workflow and
	// member rows and the @dxos.internal account are never migrated.
	if fmt.Sprint(toAdd) != fmt.Sprint([]Assignment{
		{UserID: bobID, Email: "bob@example.test", Role: "role_review"},
		{UserID: aliceID, Email: "alice@example.test", Role: "role_auditor"},
	}) {
		t.Fatalf("toAdd = %v", toAdd)
	}
}

func TestMigrationDryRunAddsNothing(t *testing.T) {
	mapper := &fakeMapper{members: map[string]map[string]bool{"role_review": {aliceID: true}}}
	migration := RoleMigration{Assignments: fakeAssignments{rows: assignments()}, Mappings: mapper}
	report, err := migration.Run(context.Background(), false)
	if err != nil {
		t.Fatal(err)
	}
	if report.AlreadyMapped != 1 || report.ToAdd != 2 || report.Added != 0 || len(mapper.added) != 0 {
		t.Fatalf("dry run = %+v, added=%v", report, mapper.added)
	}
}

func TestMigrationApplyAddsThenIsIdempotent(t *testing.T) {
	mapper := &fakeMapper{members: map[string]map[string]bool{"role_review": {aliceID: true}}}
	migration := RoleMigration{Assignments: fakeAssignments{rows: assignments()}, Mappings: mapper}
	report, err := migration.Run(context.Background(), true)
	if err != nil {
		t.Fatal(err)
	}
	if report.Added != 2 || len(mapper.added) != 2 {
		t.Fatalf("apply = %+v, added=%v", report, mapper.added)
	}
	// A second apply, against the mappings now present, adds nothing.
	mapper.members["role_review"][bobID] = true
	mapper.members["role_auditor"] = map[string]bool{aliceID: true}
	mapper.added = nil
	report, err = migration.Run(context.Background(), true)
	if err != nil {
		t.Fatal(err)
	}
	if report.ToAdd != 0 || report.Added != 0 || len(mapper.added) != 0 {
		t.Fatalf("second apply = %+v, added=%v", report, mapper.added)
	}
}

func TestMigrationCountsUnknownUserAndUnavailableRole(t *testing.T) {
	mapper := &fakeMapper{
		members:     map[string]map[string]bool{"role_review": {}},
		unavailable: map[string]bool{"role_auditor": true},
		unknown:     map[string]bool{bobID: true},
	}
	migration := RoleMigration{Assignments: fakeAssignments{rows: assignments()}, Mappings: mapper}
	report, err := migration.Run(context.Background(), true)
	if err != nil {
		t.Fatal(err)
	}
	if report.UnknownUser != 1 || report.RoleUnavailable != 1 || report.Added != 1 {
		t.Fatalf("report = %+v", report)
	}
}

func TestMigrationPropagatesReadAndWriteFailures(t *testing.T) {
	broken := &fakeMapper{members: map[string]map[string]bool{"role_review": {}}, err: errors.New("keycloak down")}
	migration := RoleMigration{Assignments: fakeAssignments{rows: assignments()}, Mappings: broken}
	if _, err := migration.Run(context.Background(), false); err == nil {
		t.Fatal("a failed read must fail the migration")
	}
	unreadable := RoleMigration{Assignments: fakeAssignments{err: errors.New("db down")}, Mappings: broken}
	if _, err := unreadable.Run(context.Background(), true); err == nil {
		t.Fatal("a failed assignment read must fail the migration")
	}
}
