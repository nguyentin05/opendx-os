// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 DX-OS Open-Core Contributors
package manifest

import (
	"encoding/json"
	"strings"
	"testing"
)

const libraryYAML = `apiVersion: dxos.io/v1alpha1
kind: DXApplication
metadata: {name: personal_library, displayName: Library, version: 1.0.0}
spec:
  capabilities: [cap-process, cap-ai]
  roles: [{name: role_library_user}]
  tables: []
  knowledge:
    version: 1
    personalLibrary: {enabled: true, allowedRoles: [role_library_user]}
`

const appKnowledgeYAML = `apiVersion: dxos.io/v1alpha1
kind: DXApplication
metadata: {name: procurement, displayName: Procurement, version: 1.0.0}
spec:
  capabilities: [cap-process, cap-ai]
  roles: [{name: role_procurement_manager}, {name: role_procurement_reader}]
  tables: []
  knowledge:
    version: 1
    application:
      allowedRoles: [role_procurement_reader]
      manageRoles: [role_procurement_manager]
`

func TestKnowledgeRoundTrip(t *testing.T) {
	a, e := Parse(strings.NewReader(libraryYAML))
	if e != nil {
		t.Fatal(e)
	}
	b, e := json.Marshal(a.Spec)
	if e != nil {
		t.Fatal(e)
	}
	s, e := DecodeStoredSpec(b)
	if e != nil || s.Knowledge.Version != 1 {
		t.Fatal("knowledge lost", e)
	}
}

func TestRuntimeKnowledgePolicyValidation(t *testing.T) {
	valid := []string{
		appKnowledgeYAML,
		// Personal library and tables: [] remain valid.
		libraryYAML,
		// Application policy and personal library may coexist.
		strings.Replace(appKnowledgeYAML, "    application:", "    personalLibrary: {enabled: false, allowedRoles: [role_procurement_reader]}\n    application:", 1),
	}
	for _, raw := range valid {
		if _, e := Parse(strings.NewReader(raw)); e != nil {
			t.Fatalf("valid runtime knowledge rejected: %v", e)
		}
	}

	invalid := map[string]string{
		"missing cap-process":   strings.Replace(appKnowledgeYAML, "[cap-process, cap-ai]", "[cap-ai]", 1),
		"missing cap-ai":        strings.Replace(appKnowledgeYAML, "[cap-process, cap-ai]", "[cap-process]", 1),
		"empty allowedRoles":    strings.Replace(appKnowledgeYAML, "allowedRoles: [role_procurement_reader]", "allowedRoles: []", 1),
		"empty manageRoles":     strings.Replace(appKnowledgeYAML, "manageRoles: [role_procurement_manager]", "manageRoles: []", 1),
		"duplicate allowed":     strings.Replace(appKnowledgeYAML, "allowedRoles: [role_procurement_reader]", "allowedRoles: [role_procurement_reader, role_procurement_reader]", 1),
		"duplicate manage":      strings.Replace(appKnowledgeYAML, "manageRoles: [role_procurement_manager]", "manageRoles: [role_procurement_manager, role_procurement_manager]", 1),
		"foreign allowed role":  strings.Replace(appKnowledgeYAML, "allowedRoles: [role_procurement_reader]", "allowedRoles: [role_other]", 1),
		"foreign manage role":   strings.Replace(appKnowledgeYAML, "manageRoles: [role_procurement_manager]", "manageRoles: [role_other]", 1),
		"unknown access field":  strings.Replace(appKnowledgeYAML, "manageRoles: [role_procurement_manager]", "manageRoles: [role_procurement_manager]\n      visibility: PRIVATE", 1),
		"old sources":           strings.Replace(appKnowledgeYAML, "    application:", "    sources: [{id: policy, path: knowledge/policy.md, mediaType: text/markdown, indexingProfile: standard-text-v1, access: {mode: ROLE, allowedRoles: [role_procurement_reader]}}]\n    application:", 1),
		"old grantPolicies":     strings.Replace(appKnowledgeYAML, "    application:", "    grantPolicies: {manager: {allowedRoles: [role_procurement_manager]}}\n    application:", 1),
		"client internal state": strings.Replace(appKnowledgeYAML, "    application:", "    _publication: {generation: 9}\n    application:", 1),
		"wrong version":         strings.Replace(appKnowledgeYAML, "  knowledge:\n    version: 1", "  knowledge:\n    version: 2", 1),
		"tables with workflows": strings.Replace(appKnowledgeYAML, "  tables: []", "  tables: []\n  workflows: [{name: notify, event: record.created, actions: []}]", 1),
		"unknown knowledge key": strings.Replace(appKnowledgeYAML, "    application:", "    applicationX:", 1),
	}
	for name, raw := range invalid {
		if _, e := Parse(strings.NewReader(raw)); e == nil {
			t.Errorf("%s: invalid runtime knowledge accepted", name)
		}
	}
}

func TestStoredLegacyPolicyUpgrade(t *testing.T) {
	// A stored package spec predating the runtime policy must still decode; the
	// package fields are ignored, not interpreted as an application policy.
	legacy := []byte(`{"capabilities":["cap-ai"],"tables":[],"knowledge":{"version":1,"sources":[{"id":"policy","path":"knowledge/policy.md","mediaType":"text/markdown","indexingProfile":"standard-text-v1","access":{"mode":"ROLE","allowedRoles":["role_library_user"]}}],"grantPolicies":{"manager":{"allowedRoles":["role_library_user"]}}},"_publication":{"generation":7,"spec_digest":"test","sources":[]}}`)
	spec, err := DecodeStoredSpec(legacy)
	if err != nil {
		t.Fatal(err)
	}
	if spec.Knowledge == nil || spec.Knowledge.Application != nil {
		t.Fatal("legacy package policy became runtime authority")
	}
	// The same fields are not accepted from a user-authored manifest.
	if _, err := Parse(strings.NewReader(strings.Replace(appKnowledgeYAML, "    application:", "    sources: [{id: policy, path: knowledge/policy.md, mediaType: text/markdown, indexingProfile: standard-text-v1, access: {mode: ROLE, allowedRoles: [role_procurement_reader]}}]\n    application:", 1))); err == nil {
		t.Fatal("legacy user declaration accepted")
	}
}

func TestCapabilityOnlyLibrary(t *testing.T) {
	if _, e := Parse(strings.NewReader(libraryYAML)); e != nil {
		t.Fatal(e)
	}
	if _, e := Parse(strings.NewReader(strings.Split(libraryYAML, "  knowledge:")[0])); e == nil {
		t.Fatal("empty app accepted")
	}
}

func TestOneEnabledLibrary(t *testing.T) {
	a, e := Parse(strings.NewReader(libraryYAML))
	if e != nil {
		t.Fatal(e)
	}
	b := a.Clone()
	b.Metadata.Name = "other_library"
	b.Spec.Roles[0].Name = "role_other_user"
	b.Spec.Knowledge.PersonalLibrary.AllowedRoles = []string{"role_other_user"}
	if e = ValidateKnowledgeSet([]DXApplication{*a, *b}); e == nil {
		t.Fatal("second library accepted")
	}
}
