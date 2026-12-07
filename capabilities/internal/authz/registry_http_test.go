// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 DX-OS Open-Core Contributors
//
// Licensed under the Apache License, Version 2.0 (the "License");
// you may not use this file except in compliance with the License.
// You may obtain a copy of the License at
//
//     http://www.apache.org/licenses/LICENSE-2.0
//
// Unless required by applicable law or agreed to in writing, software
// distributed under the License is distributed on an "AS IS" BASIS,
// WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
// See the License for the specific language governing permissions and
// limitations under the License.

package authz

import (
	"encoding/json"
	"net/http"
	"strings"
	"testing"
	"time"
)

// The UI learns which applications to show, and their tables, from the
// registry: only applications the caller holds a role in, with those roles.
func TestAppsListsApplicationsOfHeldRoles(t *testing.T) {
	store := &fakeStore{status: "ACTIVE",
		grants: []Grant{
			{Role: "role_review", AppID: "process_fixture"},
			{Role: "role_review_lead", AppID: "process_fixture"},
			{Role: "role_auditor"},
			{Role: "role_old_user", AppID: "old_app"},
		},
		apps: []App{
			{AppID: "process_fixture", DisplayName: "Review", Version: "0.2.0",
				Spec: json.RawMessage(`{
					"capabilities":["cap-process","cap-work"],
					"tables":[{"name":"domain.review_requests","ui":{"listColumns":["note"]}}],
					"sharedAccess":[
						{"table":"cap_work.work_items","roles":["role_review_lead","role_unheld"],"columns":["id","title"]},
						{"table":"core.users","roles":["role_review"],"columns":["id"]}
					],
					"workflows":[{"name":"private_workflow"}],
					"privateMetadata":{"value":"internal"}
				}`)},
			{AppID: "other_app", DisplayName: "Other", Version: "1", Spec: json.RawMessage(`{"tables":[{"name":"domain.other"}]}`)},
			// Stored before spec.tables: nothing to show until it is reinstalled.
			{AppID: "old_app", DisplayName: "Old", Version: "1", Spec: json.RawMessage(`{"domainTable":{"name":"domain.old"}}`)},
		}}
	authn := &fakeAuthn{name: "Alice", roles: []string{"role_review", "role_review_lead", "role_auditor", "role_old_user"}}
	h := Handler(NewResolver(authn, store, time.Minute))
	code, body := call(t, h, "/api/registry/apps", "good", "")
	if code != http.StatusOK {
		t.Fatalf("apps: %d %v", code, body)
	}
	if got := strings.Join(store.asked, ","); got != "process_fixture,old_app" {
		t.Fatalf("asked the registry for %q, want only applications of held roles", got)
	}
	apps, _ := body["apps"].([]any)
	if len(apps) != 1 {
		t.Fatalf("apps = %v, want the one application with tables", body["apps"])
	}
	app := apps[0].(map[string]any)
	roles, _ := app["roles"].([]any)
	tables, _ := app["tables"].([]any)
	if app["app_id"] != "process_fixture" || app["version"] != "0.2.0" || len(roles) != 2 || len(tables) != 1 ||
		tables[0].(map[string]any)["name"] != "domain.review_requests" {
		t.Fatalf("app = %v", app)
	}
	workItemRoles, _ := app["work_item_roles"].([]any)
	if len(workItemRoles) != 1 || workItemRoles[0] != "role_review_lead" {
		t.Errorf("work_item_roles = %v, want [role_review_lead]", app["work_item_roles"])
	}
	// Only the caller's own roles are listed: role_unheld stays private.
	shared, _ := json.Marshal(app["shared_access"])
	if want := `[{"columns":["id","title"],"roles":["role_review_lead"],"table":"cap_work.work_items"},` +
		`{"columns":["id"],"roles":["role_review"],"table":"core.users"}]`; string(shared) != want {
		t.Errorf("shared_access = %s, want %s", shared, want)
	}
	for _, field := range []string{"sharedAccess", "columns", "workflows", "privateMetadata"} {
		if _, leaked := app[field]; leaked {
			t.Errorf("apps response exposed %s", field)
		}
	}

	if code, _ := call(t, h, "/api/registry/apps", "", ""); code != http.StatusUnauthorized {
		t.Fatalf("without a token: %d, want 401", code)
	}
	none := Handler(NewResolver(&fakeAuthn{name: "Alice", roles: []string{"role_auditor"}}, &fakeStore{status: "ACTIVE", grants: []Grant{{Role: "role_auditor"}}}, time.Minute))
	code, body = call(t, none, "/api/registry/apps", "good", "")
	if list, ok := body["apps"].([]any); code != http.StatusOK || !ok || len(list) != 0 {
		t.Fatalf("a caller without application roles: %d %v, want an empty list", code, body)
	}
}

func TestAppsHidesRulesOfRolesTheCallerDoesNotHold(t *testing.T) {
	spec := json.RawMessage(`{
		"capabilities":["cap-process"],
		"tables":[{
			"name":"domain.review_requests",
			"columns":[{"name":"note","type":"text","nullable":true}],
			"access":{
				"select":[
					{"role":"role_review","scope":"own","columns":["note"]},
					{"role":"role_review_lead","scope":"department","columns":["note"],"recordFilter":{"status":{"_neq":"DRAFT"}}}
				],
				"insert":[{"role":"role_review","columns":["note"]}],
				"delete":[{"role":"role_review_lead"}]
			},
			"ui":{"listColumns":["note"],"formFields":[],"actions":["approve","submit"]},
			"stateMachine":{
				"initial":"DRAFT","editableStates":["DRAFT"],"terminalStates":["APPROVED"],
				"commands":[
					{"name":"approve","from":["SUBMITTED"],"to":"APPROVED","allowedRoles":["role_review_lead","role_review"],"recordFilter":{"assigned_to":{"_eq":"X-Hasura-User-Id"}}},
					{"name":"submit","from":["DRAFT"],"to":"SUBMITTED","allowedRoles":["role_review_lead"]}
				]
			}
		}]
	}`)
	store := &fakeStore{status: "ACTIVE",
		grants: []Grant{{Role: "role_review", AppID: "review"}},
		apps:   []App{{AppID: "review", DisplayName: "Review", Version: "1", Spec: spec}},
	}
	code, body := call(t, Handler(NewResolver(&fakeAuthn{name: "Alice", roles: []string{"role_review"}}, store, time.Minute)), "/api/registry/apps", "good", "")
	if code != http.StatusOK {
		t.Fatalf("apps: %d %v", code, body)
	}
	apps, _ := body["apps"].([]any)
	if len(apps) != 1 {
		t.Fatalf("apps = %v", body["apps"])
	}
	table := apps[0].(map[string]any)["tables"].([]any)[0].(map[string]any)
	access := table["access"].(map[string]any)
	selectRules := access["select"].([]any)
	if len(selectRules) != 1 || selectRules[0].(map[string]any)["role"] != "role_review" {
		t.Fatalf("select rules = %v, want only role_review", access["select"])
	}
	if _, leaked := selectRules[0].(map[string]any)["recordFilter"]; leaked {
		t.Errorf("the held role's own recordFilter must stay: %v", selectRules[0])
	}
	if insert := access["insert"].([]any); len(insert) != 1 || insert[0].(map[string]any)["role"] != "role_review" {
		t.Errorf("insert rules = %v, want only role_review", access["insert"])
	}
	// A delete rule for another role's rule set is dropped whole.
	if del, ok := access["delete"].([]any); !ok || len(del) != 0 {
		t.Errorf("delete rules = %v, want an empty list for the caller's roles", access["delete"])
	}
	commands := table["stateMachine"].(map[string]any)["commands"].([]any)
	if len(commands) != 1 {
		t.Fatalf("commands = %v, want only those a held role may run", commands)
	}
	approve := commands[0].(map[string]any)
	if approve["name"] != "approve" {
		t.Fatalf("kept command = %v, want approve", approve)
	}
	allowed := approve["allowedRoles"].([]any)
	if len(allowed) != 1 || allowed[0] != "role_review" {
		t.Errorf("allowedRoles = %v, want only the caller's role", allowed)
	}
	// Everything else still describes the table and is untouched.
	if table["ui"] == nil || len(table["columns"].([]any)) != 1 || len(table["stateMachine"].(map[string]any)["terminalStates"].([]any)) != 1 {
		t.Errorf("non-role table details were dropped: %v", table)
	}
}

func TestAppsIncludesCapabilityOnlyKnowledge(t *testing.T) {
	store := &fakeStore{status: "ACTIVE", grants: []Grant{{Role: "role_library_user", AppID: "library"}}, apps: []App{{AppID: "library", DisplayName: "Library", Version: "1", Spec: json.RawMessage(`{"capabilities":["cap-process","cap-ai"],"roles":[{"name":"role_library_user"}],"tables":[],"knowledge":{"version":1,"personalLibrary":{"enabled":true,"allowedRoles":["role_library_user"]}}}`)}}}
	code, body := call(t, Handler(NewResolver(&fakeAuthn{roles: []string{"role_library_user"}}, store, 0)), "/api/registry/apps", "good", "")
	apps, _ := body["apps"].([]any)
	if code != 200 || len(apps) != 1 {
		t.Fatal("capability-only library not discoverable", code, body)
	}
	app := apps[0].(map[string]any)
	if app["knowledge"] == nil {
		t.Fatal("knowledge metadata lost")
	}
	if roles, ok := app["work_item_roles"].([]any); !ok || len(roles) != 0 {
		t.Errorf("work_item_roles = %v, want an empty JSON array", app["work_item_roles"])
	}
	if shared, ok := app["shared_access"].([]any); !ok || len(shared) != 0 {
		t.Errorf("shared_access = %v, want an empty JSON array", app["shared_access"])
	}
}
