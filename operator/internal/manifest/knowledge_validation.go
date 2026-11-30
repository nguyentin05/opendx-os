// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 DX-OS Open-Core Contributors

package manifest

import (
	"fmt"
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

func ValidateKnowledgeSet(apps []DXApplication) error {
	enabled := false
	for _, a := range apps {
		if a.Spec.Knowledge != nil && a.Spec.Knowledge.PersonalLibrary != nil && a.Spec.Knowledge.PersonalLibrary.Enabled {
			if enabled {
				return fmt.Errorf("only one personal library may be enabled")
			}
			enabled = true
		}
	}
	return nil
}
