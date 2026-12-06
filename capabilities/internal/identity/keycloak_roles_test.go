// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 DX-OS Open-Core Contributors

package identity

import (
	"context"
	"errors"
	"fmt"
	"io"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"

	"github.com/opendx-os/opendx-os/capabilities/internal/auth"
	"github.com/opendx-os/opendx-os/capabilities/internal/authz"
)

// roleServer records mapping calls and answers them for the role
// role_review of the runtime client.
func roleServer(t *testing.T) (*httptest.Server, *[]string, map[string]bool) {
	t.Helper()
	var requests []string
	mapped := map[string]bool{}
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		requests = append(requests, r.Method+" "+r.URL.Path)
		switch {
		case r.Method == http.MethodGet && r.URL.Path == "/admin/realms/dxos/clients":
			_, _ = io.WriteString(w, `[{"id":"runtime-uuid","clientId":"dxos-runtime"}]`)
		case r.Method == http.MethodGet && r.URL.Path == "/admin/realms/dxos/clients/runtime-uuid/roles/role_review":
			_, _ = io.WriteString(w, `{"id":"role-uuid","name":"role_review"}`)
		case r.Method == http.MethodGet && r.URL.Path == "/admin/realms/dxos/clients/runtime-uuid/roles/role_missing":
			w.WriteHeader(http.StatusNotFound)
		case r.Method == http.MethodPost && r.URL.Path == "/admin/realms/dxos/users/"+newUserID+"/role-mappings/clients/runtime-uuid":
			mapped[newUserID] = true
			w.WriteHeader(http.StatusNoContent)
		case r.Method == http.MethodDelete && r.URL.Path == "/admin/realms/dxos/users/"+newUserID+"/role-mappings/clients/runtime-uuid":
			delete(mapped, newUserID)
			w.WriteHeader(http.StatusNoContent)
		case r.Method == http.MethodPost && r.URL.Path == "/admin/realms/dxos/users/unknown/role-mappings/clients/runtime-uuid":
			w.WriteHeader(http.StatusNotFound)
		default:
			w.WriteHeader(http.StatusNotFound)
		}
	}))
	t.Cleanup(server.Close)
	return server, &requests, mapped
}

func TestMapAndUnmapRole(t *testing.T) {
	server, requests, mapped := roleServer(t)
	admin := &KeycloakAdmin{base: server.URL, realm: "dxos", token: auth.StaticToken("service"), http: server.Client()}

	if err := admin.MapRole(context.Background(), newUserID, "role_review"); err != nil || !mapped[newUserID] {
		t.Fatalf("map: %v, mapped=%v", err, mapped)
	}
	if err := admin.UnmapRole(context.Background(), newUserID, "role_review"); err != nil || mapped[newUserID] {
		t.Fatalf("unmap: %v, mapped=%v", err, mapped)
	}
	// The client id is looked up once and cached across calls.
	want := []string{
		"GET /admin/realms/dxos/clients",
		"GET /admin/realms/dxos/clients/runtime-uuid/roles/role_review",
		"POST /admin/realms/dxos/users/" + newUserID + "/role-mappings/clients/runtime-uuid",
		"GET /admin/realms/dxos/clients/runtime-uuid/roles/role_review",
		"DELETE /admin/realms/dxos/users/" + newUserID + "/role-mappings/clients/runtime-uuid",
	}
	if fmt.Sprint(*requests) != fmt.Sprint(want) {
		t.Fatalf("requests = %v, want %v", *requests, want)
	}
}

func TestMapRoleErrors(t *testing.T) {
	server, _, _ := roleServer(t)
	admin := &KeycloakAdmin{base: server.URL, realm: "dxos", token: auth.StaticToken("service"), http: server.Client()}

	if err := admin.MapRole(context.Background(), newUserID, "role_missing"); !errors.Is(err, authz.ErrRoleUnavailable) {
		t.Fatalf("unknown role = %v, want ErrRoleUnavailable", err)
	}
	if err := admin.MapRole(context.Background(), "unknown", "role_review"); !errors.Is(err, authz.ErrUnknownUser) {
		t.Fatalf("unknown user = %v, want ErrUnknownUser", err)
	}
}

func TestRoleMembers(t *testing.T) {
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		switch r.URL.Path {
		case "/admin/realms/dxos/clients":
			_, _ = io.WriteString(w, `[{"id":"runtime-uuid","clientId":"dxos-runtime"}]`)
		case "/admin/realms/dxos/clients/runtime-uuid/roles/role_review/users":
			if r.URL.Query().Get("first") == "0" {
				members := make([]string, roleMemberPage)
				for i := range members {
					members[i] = fmt.Sprintf(`{"id":"%08d-0000-4000-8000-000000000000"}`, i)
				}
				_, _ = io.WriteString(w, "["+strings.Join(members, ",")+"]")
				return
			}
			_, _ = io.WriteString(w, `[{"id":"`+newUserID+`"}]`)
		default:
			w.WriteHeader(http.StatusNotFound)
		}
	}))
	defer server.Close()
	admin := &KeycloakAdmin{base: server.URL, realm: "dxos", token: auth.StaticToken("service"), http: server.Client()}

	members, err := admin.RoleMembers(context.Background(), "role_review")
	if err != nil {
		t.Fatal(err)
	}
	if len(members) != roleMemberPage+1 || members[roleMemberPage] != newUserID {
		t.Fatalf("members = %d, tail %q", len(members), members[len(members)-1])
	}
	if _, err := admin.RoleMembers(context.Background(), "role_missing"); !errors.Is(err, authz.ErrRoleUnavailable) {
		t.Fatalf("unknown role = %v, want ErrRoleUnavailable", err)
	}
}
