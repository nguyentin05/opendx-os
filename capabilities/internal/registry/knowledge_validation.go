// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 DX-OS Open-Core Contributors

package registry

import (
	"fmt"
	"slices"
)

func hasKnowledge(k *KnowledgeDef) bool {
	return k != nil && (k.Application != nil || k.PersonalLibrary != nil && k.PersonalLibrary.Enabled)
}

func validateKnowledge(k *KnowledgeDef, roles map[string]bool, ai, process bool) error {
	if k == nil {
		return nil
	}
	if k.Version != 1 || !ai || !hasKnowledge(k) {
		return fmt.Errorf("knowledge requires v1, cap-ai and an enabled feature")
	}
	checkRoles := func(rs []string) error {
		seen := map[string]bool{}
		if len(rs) == 0 {
			return fmt.Errorf("knowledge roles required")
		}
		for _, r := range rs {
			if !roles[r] || seen[r] {
				return fmt.Errorf("invalid knowledge role %q", r)
			}
			seen[r] = true
		}
		return nil
	}
	if l := k.PersonalLibrary; l != nil {
		if err := checkRoles(l.AllowedRoles); err != nil {
			return err
		}
	}
	if a := k.Application; a != nil {
		if !process {
			return fmt.Errorf("application knowledge requires cap-process")
		}
		if err := checkRoles(a.AllowedRoles); err != nil {
			return err
		}
		if err := checkRoles(a.ManageRoles); err != nil {
			return err
		}
	}
	return nil
}

// AllowsPersonalLibrary is declaration admission; callers must separately verify current DB grants.
func (a *AppDefinition) AllowsPersonalLibrary(role string) bool {
	k := a.Spec.Knowledge
	if k == nil || k.Version != 1 || k.PersonalLibrary == nil || !k.PersonalLibrary.Enabled {
		return false
	}
	return slices.Contains(k.PersonalLibrary.AllowedRoles, role)
}

// ManagesApplicationKnowledge checks the installed declaration. Callers verify current grants separately.
func (a *AppDefinition) ManagesApplicationKnowledge(role string) bool {
	k := a.Spec.Knowledge
	return k != nil && k.Version == 1 && k.Application != nil &&
		slices.Contains(a.Spec.Capabilities, "cap-ai") && slices.Contains(a.Spec.Capabilities, "cap-process") &&
		slices.Contains(k.Application.ManageRoles, role)
}
