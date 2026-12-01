// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 DX-OS Open-Core Contributors
package registry

import (
	"strings"
	"testing"
)

const runtimeKnowledgeSpec = `{"capabilities":["cap-process","cap-ai"],"roles":[{"name":"role_procurement_manager"},{"name":"role_procurement_reader"}],"tables":[],"knowledge":{"version":1,"application":{"allowedRoles":["role_procurement_reader"],"manageRoles":["role_procurement_manager"]}}}`

func TestRuntimeKnowledgePolicyValidation(t *testing.T) {
	if _, err := Decode("procurement", "Procurement", "1", []byte(runtimeKnowledgeSpec)); err != nil {
		t.Fatalf("valid runtime knowledge rejected: %v", err)
	}
	invalid := map[string]string{
		"missing cap-process": strings.Replace(runtimeKnowledgeSpec, `"cap-process",`, "", 1),
		"missing cap-ai":      strings.Replace(runtimeKnowledgeSpec, `,"cap-ai"`, "", 1),
		"empty allowed":       strings.Replace(runtimeKnowledgeSpec, `"allowedRoles":["role_procurement_reader"]`, `"allowedRoles":[]`, 1),
		"duplicate allowed":   strings.Replace(runtimeKnowledgeSpec, `"allowedRoles":["role_procurement_reader"]`, `"allowedRoles":["role_procurement_reader","role_procurement_reader"]`, 1),
		"foreign manage":      strings.Replace(runtimeKnowledgeSpec, `"manageRoles":["role_procurement_manager"]`, `"manageRoles":["role_other"]`, 1),
	}
	for name, spec := range invalid {
		if _, err := Decode("procurement", "Procurement", "1", []byte(spec)); err == nil {
			t.Errorf("%s: invalid runtime knowledge accepted", name)
		}
	}
}
