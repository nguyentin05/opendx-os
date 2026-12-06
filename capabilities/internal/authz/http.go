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
	"strings"
	"time"

	"github.com/opendx-os/opendx-os/capabilities/internal/auth"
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
//	GET /api/registry/apps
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
	registerRegistry(mux, r)
	if r.directory != nil {
		registerAdmin(mux, r)
	}
	return mux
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
