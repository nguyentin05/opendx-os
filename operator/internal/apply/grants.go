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

package apply

import (
	"context"
	"fmt"
	"sort"
	"strings"

	"github.com/lib/pq"

	"github.com/opendx-os/opendx-os/operator/internal/planner"
)

// heldPrivilege is one privilege a role holds on a managed table, read from
// the table's or one column's access list. Role is "PUBLIC" for the PUBLIC
// pseudo-role; Column is empty for a table privilege.
type heldPrivilege struct {
	Table, Column, Role, Privilege string
	Grantable                      bool
}

// grantKey identifies a declared table privilege.
func grantKey(table, role, privilege string) string {
	return table + "|" + role + "|" + privilege
}

// declaredGrants returns the application tables of the plan and the
// privileges the plan grants on them. Shared Core and capability tables are
// not managed here.
func declaredGrants(plan planner.Plan) ([]string, map[string]bool) {
	var tables []string
	want := map[string]bool{}
	for _, app := range plan.Apps {
		for i := range app.Spec.Tables {
			tbl := &app.Spec.Tables[i]
			tables = append(tables, tbl.Name)
			for _, g := range planner.TableGrants(tbl) {
				for _, role := range g.Roles {
					for _, p := range g.Privileges {
						want[grantKey(tbl.Name, role, p)] = true
					}
				}
			}
		}
	}
	sort.Strings(tables)
	return tables, want
}

// compareGrants returns one description per difference between the declared
// and the held privileges, and the statements that remove what the plan does
// not declare. A missing privilege is restored by the plan's own DDL. A
// column privilege the role also holds on the whole table adds nothing and is
// left alone; any other privilege, or a grant option, is revoked.
func compareGrants(want map[string]bool, held []heldPrivilege) (drift []string, revokes []string) {
	have := map[string]bool{}
	seen := map[string]bool{}
	for _, h := range held {
		if h.Column == "" && h.Role != "PUBLIC" {
			have[grantKey(h.Table, h.Role, h.Privilege)] = true
		}
		target := h.Privilege + " on " + h.Table
		if h.Column != "" {
			target = h.Privilege + " (" + h.Column + ") on " + h.Table
		}
		var stmt, desc string
		switch {
		case !want[grantKey(h.Table, h.Role, h.Privilege)]:
			// Revoking on the table also revokes the privilege on every column.
			stmt = fmt.Sprintf("REVOKE %s ON %s FROM %s CASCADE", h.Privilege, quoteTable(h.Table), quoteRole(h.Role))
			desc = fmt.Sprintf("excess grant %s to %s", target, h.Role)
		case h.Grantable:
			stmt = fmt.Sprintf("REVOKE GRANT OPTION FOR %s ON %s FROM %s CASCADE", h.Privilege, quoteTable(h.Table), quoteRole(h.Role))
			desc = fmt.Sprintf("excess grant option for %s to %s", target, h.Role)
		default:
			continue
		}
		drift = append(drift, desc)
		if !seen[stmt] {
			seen[stmt] = true
			revokes = append(revokes, stmt)
		}
	}
	for key := range want {
		if !have[key] {
			parts := strings.SplitN(key, "|", 3)
			drift = append(drift, fmt.Sprintf("grant %s on %s to %s is missing", parts[2], parts[0], parts[1]))
		}
	}
	sort.Strings(drift)
	sort.Strings(revokes)
	return drift, revokes
}

// heldPrivilegesSQL reads every privilege on the named tables and their
// columns that a role other than the table owner holds (grantee 0 is PUBLIC).
const heldPrivilegesSQL = `
WITH managed AS (
    SELECT c.oid, n.nspname || '.' || c.relname AS name, c.relowner, c.relacl
      FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
     WHERE n.nspname || '.' || c.relname = ANY($1)
), held AS (
    SELECT m.name, '' AS col, a.grantee, a.privilege_type, a.is_grantable
      FROM managed m, aclexplode(m.relacl) a
     WHERE a.grantee <> m.relowner
    UNION ALL
    SELECT m.name, att.attname::text, a.grantee, a.privilege_type, a.is_grantable
      FROM managed m
      JOIN pg_attribute att ON att.attrelid = m.oid AND att.attnum > 0 AND NOT att.attisdropped,
           aclexplode(att.attacl) a
     WHERE a.grantee <> m.relowner
)
SELECT name, col, CASE WHEN grantee = 0 THEN 'PUBLIC' ELSE pg_get_userbyid(grantee)::text END,
       privilege_type, is_grantable
  FROM held`

func (r *Runner) heldPrivileges(ctx context.Context, tables []string) ([]heldPrivilege, error) {
	rows, err := r.db.QueryContext(ctx, heldPrivilegesSQL, pq.Array(tables))
	if err != nil {
		return nil, fmt.Errorf("read table privileges: %w", err)
	}
	defer func() { _ = rows.Close() }()
	var held []heldPrivilege
	for rows.Next() {
		var h heldPrivilege
		if err := rows.Scan(&h.Table, &h.Column, &h.Role, &h.Privilege, &h.Grantable); err != nil {
			return nil, err
		}
		held = append(held, h)
	}
	return held, rows.Err()
}

// grantDrift compares the privileges on the plan's application tables with
// the plan, in both directions. It returns the differences and the REVOKE
// statements for privileges the plan does not declare. Without a database
// there is nothing to compare.
func (r *Runner) grantDrift(ctx context.Context, plan planner.Plan) ([]string, []string, error) {
	if r.db == nil {
		return nil, nil, nil
	}
	tables, want := declaredGrants(plan)
	if len(tables) == 0 {
		return nil, nil, nil
	}
	held, err := r.heldPrivileges(ctx, tables)
	if err != nil {
		return nil, nil, err
	}
	drift, revokes := compareGrants(want, held)
	return drift, revokes, nil
}

// revokeUndeclaredGrants removes the privileges on the plan's application
// tables that the plan does not declare. It runs after the plan's DDL, which
// grants the declared ones.
func (r *Runner) revokeUndeclaredGrants(ctx context.Context, plan planner.Plan) error {
	_, revokes, err := r.grantDrift(ctx, plan)
	if err != nil {
		return err
	}
	for _, stmt := range revokes {
		if _, err := r.db.ExecContext(ctx, stmt); err != nil {
			return fmt.Errorf("revoke undeclared privilege: %w", err)
		}
	}
	return nil
}

// Drift compares the installation with the plan: Hasura metadata (tables,
// relationships and permissions) and the PostgreSQL privileges on the
// application tables, in both directions. It returns one description per
// difference; an empty result means nothing needs to be written. Run repairs
// every difference it reports.
func (r *Runner) Drift(ctx context.Context, plan planner.Plan) ([]string, error) {
	drift, err := r.MetadataDrift(ctx, plan)
	if err != nil {
		return nil, err
	}
	grants, _, err := r.grantDrift(ctx, plan)
	if err != nil {
		return nil, err
	}
	drift = append(drift, grants...)
	sort.Strings(drift)
	return drift, nil
}

func quoteRole(role string) string {
	if role == "PUBLIC" {
		return role
	}
	return pq.QuoteIdentifier(role)
}
