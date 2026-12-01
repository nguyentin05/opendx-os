// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 DX-OS Open-Core Contributors

package v1alpha1

type KnowledgeDef struct {
	// +kubebuilder:validation:Enum=1
	Version         int                      `yaml:"version" json:"version"`
	Application     *ApplicationKnowledgeDef `yaml:"application,omitempty" json:"application,omitempty"`
	PersonalLibrary *PersonalLibraryDef      `yaml:"personalLibrary,omitempty" json:"personalLibrary,omitempty"`
}
type ApplicationKnowledgeDef struct {
	// +kubebuilder:validation:MinItems=1
	// +kubebuilder:validation:items:Pattern=`^role_[a-z0-9_]+$`
	AllowedRoles []string `yaml:"allowedRoles" json:"allowedRoles"`
	// +kubebuilder:validation:MinItems=1
	// +kubebuilder:validation:items:Pattern=`^role_[a-z0-9_]+$`
	ManageRoles []string `yaml:"manageRoles" json:"manageRoles"`
}
type PersonalLibraryDef struct {
	Enabled bool `yaml:"enabled" json:"enabled"`
	// +kubebuilder:validation:MinItems=1
	// +kubebuilder:validation:items:Pattern=`^role_[a-z0-9_]+$`
	AllowedRoles []string `yaml:"allowedRoles" json:"allowedRoles"`
}
