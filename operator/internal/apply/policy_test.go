// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 DX-OS Open-Core Contributors
package apply

import (
	"math"
	"testing"

	"github.com/opendx-os/opendx-os/operator/internal/manifest"
)

func applicationPolicy(allowed, manage []string) *manifest.KnowledgeDef {
	return &manifest.KnowledgeDef{
		Version: 1,
		Application: &manifest.ApplicationKnowledgeDef{
			AllowedRoles: allowed,
			ManageRoles:  manage,
		},
	}
}

func TestRuntimeKnowledgePolicyGeneration(t *testing.T) {
	a := applicationPolicy([]string{"role_reader_b", "role_reader_a"}, []string{"role_manager"})
	aReordered := applicationPolicy([]string{"role_reader_a", "role_reader_b"}, []string{"role_manager"})
	b := applicationPolicy([]string{"role_reader_c"}, []string{"role_manager"})
	personal := &manifest.KnowledgeDef{
		Version:         1,
		PersonalLibrary: &manifest.PersonalLibraryDef{Enabled: true, AllowedRoles: []string{"role_reader_a"}},
	}
	aWithPersonal := &manifest.KnowledgeDef{
		Version:         1,
		Application:     a.Application,
		PersonalLibrary: personal.PersonalLibrary,
	}

	cases := []struct {
		name     string
		previous int64
		old, new *manifest.KnowledgeDef
		want     int64
		changed  bool
		wantErr  bool
	}{
		{"new app without policy", 0, nil, nil, 0, false, false},
		{"new app with policy", 0, nil, a, 1, true, false},
		{"placeholder stored policy without fence", 0, a, a, 1, true, false},
		{"identical policy", 1, a, a, 1, false, false},
		{"role order is not a policy change", 1, a, aReordered, 1, false, false},
		{"effective policy change", 1, a, b, 2, true, false},
		{"A to B to A advances twice", 2, b, a, 3, true, false},
		{"removal advances", 1, a, nil, 2, true, false},
		{"removal without policy does not advance", 2, personal, nil, 2, false, false},
		{"reintroduction advances", 2, nil, a, 3, true, false},
		{"unrelated personal change preserves fence", 1, a, aWithPersonal, 1, false, false},
		{"overflow fails closed", math.MaxInt64, a, b, 0, false, true},
		{"overflow on no-op is safe", math.MaxInt64, a, aReordered, math.MaxInt64, false, false},
	}
	for _, tc := range cases {
		t.Run(tc.name, func(t *testing.T) {
			got, changed, err := nextApplicationGeneration(tc.previous, tc.old, tc.new)
			if (err != nil) != tc.wantErr {
				t.Fatalf("error = %v, wantErr %v", err, tc.wantErr)
			}
			if tc.wantErr {
				return
			}
			if got != tc.want || changed != tc.changed {
				t.Fatalf("generation = %d changed=%v, want %d changed=%v", got, changed, tc.want, tc.changed)
			}
		})
	}
}
