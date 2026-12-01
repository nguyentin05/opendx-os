// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 DX-OS Open-Core Contributors

package registry

// KnowledgeDef is the installed application's knowledge declaration. Unknown
// fields from a stored legacy package spec are ignored; services never treat
// them as runtime policy.
type KnowledgeDef struct {
	Version         int                      `yaml:"version" json:"version"`
	Application     *ApplicationKnowledgeDef `yaml:"application,omitempty" json:"application,omitempty"`
	PersonalLibrary *PersonalLibraryDef      `yaml:"personalLibrary,omitempty" json:"personalLibrary,omitempty"`
}

type ApplicationKnowledgeDef struct {
	AllowedRoles []string `yaml:"allowedRoles" json:"allowedRoles"`
	ManageRoles  []string `yaml:"manageRoles" json:"manageRoles"`
}

type PersonalLibraryDef struct {
	Enabled      bool     `yaml:"enabled" json:"enabled"`
	AllowedRoles []string `yaml:"allowedRoles" json:"allowedRoles"`
}
