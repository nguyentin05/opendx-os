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
	"reflect"
	"testing"

	"github.com/opendx-os/opendx-os/operator/internal/manifest"
	"github.com/opendx-os/opendx-os/operator/internal/planner"
)

func TestCompareGrants(t *testing.T) {
	const tbl = "domain.orders"
	plan := planner.Plan{Apps: []manifest.DXApplication{{Spec: manifest.AppSpec{Tables: []manifest.TableDef{{Name: tbl}}}}}}
	tables, want := declaredGrants(plan)
	if !reflect.DeepEqual(tables, []string{tbl}) {
		t.Fatalf("tables = %v", tables)
	}
	var held []heldPrivilege
	for _, p := range []string{"SELECT", "INSERT", "UPDATE"} {
		held = append(held, heldPrivilege{Table: tbl, Role: "dxos_hasura", Privilege: p}, heldPrivilege{Table: tbl, Role: "dxos_process", Privilege: p})
	}
	held = append(held, heldPrivilege{Table: tbl, Role: "dxos_reader", Privilege: "SELECT"},
		// A column privilege the role already holds on the table adds nothing.
		heldPrivilege{Table: tbl, Column: "note", Role: "dxos_hasura", Privilege: "SELECT"})
	if drift, revokes := compareGrants(want, held); drift != nil || revokes != nil {
		t.Fatalf("declared grants only: drift = %v, revokes = %v", drift, revokes)
	}

	drift, revokes := compareGrants(want, append(held[1:],
		heldPrivilege{Table: tbl, Role: "dxos_hasura", Privilege: "DELETE"}, // undeclared kind
		heldPrivilege{Table: tbl, Role: "dxos_caller", Privilege: "SELECT"}, // undeclared role
		heldPrivilege{Table: tbl, Role: "PUBLIC", Privilege: "SELECT"},      // PUBLIC
		heldPrivilege{Table: tbl, Column: "note", Role: "dxos_reader", Privilege: "UPDATE"},
		heldPrivilege{Table: tbl, Column: "total", Role: "dxos_reader", Privilege: "UPDATE"},
		heldPrivilege{Table: tbl, Role: "dxos_process", Privilege: "INSERT", Grantable: true},
	))
	wantDrift := []string{
		"excess grant DELETE on domain.orders to dxos_hasura",
		"excess grant SELECT on domain.orders to PUBLIC",
		"excess grant SELECT on domain.orders to dxos_caller",
		"excess grant UPDATE (note) on domain.orders to dxos_reader",
		"excess grant UPDATE (total) on domain.orders to dxos_reader",
		"excess grant option for INSERT on domain.orders to dxos_process",
		"grant SELECT on domain.orders to dxos_hasura is missing",
	}
	wantRevokes := []string{
		`REVOKE DELETE ON "domain"."orders" FROM "dxos_hasura" CASCADE`,
		`REVOKE GRANT OPTION FOR INSERT ON "domain"."orders" FROM "dxos_process" CASCADE`,
		`REVOKE SELECT ON "domain"."orders" FROM "dxos_caller" CASCADE`,
		`REVOKE SELECT ON "domain"."orders" FROM PUBLIC CASCADE`,
		`REVOKE UPDATE ON "domain"."orders" FROM "dxos_reader" CASCADE`,
	}
	if !reflect.DeepEqual(drift, wantDrift) {
		t.Fatalf("drift =\n%v\nwant\n%v", drift, wantDrift)
	}
	if !reflect.DeepEqual(revokes, wantRevokes) {
		t.Fatalf("revokes =\n%v\nwant\n%v", revokes, wantRevokes)
	}
}
