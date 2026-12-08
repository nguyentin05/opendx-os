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

// Package planner generates database DDL and Hasura metadata from validated application manifests.
package planner

import (
	"fmt"
	"slices"
	"sort"
	"strings"

	"github.com/opendx-os/opendx-os/operator/internal/manifest"
)

// GenerateDDL generates the idempotent PostgreSQL DDL required for a validated DXApplication.
//
// Every table gets the system columns id, created_by, version, created_at and
// updated_at, plus org_unit_id when the application declares cap-hr and status
// when the table has a state machine. Database triggers stamp the creator and
// department on insert, bump the version on update and append one audit row per
// change to the application's audit chain, so neither Hasura nor cap-process
// callers can forge them.
//
// All tables are created before any foreign key, so tables of one application
// may reference each other in any order.
func GenerateDDL(app *manifest.DXApplication) (string, error) {
	if err := manifest.Validate(app); err != nil {
		return "", fmt.Errorf("validate manifest before DDL generation: %w", err)
	}

	var sb strings.Builder
	sb.WriteString("-- Auto-generated DDL by dxos-operator. DO NOT EDIT DIRECTLY.\n")
	sb.WriteString("CREATE SCHEMA IF NOT EXISTS domain;\n\n")
	for i := range app.Spec.Tables {
		writeCreateTable(&sb, app, &app.Spec.Tables[i])
	}
	for i := range app.Spec.Tables {
		writeTableRules(&sb, app, &app.Spec.Tables[i])
	}

	// Hasura reads the shared tables the app uses; capability schemas are not
	// otherwise open to it, so it needs USAGE on each schema too.
	schemas := map[string]bool{}
	for _, shared := range SharedTablesRead(app) {
		if schema := ParseTableRef(shared).Schema; !schemas[schema] {
			schemas[schema] = true
			fmt.Fprintf(&sb, "GRANT USAGE ON SCHEMA %s TO dxos_hasura;\n", quoteIdent(schema))
		}
		fmt.Fprintf(&sb, "GRANT SELECT ON %s TO dxos_hasura;\n", quoteTable(shared))
	}

	// Every permission of an application role rechecks current authority inside
	// Hasura's SQL (hasura.go roleAuthority). These are connection grants; no
	// client metadata permission is added for either table.
	if usesRoles(app) {
		if !schemas["core"] {
			schemas["core"] = true
			fmt.Fprintf(&sb, "GRANT USAGE ON SCHEMA %s TO dxos_hasura;\n", quoteIdent("core"))
		}
		sb.WriteString("GRANT SELECT (id, status) ON core.users TO dxos_hasura;\n")
		sb.WriteString("GRANT SELECT (user_id, role_name) ON core.user_roles TO dxos_hasura;\n")
	}

	if usesFilesPredicate(app) {
		// Private-file filters recheck current authority inside Hasura's SQL.
		sb.WriteString("GRANT SELECT (app_id, status) ON core.apps TO dxos_hasura;\n")
		sb.WriteString("GRANT SELECT (cap_id, enabled) ON core.capabilities TO dxos_hasura;\n")
	}

	return sb.String(), nil
}

// usesRoles reports whether the application declares roles of its own. Every
// manifest declares at least one, but the checks that depend on authority rows
// read this so an application without roles emits no grants for them.
func usesRoles(app *manifest.DXApplication) bool {
	return len(app.RoleNames()) > 0
}

// usesFilesPredicate reports whether Hasura evaluates the private-file filter,
// which also needs the application and capability state.
func usesFilesPredicate(app *manifest.DXApplication) bool {
	k := app.Spec.Knowledge
	return slices.Contains(SharedTablesRead(app), "core.files") &&
		k != nil && k.PersonalLibrary != nil && k.PersonalLibrary.Enabled
}

func writeCreateTable(sb *strings.Builder, app *manifest.DXApplication, tbl *manifest.TableDef) {
	fmt.Fprintf(sb, "CREATE TABLE IF NOT EXISTS %s (\n", quoteTable(tbl.Name))
	colDefs := []string{
		`    "id" uuid PRIMARY KEY DEFAULT gen_random_uuid()`,
		`    "created_by" uuid NOT NULL REFERENCES "core"."users"("id")`,
	}
	if tbl.IsChild() {
		colDefs = append(colDefs, fmt.Sprintf("    %s uuid NOT NULL", quoteIdent(tbl.BelongsTo.Column)))
	} else if app.UsesCapability(manifest.CapHR) {
		colDefs = append(colDefs, `    "org_unit_id" uuid NOT NULL REFERENCES "cap_hr"."org_units"("id")`)
	}
	if tbl.IsProcess() {
		colDefs = append(colDefs, fmt.Sprintf(`    "status" text NOT NULL DEFAULT %s`, quoteLiteral(tbl.StateMachine.Initial)))
	}
	colDefs = append(colDefs,
		`    "version" bigint NOT NULL DEFAULT 1 CHECK ("version" > 0)`,
		`    "created_at" timestamptz NOT NULL DEFAULT now()`,
		`    "updated_at" timestamptz NOT NULL DEFAULT now()`,
	)
	for _, col := range tbl.Columns {
		line := fmt.Sprintf("    %s %s", quoteIdent(col.Name), col.Type)
		if !col.Nullable {
			line += " NOT NULL"
		}
		if col.Check != "" {
			line += fmt.Sprintf(" CHECK (%s)", col.Check)
		}
		colDefs = append(colDefs, line)
	}
	sb.WriteString(strings.Join(colDefs, ",\n"))
	sb.WriteString("\n);\n\n")
}

// writeTableRules adds the table's foreign keys, state constraint, indexes,
// triggers and grants. It runs after every table of the application exists.
func writeTableRules(sb *strings.Builder, app *manifest.DXApplication, tbl *manifest.TableDef) {
	table := quoteTable(tbl.Name)
	safeTbl := sanitizeName(strings.TrimPrefix(tbl.Name, "domain."))
	hasHR := app.UsesCapability(manifest.CapHR) && !tbl.IsChild()

	// Foreign keys are added by name so that a column added by an upgrade gets one too.
	for _, fk := range tableForeignKeys(tbl) {
		name := quoteIdent("fk_" + safeTbl + "_" + fk.Column)
		fmt.Fprintf(sb, "DO $$\nBEGIN\n    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conrelid = '%s'::regclass AND conname = %s) THEN\n",
			strings.ReplaceAll(table, "'", "''"), quoteLiteral("fk_"+safeTbl+"_"+fk.Column))
		fmt.Fprintf(sb, "        ALTER TABLE %s ADD CONSTRAINT %s FOREIGN KEY (%s) REFERENCES %s(\"id\") ON DELETE RESTRICT;\n",
			table, name, quoteIdent(fk.Column), quoteTable(fk.References))
		sb.WriteString("    END IF;\nEND $$;\n\n")
	}

	// NaN compares above every number, so it would pass a > check; NOT VALID leaves existing rows untouched.
	for _, col := range tbl.Columns {
		if !strings.HasPrefix(col.Type, "numeric(") {
			continue
		}
		name := quoteIdent("ck_" + safeTbl + "_" + col.Name + "_number")
		fmt.Fprintf(sb, "DO $$\nBEGIN\n    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conrelid = '%s'::regclass AND conname = %s) THEN\n",
			strings.ReplaceAll(table, "'", "''"), quoteLiteral("ck_"+safeTbl+"_"+col.Name+"_number"))
		fmt.Fprintf(sb, "        ALTER TABLE %s ADD CONSTRAINT %s CHECK (%s <> 'NaN') NOT VALID;\n",
			table, name, quoteIdent(col.Name))
		sb.WriteString("    END IF;\nEND $$;\n\n")
	}

	// The allowed states follow the state machine. The constraint is replaced on
	// every apply; the operator refuses beforehand to drop a state still in use.
	indexed := []string{"created_by"}
	if tbl.IsProcess() {
		statusCheck := quoteIdent("ck_" + safeTbl + "_status")
		var states []string
		for _, st := range manifest.States(*tbl.StateMachine) {
			states = append(states, quoteLiteral(st))
		}
		fmt.Fprintf(sb, "ALTER TABLE %s DROP CONSTRAINT IF EXISTS %s;\n", table, statusCheck)
		fmt.Fprintf(sb, "ALTER TABLE %s ADD CONSTRAINT %s CHECK (\"status\" IN (%s));\n\n", table, statusCheck, strings.Join(states, ", "))
		indexed = append(indexed, "status")
	}

	// Indexes back the row filters of the role scopes and the joins along
	// foreign keys inside the application.
	if hasHR {
		indexed = append(indexed, "org_unit_id")
	}
	for _, fk := range tableForeignKeys(tbl) {
		if app.Table(fk.References) != nil {
			indexed = append(indexed, fk.Column)
		}
	}
	for _, col := range indexed {
		fmt.Fprintf(sb, "CREATE INDEX IF NOT EXISTS %s ON %s (%s);\n", quoteIdent("idx_"+safeTbl+"_"+col), table, quoteIdent(col))
	}
	sb.WriteString("\n")

	// BEFORE triggers of one event fire in name order: the creator is stamped
	// before the department is derived from it.
	type trigger struct{ name, timing, fn string }
	triggers := []trigger{{"trg_" + safeTbl + "_10_stamp_owner", "BEFORE INSERT", "core.stamp_record_owner()"}}
	if hasHR {
		triggers = append(triggers, trigger{"trg_" + safeTbl + "_20_stamp_org_unit", "BEFORE INSERT", "cap_hr.stamp_record_org_unit()"})
	}
	auditEvents := "AFTER INSERT OR UPDATE"
	if tbl.IsChild() {
		// A child row changes only while its parent record is editable, and every
		// change increments the parent's version (S04).
		parent := app.Table(tbl.BelongsTo.Table)
		args := []string{quoteLiteral(parent.Name), quoteLiteral(tbl.BelongsTo.Column)}
		if parent.IsProcess() {
			for _, st := range parent.StateMachine.EditableStates {
				args = append(args, quoteLiteral(st))
			}
		}
		triggers = append(triggers,
			trigger{"trg_" + safeTbl + "_15_parent", "BEFORE INSERT OR UPDATE OR DELETE", "core.enforce_parent(" + strings.Join(args, ", ") + ")"},
			trigger{"trg_" + safeTbl + "_80_touch_parent", "AFTER INSERT OR UPDATE OR DELETE", "core.touch_parent(" + strings.Join(args[:2], ", ") + ")"},
		)
		auditEvents = "AFTER INSERT OR UPDATE OR DELETE"
	}
	if len(tbl.Attachments) > 0 {
		// Only files the acting user uploaded to this application may be attached.
		args := []string{quoteLiteral(app.Metadata.Name)}
		for _, at := range tbl.Attachments {
			args = append(args, quoteLiteral(at.Column))
		}
		triggers = append(triggers, trigger{"trg_" + safeTbl + "_25_attachments", "BEFORE INSERT OR UPDATE", "core.enforce_attachments(" + strings.Join(args, ", ") + ")"})
	}
	triggers = append(triggers,
		trigger{"trg_" + safeTbl + "_30_bump_version", "BEFORE UPDATE", "core.bump_domain_record_version()"},
		trigger{"trg_" + safeTbl + "_90_audit", auditEvents, "core.record_domain_audit(" + quoteLiteral(app.Metadata.Name) + ")"},
	)
	sort.SliceStable(triggers, func(i, j int) bool { return triggers[i].name < triggers[j].name })
	for _, t := range triggers {
		fmt.Fprintf(sb, "DROP TRIGGER IF EXISTS %s ON %s;\n", quoteIdent(t.name), table)
		fmt.Fprintf(sb, "CREATE TRIGGER %s\n%s ON %s\nFOR EACH ROW EXECUTE FUNCTION %s;\n\n", quoteIdent(t.name), t.timing, table, t.fn)
	}

	for _, g := range TableGrants(tbl) {
		fmt.Fprintf(sb, "GRANT %s ON %s TO %s;\n", strings.Join(g.Privileges, ", "), table, strings.Join(g.Roles, ", "))
	}
}

// Grant is one GRANT statement the plan issues on an application table.
type Grant struct {
	Privileges []string
	Roles      []string
}

// TableGrants lists every privilege the plan grants on an application table.
// Drift repair treats any other privilege on the table, held by a role other
// than the table owner (PUBLIC included), as drift and revokes it.
//
// Roles are provisioned by platform initialization. Do not grant to ordinary
// callers; Hasura enforces the manifest field and row permissions.
func TableGrants(tbl *manifest.TableDef) []Grant {
	if tbl.IsChild() {
		// Child rows are written through Hasura only; cap-process reads them.
		return []Grant{
			{Privileges: []string{"SELECT", "INSERT", "UPDATE", "DELETE"}, Roles: []string{"dxos_hasura"}},
			{Privileges: []string{"SELECT"}, Roles: []string{"dxos_process", "dxos_reader"}},
		}
	}
	return []Grant{
		{Privileges: []string{"SELECT", "INSERT", "UPDATE"}, Roles: []string{"dxos_hasura", "dxos_process"}},
		{Privileges: []string{"SELECT"}, Roles: []string{"dxos_reader"}},
	}
}

// tableForeignKeys returns the table's foreign keys, the link of a child table
// to its parent first.
func tableForeignKeys(tbl *manifest.TableDef) []manifest.ForeignKeyDef {
	if !tbl.IsChild() {
		return tbl.ForeignKeys
	}
	return append([]manifest.ForeignKeyDef{{Column: tbl.BelongsTo.Column, References: tbl.BelongsTo.Table}}, tbl.ForeignKeys...)
}

// SharedTablesRead lists, in a stable order, the shared tables Hasura reads for
// the application: those named in sharedAccess and foreign keys, and the cap_hr
// tables a department scope traverses.
func SharedTablesRead(app *manifest.DXApplication) []string {
	set := map[string]bool{}
	for _, s := range app.Spec.SharedAccess {
		set[s.Table] = true
	}
	for i := range app.Spec.Tables {
		for _, fk := range tableForeignKeys(&app.Spec.Tables[i]) {
			if app.Table(fk.References) == nil {
				set[fk.References] = true
			}
		}
	}
	if usesDepartmentScope(app) {
		set["cap_hr.org_units"] = true
		set["cap_hr.staff"] = true
	}
	out := make([]string, 0, len(set))
	for t := range set {
		out = append(out, t)
	}
	sort.Strings(out)
	return out
}

func tableUsesDepartmentScope(t *manifest.TableDef) bool {
	for _, rules := range [][]manifest.AccessRule{t.Access.Select, t.Access.Update} {
		for _, r := range rules {
			if r.Scope == manifest.ScopeDepartment {
				return true
			}
		}
	}
	return false
}

func usesDepartmentScope(app *manifest.DXApplication) bool {
	for i := range app.Spec.Tables {
		if tableUsesDepartmentScope(&app.Spec.Tables[i]) {
			return true
		}
	}
	return false
}

func quoteLiteral(s string) string {
	return "'" + strings.ReplaceAll(s, "'", "''") + "'"
}

func quoteIdent(ident string) string {
	return `"` + strings.ReplaceAll(ident, `"`, `""`) + `"`
}

func quoteTable(qualified string) string {
	parts := strings.Split(qualified, ".")
	if len(parts) == 2 {
		return quoteIdent(parts[0]) + "." + quoteIdent(parts[1])
	}
	return quoteIdent(qualified)
}

func sanitizeName(name string) string {
	s := strings.ReplaceAll(name, ".", "_")
	return strings.ReplaceAll(s, "-", "_")
}
