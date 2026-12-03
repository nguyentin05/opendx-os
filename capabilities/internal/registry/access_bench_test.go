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

package registry

import (
	"encoding/json"
	"os"
	"testing"
)

const (
	benchAlice = "22222222-2222-4222-8222-222222222222"
	benchCarol = "44444444-4444-4444-8444-444444444444"
	benchDept  = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
)

func benchDefinition(b *testing.B) *AppDefinition {
	b.Helper()
	raw, err := os.ReadFile("../../../contracts/fixtures/app-ready.json")
	if err != nil {
		b.Fatal(err)
	}
	var row map[string]any
	if err := json.Unmarshal(raw, &row); err != nil {
		b.Fatal(err)
	}
	a, err := decodeRow(row)
	if err != nil {
		b.Fatal(err)
	}
	return a
}

func benchRecord() map[string]any {
	return map[string]any{"id": "33333333-3333-4333-8333-333333333333", "created_by": benchAlice,
		"org_unit_id": benchDept, "status": "SUBMITTED", "quoted_amount": json.Number("4500000.00")}
}

// BenchmarkCanSee covers the procurement select rules: own (requester),
// department with a record filter (manager) and organization with a record
// filter (finance).
func BenchmarkCanSee(b *testing.B) {
	a := benchDefinition(b)
	table := &a.Spec.Tables[0]
	row := benchRecord()
	for _, tc := range []struct {
		name string
		v    Viewer
	}{
		{"scope=own", Viewer{UserID: benchAlice, Role: "role_procurement_requester"}},
		{"scope=department", Viewer{UserID: benchCarol, Role: "role_procurement_manager", OrgUnit: benchDept}},
		{"scope=organization", Viewer{UserID: benchCarol, Role: "role_procurement_finance"}},
	} {
		if ok, err := a.CanSee(table, tc.v, row, ""); err != nil || !ok {
			b.Fatalf("%s: CanSee = %v, %v", tc.name, ok, err)
		}
		b.Run(tc.name, func(b *testing.B) {
			b.ReportAllocs()
			for b.Loop() {
				if _, err := a.CanSee(table, tc.v, row, ""); err != nil {
					b.Fatal(err)
				}
			}
		})
	}
}

// BenchmarkMatches covers a flat filter and filters nested two and four
// levels deep with _and/_or, including X-Hasura-User-Id and a numeric column.
func BenchmarkMatches(b *testing.B) {
	types := map[string]string{"created_by": "uuid", "status": "text", "quoted_amount": "numeric(14,2)"}
	row := benchRecord()
	leaf := func() map[string]any {
		return map[string]any{"_and": []any{
			map[string]any{"status": map[string]any{"_neq": "DRAFT"}},
			map[string]any{"created_by": map[string]any{"_neq": "X-Hasura-User-Id"}},
		}}
	}
	nest := func(depth int) map[string]any {
		f := leaf()
		for i := 0; i < depth; i++ {
			f = map[string]any{"_or": []any{
				map[string]any{"quoted_amount": map[string]any{"_eq": json.Number("1.00")}},
				f,
			}}
		}
		return f
	}
	for _, tc := range []struct {
		name string
		f    map[string]any
	}{
		{"flat", map[string]any{"status": map[string]any{"_neq": "DRAFT"}}},
		{"nested=2", nest(2)},
		{"nested=4", nest(4)},
	} {
		if ok, err := Matches(tc.f, row, benchCarol, types); err != nil || !ok {
			b.Fatalf("%s: Matches = %v, %v", tc.name, ok, err)
		}
		b.Run(tc.name, func(b *testing.B) {
			b.ReportAllocs()
			for b.Loop() {
				if _, err := Matches(tc.f, row, benchCarol, types); err != nil {
					b.Fatal(err)
				}
			}
		})
	}
}
