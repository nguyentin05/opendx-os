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

package planner

import (
	"fmt"
	"maps"
	"slices"
	"strings"

	"github.com/opendx-os/opendx-os/operator/internal/manifest"
)

// HasuraMetadataPayload represents an operation for Hasura /v1/metadata endpoint.
type HasuraMetadataPayload struct {
	Type string `json:"type"`
	Args any    `json:"args"`
}

// TableRef points to a schema-qualified table in Hasura.
type TableRef struct {
	Schema string `json:"schema"`
	Name   string `json:"name"`
}

// ParseTableRef converts "domain.foo" or "core.bar" into TableRef.
func ParseTableRef(name string) TableRef {
	parts := strings.Split(name, ".")
	if len(parts) == 2 {
		return TableRef{Schema: parts[0], Name: parts[1]}
	}
	return TableRef{Schema: "public", Name: name}
}

// Session filters for the role scopes. A department filter walks from the
// record to its department and on to the department's staff, so a caller sees
// the record when they are staff of the record's department.
var (
	ownFilter        = map[string]any{"created_by": map[string]any{"_eq": "X-Hasura-User-Id"}}
	departmentFilter = map[string]any{"org_unit": map[string]any{"staff": map[string]any{"user_id": map[string]any{"_eq": "X-Hasura-User-Id"}}}}
)

// ScopeFilter returns the Hasura row filter of a role scope; organization scope
// has no filter.
func ScopeFilter(scope string) map[string]any {
	switch scope {
	case manifest.ScopeOwn:
		return ownFilter
	case manifest.ScopeDepartment:
		return departmentFilter
	default:
		return nil
	}
}

// GenerateHasuraOperations generates metadata API commands to track tables,
// configure relationships and set permissions. Relationships come before
// permissions because department filters traverse them.
func GenerateHasuraOperations(app *manifest.DXApplication) ([]HasuraMetadataPayload, error) {
	if err := manifest.Validate(app); err != nil {
		return nil, fmt.Errorf("validate manifest before Hasura generation: %w", err)
	}

	var ops []HasuraMetadataPayload

	// 1. Track the domain tables, the shared tables they read, and the tables
	// its permission predicates inspect. Authority tables are tracked without
	// granting clients direct access to them.
	tracked := map[TableRef]bool{}
	track := func(ref TableRef) {
		if !tracked[ref] {
			tracked[ref] = true
			ops = append(ops, trackTable(ref))
		}
	}
	for i := range app.Spec.Tables {
		track(ParseTableRef(app.Spec.Tables[i].Name))
	}
	for _, t := range SharedTablesRead(app) {
		track(ParseTableRef(t))
	}
	if usesRoles(app) {
		// Every permission of an application role rechecks current authority
		// inside Hasura's SQL.
		track(TableRef{Schema: "core", Name: "users"})
		track(TableRef{Schema: "core", Name: "user_roles"})
	}
	if slices.Contains(SharedTablesRead(app), "core.files") {
		// The OWNER_ONLY live predicate also reads the application and
		// capability state.
		track(TableRef{Schema: "core", Name: "apps"})
		track(TableRef{Schema: "core", Name: "capabilities"})
	}

	// 2. Relationships along foreign keys (to shared tables and to other tables
	// of the application) and from a record to its department.
	for i := range app.Spec.Tables {
		tbl := &app.Spec.Tables[i]
		ref := ParseTableRef(tbl.Name)
		for _, fk := range tableForeignKeys(tbl) {
			remote := ParseTableRef(fk.References)
			ops = append(ops,
				relationship("pg_create_object_relationship", ref, strings.TrimSuffix(fk.Column, "_id"), remote, map[string]string{fk.Column: "id"}),
				relationship("pg_create_array_relationship", remote, ref.Name+"_by_"+fk.Column, ref, map[string]string{"id": fk.Column}),
			)
		}
		if tableUsesDepartmentScope(tbl) {
			orgUnits := TableRef{Schema: "cap_hr", Name: "org_units"}
			ops = append(ops,
				relationship("pg_create_object_relationship", ref, "org_unit", orgUnits, map[string]string{"org_unit_id": "id"}),
				relationship("pg_create_array_relationship", orgUnits, "staff", TableRef{Schema: "cap_hr", Name: "staff"}, map[string]string{"id": "org_unit_id"}),
			)
		}
	}

	// A work item follows the record it was opened for. One object relationship
	// per top-level application table lets the shared select filter traverse the
	// source row; the source id is not a foreign key because it can name any
	// table. The "source_" prefix cannot clash with the "<table>_by_<column>"
	// array relationships that foreign keys to work items add.
	if slices.Contains(SharedTablesRead(app), "cap_work.work_items") {
		workItems := ParseTableRef("cap_work.work_items")
		for i := range app.Spec.Tables {
			tbl := &app.Spec.Tables[i]
			if tbl.IsChild() {
				continue
			}
			ops = append(ops, relationship("pg_create_object_relationship", workItems,
				workSourceRelationship(tbl), ParseTableRef(tbl.Name),
				map[string]string{"source_id": "id"}))
		}
	}

	for i := range app.Spec.Tables {
		tbl := &app.Spec.Tables[i]
		ref := ParseTableRef(tbl.Name)
		if tbl.IsChild() {
			ops = append(ops, childPermissions(app, tbl)...)
			continue
		}

		// 3. SELECT permissions: the role scope narrowed by the rule's filter.
		for _, sel := range tbl.Access.Select {
			ops = append(ops, permission("pg_create_select_permission", ref, sel.Role, map[string]any{
				"columns":            sel.Columns,
				"filter":             nonNil(conjoinFilters(roleAuthority(sel.Role), selectFilter(sel))),
				"allow_aggregations": false,
			}))
		}

		// 4. INSERT permissions. Creator and department are stamped by database
		// triggers; a process record starts in the initial state.
		for _, ins := range tbl.Access.Insert {
			presets := map[string]string{}
			var initial map[string]any
			if tbl.IsProcess() {
				presets["status"] = tbl.StateMachine.Initial
				initial = map[string]any{"status": map[string]any{"_eq": tbl.StateMachine.Initial}}
			}
			maps.Copy(presets, ins.Presets)
			ops = append(ops, permission("pg_create_insert_permission", ref, ins.Role, map[string]any{
				"columns":      ins.Columns,
				"check":        nonNil(conjoinFilters(roleAuthority(ins.Role), conjoinFilters(initial, ins.RecordFilter))),
				"set":          presets,
				"backend_only": false,
			}))
		}

		// 5. UPDATE permissions; a process record is editable only in its
		// editable states.
		for _, upd := range tbl.Access.Update {
			var editable map[string]any
			if tbl.IsProcess() {
				editable = map[string]any{"status": map[string]any{"_in": tbl.StateMachine.EditableStates}}
			}
			ops = append(ops, permission("pg_create_update_permission", ref, upd.Role, map[string]any{
				"columns": upd.Columns,
				"filter":  nonNil(conjoinFilters(roleAuthority(upd.Role), updateFilter(tbl, upd))),
				"check":   nonNil(conjoinFilters(roleAuthority(upd.Role), editable)),
			}))
		}
	}

	// 6. Shared tables SELECT permissions. Rows of app-scoped tables are limited
	// to the application's own rows.
	for _, shared := range app.Spec.SharedAccess {
		for _, role := range shared.Roles {
			ops = append(ops, permission("pg_create_select_permission", ParseTableRef(shared.Table), role, map[string]any{
				"columns":            shared.Columns,
				"filter":             nonNil(conjoinFilters(roleAuthority(role), sharedFilter(app, shared.Table, role))),
				"allow_aggregations": false,
			}))
		}
	}

	return ops, nil
}

// childPermissions are the permissions of a child table. Its rows follow
// their parent record: a role reads a row when one of its select rules admits
// the parent, and inserts, updates or deletes a row when its update rule admits
// the parent, which for a process parent also means an editable state. The
// filters traverse the relationship from the child to its parent.
func childPermissions(app *manifest.DXApplication, tbl *manifest.TableDef) []HasuraMetadataPayload {
	ref := ParseTableRef(tbl.Name)
	parent := app.Table(tbl.BelongsTo.Table)
	link := strings.TrimSuffix(tbl.BelongsTo.Column, "_id")
	through := func(filter map[string]any) map[string]any {
		return map[string]any{link: nonNil(filter)}
	}
	readable := func(role string) map[string]any {
		for _, sel := range parent.Access.Select {
			if sel.Role == role {
				return through(selectFilter(sel))
			}
		}
		return nil
	}
	editable := func(role string) map[string]any {
		for _, upd := range parent.Access.Update {
			if upd.Role == role {
				return through(updateFilter(parent, upd))
			}
		}
		return nil
	}

	var ops []HasuraMetadataPayload
	for _, sel := range tbl.Access.Select {
		ops = append(ops, permission("pg_create_select_permission", ref, sel.Role, map[string]any{
			"columns":            sel.Columns,
			"filter":             conjoinFilters(roleAuthority(sel.Role), readable(sel.Role)),
			"allow_aggregations": false,
		}))
	}
	for _, ins := range tbl.Access.Insert {
		ops = append(ops, permission("pg_create_insert_permission", ref, ins.Role, map[string]any{
			"columns":      append([]string{tbl.BelongsTo.Column}, ins.Columns...),
			"check":        conjoinFilters(roleAuthority(ins.Role), editable(ins.Role)),
			"set":          map[string]string{},
			"backend_only": false,
		}))
	}
	for _, upd := range tbl.Access.Update {
		ops = append(ops, permission("pg_create_update_permission", ref, upd.Role, map[string]any{
			"columns": upd.Columns,
			"filter":  conjoinFilters(roleAuthority(upd.Role), editable(upd.Role)),
			"check":   conjoinFilters(roleAuthority(upd.Role), editable(upd.Role)),
		}))
	}
	for _, del := range tbl.Access.Delete {
		ops = append(ops, permission("pg_create_delete_permission", ref, del.Role, map[string]any{
			"filter": conjoinFilters(roleAuthority(del.Role), editable(del.Role)),
		}))
	}
	return ops
}

// exists is a row filter that requires a row of a core authority table, so
// Hasura rechecks the database on every request and every live-query refetch.
func exists(name string, where map[string]any) map[string]any {
	return map[string]any{"_exists": map[string]any{"_table": TableRef{Schema: "core", Name: name}, "_where": where}}
}

func eq(v string) map[string]any { return map[string]any{"_eq": v} }

// roleAuthority is the row filter every permission of an application role
// carries: the caller holds the role now and their account is active. A cache
// or a token cannot keep a revoked role or a disabled account readable, and it
// needs the column grants and tracking that GenerateDDL and
// GenerateHasuraOperations emit for core.users and core.user_roles.
func roleAuthority(role string) map[string]any {
	return map[string]any{"_and": []any{
		exists("user_roles", map[string]any{"user_id": eq("X-Hasura-User-Id"), "role_name": eq(role)}),
		exists("users", map[string]any{"id": eq("X-Hasura-User-Id"), "status": eq("ACTIVE")}),
	}}
}

// updateFilter is the row filter of an update rule: its scope and record
// filter, and for a process table an editable state.
func updateFilter(tbl *manifest.TableDef, upd manifest.AccessRule) map[string]any {
	filter := conjoinFilters(ScopeFilter(upd.Scope), upd.RecordFilter)
	if tbl.IsProcess() {
		filter = conjoinFilters(filter, map[string]any{"status": map[string]any{"_in": tbl.StateMachine.EditableStates}})
	}
	return filter
}

func trackTable(t TableRef) HasuraMetadataPayload {
	return HasuraMetadataPayload{Type: "pg_track_table", Args: map[string]any{"source": "default", "table": t}}
}

// selectFilter is the row filter of a domain select rule: its scope narrowed
// by its record filter.
func selectFilter(rule manifest.AccessRule) map[string]any {
	return conjoinFilters(ScopeFilter(rule.Scope), rule.RecordFilter)
}

// sharedFilter limits what role reads of a shared table. App-scoped tables
// show only the application's rows. Work items are narrower: one is visible
// when its source record is visible to the role (through the object
// relationships from cap_work.work_items to the domain tables), and only
// sourceless items stay app-wide. Files are narrower still: a role sees the
// files its user uploaded, and files attached to domain records the role may
// read (through the array relationships from core.files to the domain tables),
// so knowing the application is not enough to list other people's files.
func sharedFilter(app *manifest.DXApplication, table, role string) map[string]any {
	if !manifest.SharedTables[table].AppScoped {
		return nil
	}
	filter := map[string]any{"app_id": map[string]any{"_eq": app.Metadata.Name}}
	if table == "cap_work.work_items" {
		visible := []any{map[string]any{"source_type": map[string]any{"_is_null": true}}}
		for i := range app.Spec.Tables {
			tbl := &app.Spec.Tables[i]
			// A child row's select rule names no scope of its own (it follows the
			// parent), so a work item sourced from one stays hidden.
			if tbl.IsChild() {
				continue
			}
			for _, sel := range tbl.Access.Select {
				if sel.Role != role {
					continue
				}
				visible = append(visible, map[string]any{
					"source_type":               map[string]any{"_eq": tbl.Name},
					workSourceRelationship(tbl): nonNil(selectFilter(sel)),
				})
			}
		}
		return conjoinFilters(filter, map[string]any{"_or": visible})
	}
	if table != "core.files" {
		return filter
	}
	visible := []any{map[string]any{"uploaded_by": map[string]any{"_eq": "X-Hasura-User-Id"}}}
	for i := range app.Spec.Tables {
		tbl := &app.Spec.Tables[i]
		for _, fk := range tbl.ForeignKeys {
			if fk.References != "core.files" {
				continue
			}
			for _, sel := range tbl.Access.Select {
				if sel.Role == role && slices.Contains(sel.Columns, fk.Column) {
					visible = append(visible, map[string]any{ParseTableRef(tbl.Name).Name + "_by_" + fk.Column: nonNil(selectFilter(sel))})
				}
			}
		}
	}
	// OWNER_ONLY metadata is intersected with current primary-DB authority;
	// cached webhook roles cannot keep a revoked subscription readable.
	private := map[string]any{"_and": []any{
		map[string]any{"read_policy": eq("OWNER_ONLY"), "uploaded_by": eq("X-Hasura-User-Id")},
		exists("users", map[string]any{"id": eq("X-Hasura-User-Id"), "status": eq("ACTIVE")}),
		exists("user_roles", map[string]any{"user_id": eq("X-Hasura-User-Id"), "role_name": eq(role)}),
		exists("apps", map[string]any{"app_id": eq(app.Metadata.Name), "status": eq("Ready")}),
	}}
	for _, capID := range app.Spec.Capabilities {
		private["_and"] = append(private["_and"].([]any), exists("capabilities", map[string]any{"cap_id": eq(capID), "enabled": map[string]any{"_eq": true}}))
	}
	// Only explicitly admitted library roles can read private metadata.
	admitted := false
	if k := app.Spec.Knowledge; k != nil && k.PersonalLibrary != nil && k.PersonalLibrary.Enabled {
		admitted = slices.Contains(k.PersonalLibrary.AllowedRoles, role)
	}
	branches := []any{map[string]any{"_and": []any{map[string]any{"read_policy": eq("APP_ATTACHMENT")}, map[string]any{"_or": visible}}}}
	if admitted {
		branches = append(branches, private)
	}
	return conjoinFilters(filter, map[string]any{"_or": branches})
}

func workSourceRelationship(tbl *manifest.TableDef) string {
	return "source_" + ParseTableRef(tbl.Name).Name
}

func relationship(kind string, table TableRef, name string, remote TableRef, mapping map[string]string) HasuraMetadataPayload {
	return HasuraMetadataPayload{
		Type: kind,
		Args: map[string]any{
			"source": "default",
			"table":  table,
			"name":   name,
			"using": map[string]any{
				"manual_configuration": map[string]any{
					"remote_table":   remote,
					"column_mapping": mapping,
				},
			},
		},
	}
}

func permission(kind string, table TableRef, role string, body map[string]any) HasuraMetadataPayload {
	return HasuraMetadataPayload{
		Type: kind,
		Args: map[string]any{
			"source":     "default",
			"table":      table,
			"role":       role,
			"permission": body,
		},
	}
}

func nonNil(f map[string]any) map[string]any {
	if f == nil {
		return map[string]any{}
	}
	return f
}

func conjoinFilters(a, b map[string]any) map[string]any {
	if len(a) == 0 {
		return b
	}
	if len(b) == 0 {
		return a
	}
	return map[string]any{
		"_and": []any{a, b},
	}
}
