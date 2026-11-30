// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 DX-OS Open-Core Contributors

package manifest

// KnowledgeDef declares the application's knowledge policy. Application
// presence enables runtime Application Knowledge; PersonalLibrary is unchanged.
type KnowledgeDef struct {
	Version         int                      `yaml:"version" json:"version"`
	Application     *ApplicationKnowledgeDef `yaml:"application,omitempty" json:"application,omitempty"`
	PersonalLibrary *PersonalLibraryDef      `yaml:"personalLibrary,omitempty" json:"personalLibrary,omitempty"`
}

// ApplicationKnowledgeDef bounds Application Knowledge: AllowedRoles is the
// READ ceiling, ManageRoles independently grants document administration.
type ApplicationKnowledgeDef struct {
	AllowedRoles []string `yaml:"allowedRoles" json:"allowedRoles"`
	ManageRoles  []string `yaml:"manageRoles" json:"manageRoles"`
}

type PersonalLibraryDef struct {
	Enabled      bool     `yaml:"enabled" json:"enabled"`
	AllowedRoles []string `yaml:"allowedRoles" json:"allowedRoles"`
}
