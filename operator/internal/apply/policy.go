// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 DX-OS Open-Core Contributors

package apply

import (
	"fmt"
	"math"
	"slices"

	"github.com/opendx-os/opendx-os/operator/internal/manifest"
)

// nextApplicationGeneration derives the monotonic app-policy fence from the
// locked prior row. It advances only when the effective application policy
// changes, including removal and reintroduction, and never on an identical or
// role-reordered policy. A row holding an application policy must carry a
// non-zero fence: the apply placeholder stores the desired spec before the
// registry transaction, so the first install compares equal while generation 0.
func nextApplicationGeneration(previous int64, old, desired *manifest.KnowledgeDef) (int64, bool, error) {
	enabled := desired != nil && desired.Application != nil
	if equalApplicationPolicy(old, desired) && !(enabled && previous == 0) {
		return previous, false, nil
	}
	if previous == math.MaxInt64 {
		return 0, false, fmt.Errorf("application policy generation exhausted")
	}
	return previous + 1, true, nil
}

func equalApplicationPolicy(a, b *manifest.KnowledgeDef) bool {
	var left, right *manifest.ApplicationKnowledgeDef
	if a != nil {
		left = a.Application
	}
	if b != nil {
		right = b.Application
	}
	if left == nil || right == nil {
		return left == nil && right == nil
	}
	return equalRoleSet(left.AllowedRoles, right.AllowedRoles) &&
		equalRoleSet(left.ManageRoles, right.ManageRoles)
}

func equalRoleSet(a, b []string) bool {
	left := append([]string(nil), a...)
	right := append([]string(nil), b...)
	slices.Sort(left)
	slices.Sort(right)
	return slices.Equal(left, right)
}
