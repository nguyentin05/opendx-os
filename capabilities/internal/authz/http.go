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
	"errors"
	"fmt"
	"net/http"
	"slices"
	"strings"
	"time"

	"github.com/opendx-os/opendx-os/capabilities/internal/auth"
	"github.com/opendx-os/opendx-os/capabilities/internal/registry"
	"github.com/opendx-os/opendx-os/capabilities/internal/telemetry"
)

// Handler serves:
//
//	GET /hasura       Hasura's authentication webhook (GET mode). Hasura
//	                  forwards the client's headers; the caller acts as the
//	                  role named in X-Hasura-Role, which they must hold. With
//	                  no X-Hasura-Role, a caller holding exactly one role acts
//	                  as it. The answer expires after SubscriptionMaxAge, so
//	                  Hasura closes a subscription's WebSocket then and the
//	                  client must authorize again (a revoked role or a
//	                  disabled account stops receiving updates).
//	GET /api/auth/me  The caller's identity and the roles they hold, so the UI
//	                  can offer a role switcher. Routed through the gateway.
//	                  In AUTH_MODE=jwt Hasura admits only the caller's client
//	                  roles from the token, so only the roles of this request's
//	                  token are listed (ADR 0016): a role granted in the mirror
//	                  appears when the token is refreshed.
//	GET /api/auth/apps
//	                  The installed applications the caller holds a role in,
//	                  each with the roles they hold there and its tables as
//	                  declared in the manifest (columns, access rules, state
//	                  machine, ui), plus held roles eligible for work-item
//	                  discovery. Access rules and command details are narrowed
//	                  to the roles the caller holds. Hasura and cap-process
//	                  enforce access on every request. In AUTH_MODE=jwt only
//	                  the roles of this request's token are listed.
//	GET /healthz
//
// SubscriptionMaxAge bounds how long a subscription keeps the authorization it
// opened with: Hasura authorizes a WebSocket once, at connection time.
const SubscriptionMaxAge = 60 * time.Second

func Handler(r *Resolver) http.Handler {
	mux := http.NewServeMux()
	mux.HandleFunc("GET /healthz", func(w http.ResponseWriter, _ *http.Request) {
		body := map[string]any{"status": "ok"}
		if report, ok := r.MirrorHealth(); ok {
			body["role_mirror"] = report
			if len(report.ForeignRoles) > 0 {
				// A client role outside the platform's naming rule would grant
				// whatever it names (ADR 0016): report unhealthy until the
				// operator deletes it.
				body["status"] = "degraded"
				body["foreign_roles"] = report.ForeignRoles
				writeJSON(w, http.StatusServiceUnavailable, body)
				return
			}
		}
		writeJSON(w, http.StatusOK, body)
	})
	mux.HandleFunc("GET /hasura", func(w http.ResponseWriter, req *http.Request) {
		token, found := strings.CutPrefix(req.Header.Get("Authorization"), "Bearer ")
		if !found || strings.TrimSpace(token) == "" {
			deny(w, "bearer token required")
			return
		}
		id, err := r.Authorize(req.Context(), strings.TrimSpace(token), strings.TrimSpace(req.Header.Get("X-Hasura-Role")))
		switch {
		case errors.Is(err, auth.ErrUnauthenticated):
			deny(w, "invalid token or disabled account")
			return
		case errors.Is(err, auth.ErrForbidden):
			deny(w, "role not held; name one held role in X-Hasura-Role")
			return
		case err != nil:
			telemetry.Logger(req.Context()).Error("authorization lookup failed", "error", err)
			writeJSON(w, http.StatusServiceUnavailable, map[string]string{"error": "authorization unavailable"})
			return
		}
		writeJSON(w, http.StatusOK, map[string]string{
			"X-Hasura-User-Id": id.UserID,
			"X-Hasura-Role":    id.Role,
			// Read by Hasura for WebSocket connections only (ADR 0007).
			"Cache-Control": fmt.Sprintf("max-age=%d", int(SubscriptionMaxAge.Seconds())),
		})
	})
	mux.HandleFunc("GET /api/auth/me", func(w http.ResponseWriter, req *http.Request) {
		s, ok := resolve(w, req, r)
		if !ok {
			return
		}
		writeJSON(w, http.StatusOK, map[string]any{
			"id":           s.User.Subject,
			"email":        s.User.Email,
			"display_name": s.User.Name,
			"roles":        offeredGrants(r, s),
		})
	})
	mux.HandleFunc("GET /api/auth/apps", func(w http.ResponseWriter, req *http.Request) {
		s, ok := resolve(w, req, r)
		if !ok {
			return
		}
		held := map[string][]Grant{}
		var ids []string
		for _, g := range offeredGrants(r, s) {
			if g.AppID == "" {
				continue
			}
			if held[g.AppID] == nil {
				ids = append(ids, g.AppID)
			}
			held[g.AppID] = append(held[g.AppID], g)
		}
		apps, err := r.store.Apps(req.Context(), ids)
		if err != nil {
			telemetry.Logger(req.Context()).Error("application lookup failed", "error", err)
			writeJSON(w, http.StatusServiceUnavailable, map[string]string{"error": "registry unavailable"})
			return
		}
		out := []map[string]any{}
		for _, a := range apps {
			var spec struct {
				Capabilities []string               `json:"capabilities"`
				Knowledge    *registry.KnowledgeDef `json:"knowledge,omitempty"`
				Tables       json.RawMessage        `json:"tables"`
				SharedAccess []struct {
					Table   string   `json:"table"`
					Roles   []string `json:"roles"`
					Columns []string `json:"columns"`
				} `json:"sharedAccess"`
			}
			// A definition stored before spec.tables has nothing the UI can show.
			if json.Unmarshal(a.Spec, &spec) != nil || len(spec.Tables) == 0 {
				continue
			}
			var tables []json.RawMessage
			if json.Unmarshal(spec.Tables, &tables) != nil {
				continue
			}
			if len(tables) == 0 {
				if _, err := registry.Decode(a.AppID, a.DisplayName, a.Version, a.Spec); err != nil {
					continue
				}
			}
			// Access rules and command details belong to individual roles. Keep
			// only the entries of the roles this caller holds, so one role does
			// not learn another role's filters or commands.
			appRoles := held[a.AppID]
			heldRoles := map[string]bool{}
			for _, grant := range appRoles {
				heldRoles[grant.Role] = true
			}
			filtered := make([]json.RawMessage, 0, len(tables))
			malformed := false
			for _, table := range tables {
				value, err := filterTable(table, heldRoles)
				if err != nil {
					malformed = true
					break
				}
				filtered = append(filtered, value)
			}
			if malformed {
				continue
			}
			eligible := map[string]bool{}
			for _, access := range spec.SharedAccess {
				if access.Table != "cap_work.work_items" {
					continue
				}
				for _, role := range access.Roles {
					eligible[role] = true
				}
			}
			workItemRoles := []string{}
			for _, grant := range appRoles {
				if eligible[grant.Role] {
					workItemRoles = append(workItemRoles, grant.Role)
				}
			}
			// The shared tables the caller's own roles may read; roles the caller
			// does not hold stay private, like the rest of sharedAccess.
			sharedAccess := []map[string]any{}
			for _, access := range spec.SharedAccess {
				roles := []string{}
				for _, grant := range appRoles {
					if slices.Contains(access.Roles, grant.Role) {
						roles = append(roles, grant.Role)
					}
				}
				if len(roles) > 0 {
					sharedAccess = append(sharedAccess, map[string]any{"table": access.Table, "roles": roles, "columns": access.Columns})
				}
			}
			out = append(out, map[string]any{
				"app_id":          a.AppID,
				"display_name":    a.DisplayName,
				"version":         a.Version,
				"capabilities":    spec.Capabilities,
				"roles":           appRoles,
				"tables":          filtered,
				"knowledge":       spec.Knowledge,
				"work_item_roles": workItemRoles,
				"shared_access":   sharedAccess,
			})
		}
		writeJSON(w, http.StatusOK, map[string]any{"apps": out})
	})
	if r.directory != nil {
		registerAdmin(mux, r)
	}
	return mux
}

// filterTable narrows a manifest table to heldRoles: access rules are kept only
// for held roles, and each command keeps only those allowedRoles. Everything
// else (columns, ui, stateMachine states, foreign keys) describes the table, not
// a role, and is returned unchanged.
func filterTable(raw json.RawMessage, heldRoles map[string]bool) (json.RawMessage, error) {
	var table map[string]json.RawMessage
	if err := json.Unmarshal(raw, &table); err != nil {
		return nil, err
	}
	if access, ok := table["access"]; ok {
		filtered, err := filterAccess(access, heldRoles)
		if err != nil {
			return nil, err
		}
		table["access"] = filtered
	}
	if stateMachine, ok := table["stateMachine"]; ok {
		filtered, err := filterStateMachine(stateMachine, heldRoles)
		if err != nil {
			return nil, err
		}
		table["stateMachine"] = filtered
	}
	return json.Marshal(table)
}

// filterAccess keeps only the rules whose role the caller holds, per operation.
func filterAccess(raw json.RawMessage, heldRoles map[string]bool) (json.RawMessage, error) {
	var access map[string]json.RawMessage
	if err := json.Unmarshal(raw, &access); err != nil {
		return nil, err
	}
	for operation, rules := range access {
		var entries []json.RawMessage
		if err := json.Unmarshal(rules, &entries); err != nil {
			return nil, err
		}
		kept := make([]json.RawMessage, 0, len(entries))
		for _, entry := range entries {
			var rule struct {
				Role string `json:"role"`
			}
			if err := json.Unmarshal(entry, &rule); err != nil {
				return nil, err
			}
			if heldRoles[rule.Role] {
				kept = append(kept, entry)
			}
		}
		filtered, err := json.Marshal(kept)
		if err != nil {
			return nil, err
		}
		access[operation] = filtered
	}
	return json.Marshal(access)
}

// filterStateMachine keeps each command's allowedRoles, narrowed to held roles.
// A command no held role may run is dropped, along with its recordFilter and
// payload, which the caller has no use for.
func filterStateMachine(raw json.RawMessage, heldRoles map[string]bool) (json.RawMessage, error) {
	var machine map[string]json.RawMessage
	if err := json.Unmarshal(raw, &machine); err != nil {
		return nil, err
	}
	commands, ok := machine["commands"]
	if !ok {
		return raw, nil
	}
	var entries []json.RawMessage
	if err := json.Unmarshal(commands, &entries); err != nil {
		return nil, err
	}
	kept := make([]json.RawMessage, 0, len(entries))
	for _, entry := range entries {
		var command map[string]json.RawMessage
		if err := json.Unmarshal(entry, &command); err != nil {
			return nil, err
		}
		var allowed []string
		if roles, ok := command["allowedRoles"]; ok {
			if err := json.Unmarshal(roles, &allowed); err != nil {
				return nil, err
			}
		}
		narrowed := []string{}
		for _, role := range allowed {
			if heldRoles[role] {
				narrowed = append(narrowed, role)
			}
		}
		if len(narrowed) == 0 {
			continue
		}
		encoded, err := json.Marshal(narrowed)
		if err != nil {
			return nil, err
		}
		command["allowedRoles"] = encoded
		value, err := json.Marshal(command)
		if err != nil {
			return nil, err
		}
		kept = append(kept, value)
	}
	encoded, err := json.Marshal(kept)
	if err != nil {
		return nil, err
	}
	machine["commands"] = encoded
	return json.Marshal(machine)
}

// offeredGrants narrows the caller's grants to the roles the UI may act as.
// In MirrorApply, Hasura reads roles from the token, so a grant is offered only
// once this request's token carries it: a role granted in the mirror but not
// yet in the token stays hidden until the grantee refreshes. In MirrorShadow
// Hasura asks the webhook, so every mirrored grant is offered as before.
func offeredGrants(r *Resolver, s *Session) []Grant {
	if r.mirrorMode != MirrorApply {
		return s.Grants
	}
	inToken := make(map[string]bool, len(s.User.Roles))
	for _, role := range s.User.Roles {
		inToken[role] = true
	}
	offered := make([]Grant, 0, len(s.Grants))
	for _, g := range s.Grants {
		if inToken[g.Role] {
			offered = append(offered, g)
		}
	}
	return offered
}

func resolve(w http.ResponseWriter, req *http.Request, r *Resolver) (*Session, bool) {
	token, found := strings.CutPrefix(req.Header.Get("Authorization"), "Bearer ")
	if !found || strings.TrimSpace(token) == "" {
		deny(w, "bearer token required")
		return nil, false
	}
	s, err := r.Resolve(req.Context(), strings.TrimSpace(token))
	switch {
	case errors.Is(err, ErrUnauthenticated):
		deny(w, "invalid token or disabled account")
		return nil, false
	case err != nil:
		telemetry.Logger(req.Context()).Error("authorization lookup failed", "error", err)
		writeJSON(w, http.StatusServiceUnavailable, map[string]string{"error": "authorization unavailable"})
		return nil, false
	}
	return s, true
}

// deny answers 401, which Hasura turns into an access-denied response.
func deny(w http.ResponseWriter, reason string) {
	writeJSON(w, http.StatusUnauthorized, map[string]string{"error": reason})
}

func writeJSON(w http.ResponseWriter, status int, body any) {
	w.Header().Set("Content-Type", "application/json")
	w.WriteHeader(status)
	_ = json.NewEncoder(w).Encode(body) // Best-effort; the client may have gone.
}
