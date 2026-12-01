// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 DX-OS Open-Core Contributors

package registry

import "testing"

func knowledgeManagerApp(capabilities []string) *AppDefinition {
	return &AppDefinition{AppID: "procurement", Spec: Spec{
		Capabilities: capabilities,
		Roles:        []Role{{Name: "role_procurement_manager"}, {Name: "role_procurement_reader"}},
		Knowledge: &KnowledgeDef{Version: 1, Application: &ApplicationKnowledgeDef{
			AllowedRoles: []string{"role_procurement_reader"},
			ManageRoles:  []string{"role_procurement_manager"},
		}},
	}}
}

func TestApplicationKnowledgeManagement(t *testing.T) {
	a := knowledgeManagerApp([]string{"cap-process", "cap-ai"})
	if !a.ManagesApplicationKnowledge("role_procurement_manager") {
		t.Fatal("declared manage role refused")
	}
	for _, role := range []string{"role_procurement_reader", "role_other", ""} {
		if a.ManagesApplicationKnowledge(role) {
			t.Fatalf("role %q gained application knowledge management", role)
		}
	}
	for _, caps := range [][]string{{"cap-ai"}, {"cap-process"}} {
		if knowledgeManagerApp(caps).ManagesApplicationKnowledge("role_procurement_manager") {
			t.Fatalf("capabilities %v admitted application knowledge", caps)
		}
	}
	personal := &AppDefinition{AppID: "personal_library", Spec: Spec{
		Capabilities: []string{"cap-process", "cap-ai"},
		Roles:        []Role{{Name: "role_procurement_manager"}},
		Knowledge:    &KnowledgeDef{Version: 1, PersonalLibrary: &PersonalLibraryDef{Enabled: true, AllowedRoles: []string{"role_procurement_manager"}}},
	}}
	if personal.ManagesApplicationKnowledge("role_procurement_manager") {
		t.Fatal("personal library role gained application knowledge management")
	}
}
