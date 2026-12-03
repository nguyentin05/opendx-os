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
	"encoding/json"
	"fmt"
	"path/filepath"
	"strings"
	"testing"

	"github.com/opendx-os/opendx-os/operator/internal/manifest"
)

// benchApp returns the procurement manifest grown to n tables: its own three
// tables plus copies of procurement_requests, each with renamed commands so
// command names stay unique within the application.
func benchApp(tb testing.TB, n int) *manifest.DXApplication {
	tb.Helper()
	app, err := manifest.ParseFile(filepath.Join("..", "..", "..", "apps", "procurement", "manifest.yaml"))
	if err != nil {
		tb.Fatal(err)
	}
	src := app.Table("domain.procurement_requests")
	raw, err := json.Marshal(src)
	if err != nil {
		tb.Fatal(err)
	}
	for i := len(app.Spec.Tables); i < n; i++ {
		s := strings.Replace(string(raw), `"domain.procurement_requests"`, fmt.Sprintf(`"domain.bench_requests_%d"`, i), 1)
		for _, c := range src.StateMachine.Commands {
			s = strings.ReplaceAll(s, `"`+c.Name+`"`, fmt.Sprintf(`"%s_%d"`, c.Name, i))
		}
		var t manifest.TableDef
		if err := json.Unmarshal([]byte(s), &t); err != nil {
			tb.Fatal(err)
		}
		app.Spec.Tables = append(app.Spec.Tables, t)
	}
	if err := manifest.Validate(app); err != nil {
		tb.Fatalf("generated manifest with %d tables is invalid: %v", n, err)
	}
	return app
}

var benchSizes = []int{5, 20, 50}

func BenchmarkBuildPlan(b *testing.B) {
	for _, n := range benchSizes {
		app := benchApp(b, n)
		b.Run(fmt.Sprintf("tables=%d", n), func(b *testing.B) {
			b.ReportAllocs()
			for b.Loop() {
				// BuildPlan validates and may expand its input, so each run gets a fresh copy.
				b.StopTimer()
				apps := []manifest.DXApplication{*app.Clone()}
				b.StartTimer()
				if _, err := BuildPlan(apps, ManagedState{}); err != nil {
					b.Fatal(err)
				}
			}
		})
	}
}

func BenchmarkGenerateDDL(b *testing.B) {
	for _, n := range benchSizes {
		app := benchApp(b, n)
		b.Run(fmt.Sprintf("tables=%d", n), func(b *testing.B) {
			b.ReportAllocs()
			for b.Loop() {
				if _, err := GenerateDDL(app); err != nil {
					b.Fatal(err)
				}
			}
		})
	}
}

func BenchmarkGenerateHasuraOperations(b *testing.B) {
	for _, n := range benchSizes {
		app := benchApp(b, n)
		b.Run(fmt.Sprintf("tables=%d", n), func(b *testing.B) {
			b.ReportAllocs()
			for b.Loop() {
				if _, err := GenerateHasuraOperations(app); err != nil {
					b.Fatal(err)
				}
			}
		})
	}
}
