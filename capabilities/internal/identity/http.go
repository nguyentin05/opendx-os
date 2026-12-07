// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 DX-OS Open-Core Contributors

// Package identity serves account administration through the dxos-identity
// binary. Keycloak owns accounts; the platform only mirrors them and
// records the operator's audit actions. Departments remain cap-hr data.
package identity

import (
	"context"
	"crypto/rand"
	"encoding/base64"
	"encoding/json"
	"errors"
	"io"
	"log"
	"net/http"
	"net/mail"
	"regexp"
	"strings"
	"unicode"
	"unicode/utf8"

	"github.com/opendx-os/opendx-os/capabilities/internal/auth"
	"github.com/opendx-os/opendx-os/capabilities/internal/authz"
)

var logf = log.Printf

var prohibited = regexp.MustCompile(`[\x00-\x1f\x7f<>&"%/\\={}\[\]]`)

// Sessions resolves callers and drops an account's cached grants after a change.
type Sessions interface {
	Resolve(ctx context.Context, token string) (*authz.Session, error)
	ForgetAccount(userID string)
}

// Handler serves operator-only account administration through provider.
func Handler(sessions Sessions, store AccountStore, provider Accounts) http.Handler {
	h := handler{sessions: sessions, store: store, provider: provider}
	mux := http.NewServeMux()
	mux.HandleFunc("GET /api/identity/users/{user_id}", h.get)
	mux.HandleFunc("POST /api/identity/users", h.create)
	mux.HandleFunc("PATCH /api/identity/users/{user_id}", h.update)
	mux.HandleFunc("POST /api/identity/users/{user_id}/password-reset", h.reset)
	return mux
}

type handler struct {
	sessions Sessions
	store    AccountStore
	provider Accounts
}

func (h handler) operator(w http.ResponseWriter, req *http.Request) (*authz.Session, bool) {
	token, found := strings.CutPrefix(req.Header.Get("Authorization"), "Bearer ")
	if !found || strings.TrimSpace(token) == "" {
		fail(w, http.StatusUnauthorized, "bearer token required")
		return nil, false
	}
	s, err := h.sessions.Resolve(req.Context(), strings.TrimSpace(token))
	switch {
	case errors.Is(err, authz.ErrUnauthenticated):
		fail(w, http.StatusUnauthorized, "invalid token or disabled account")
		return nil, false
	case err != nil:
		logf("identity authorization failed: %v", err)
		fail(w, http.StatusServiceUnavailable, "authorization unavailable")
		return nil, false
	case !s.Holds(authz.OperatorRole):
		fail(w, http.StatusForbidden, "role_operator is required")
		return nil, false
	}
	return s, true
}

type createRequest struct {
	Username  string  `json:"username"`
	Email     string  `json:"email"`
	FirstName string  `json:"first_name"`
	LastName  string  `json:"last_name"`
	OrgUnitID *string `json:"org_unit_id,omitempty"`
}

func validEmail(email string) bool {
	address, err := mail.ParseAddress(email)
	return err == nil && address.Address == email && utf8.RuneCountInString(email) <= 255
}

func validName(name string) bool {
	return name != "" && utf8.RuneCountInString(name) <= 255 && !prohibited.MatchString(name)
}

func (h handler) create(w http.ResponseWriter, req *http.Request) {
	s, ok := h.operator(w, req)
	if !ok {
		return
	}
	var input createRequest
	if !decode(w, req, &input) {
		return
	}
	input.Email = strings.TrimSpace(input.Email)
	input.FirstName = strings.TrimSpace(input.FirstName)
	input.LastName = strings.TrimSpace(input.LastName)
	if utf8.RuneCountInString(input.Username) < 3 || utf8.RuneCountInString(input.Username) > 255 ||
		prohibited.MatchString(input.Username) || strings.IndexFunc(input.Username, unicode.IsSpace) >= 0 ||
		!validEmail(input.Email) || !validName(input.FirstName) || !validName(input.LastName) {
		fail(w, http.StatusBadRequest, "invalid username, email, first_name or last_name")
		return
	}
	if input.OrgUnitID != nil && *input.OrgUnitID != "" && !auth.UUID.MatchString(*input.OrgUnitID) {
		fail(w, http.StatusBadRequest, "org_unit_id must be a department id")
		return
	}
	password, err := temporaryPassword()
	if err != nil {
		logf("temporary password generation failed: %v", err)
		fail(w, http.StatusServiceUnavailable, "identity administration unavailable")
		return
	}
	account, err := h.provider.CreateAccount(req.Context(), Account{Username: input.Username,
		Email: input.Email, FirstName: input.FirstName, LastName: input.LastName}, password)
	if writeProviderError(w, err) {
		return
	}
	if err := h.store.RecordAccount(req.Context(), s.User.Subject, "CREATE_ACCOUNT", account); err != nil {
		if errors.Is(err, ErrConflict) {
			fail(w, http.StatusConflict, "username or email is already taken")
			return
		}
		logf("account %s exists in Keycloak but is not mirrored or audited: %v", account.ID, err)
		respond(w, http.StatusServiceUnavailable, map[string]string{
			"error": "account created in Keycloak but not recorded; reset its password to recover",
			"id":    account.ID,
		})
		return
	}
	account.TemporaryPassword = password
	respond(w, http.StatusCreated, account)
}

func (h handler) get(w http.ResponseWriter, req *http.Request) {
	if _, ok := h.operator(w, req); !ok {
		return
	}
	id := req.PathValue("user_id")
	if !auth.UUID.MatchString(id) {
		fail(w, http.StatusNotFound, "unknown account")
		return
	}
	account, err := h.provider.GetAccount(req.Context(), id)
	if writeProviderError(w, err) {
		return
	}
	respond(w, http.StatusOK, account)
}

func (h handler) update(w http.ResponseWriter, req *http.Request) {
	s, ok := h.operator(w, req)
	if !ok {
		return
	}
	id := req.PathValue("user_id")
	if !auth.UUID.MatchString(id) {
		fail(w, http.StatusNotFound, "unknown account")
		return
	}
	var patch AccountPatch
	if !decode(w, req, &patch) {
		return
	}
	if patch.Email == nil && patch.FirstName == nil && patch.LastName == nil && patch.Enabled == nil {
		fail(w, http.StatusBadRequest, "at least one account field is required")
		return
	}
	if patch.Enabled != nil && !*patch.Enabled && strings.EqualFold(id, s.User.Subject) {
		fail(w, http.StatusConflict, "you cannot disable your own account")
		return
	}
	if patch.Email != nil {
		email := strings.TrimSpace(*patch.Email)
		patch.Email = &email
		if !validEmail(email) {
			fail(w, http.StatusBadRequest, "invalid email")
			return
		}
	}
	for name, value := range map[string]**string{"first_name": &patch.FirstName, "last_name": &patch.LastName} {
		if *value == nil {
			continue
		}
		trimmed := strings.TrimSpace(**value)
		*value = &trimmed
		if !validName(trimmed) {
			fail(w, http.StatusBadRequest, "invalid "+name)
			return
		}
	}
	if h.serviceAccount(w, req, id) {
		return
	}
	account, err := h.provider.UpdateAccount(req.Context(), id, patch)
	if writeProviderError(w, err) {
		return
	}
	action := "UPDATE_ACCOUNT"
	if patch.Enabled != nil && !*patch.Enabled {
		action = "DISABLE_ACCOUNT"
	}
	if err := h.store.RecordAccount(req.Context(), s.User.Subject, action, account); err != nil {
		writeStoreError(w, err)
		return
	}
	h.sessions.ForgetAccount(account.ID)
	respond(w, http.StatusOK, account)
}

func (h handler) reset(w http.ResponseWriter, req *http.Request) {
	s, ok := h.operator(w, req)
	if !ok {
		return
	}
	id := req.PathValue("user_id")
	if !auth.UUID.MatchString(id) {
		fail(w, http.StatusNotFound, "unknown account")
		return
	}
	if h.serviceAccount(w, req, id) {
		return
	}
	password, err := temporaryPassword()
	if err != nil {
		logf("temporary password generation failed: %v", err)
		fail(w, http.StatusServiceUnavailable, "identity administration unavailable")
		return
	}
	if err := h.provider.ResetPassword(req.Context(), id, password); writeProviderError(w, err) {
		return
	}
	if err := h.store.RecordAccount(req.Context(), s.User.Subject, "RESET_PASSWORD", Account{ID: id}); err != nil {
		writeStoreError(w, err)
		return
	}
	h.sessions.ForgetAccount(id)
	respond(w, http.StatusOK, map[string]string{"temporary_password": password})
}

// serviceAccount refuses a client's service account before Keycloak is
// changed: the platform runs on these accounts, and the database refuses the
// change only after Keycloak would already have made it.
func (h handler) serviceAccount(w http.ResponseWriter, req *http.Request, id string) bool {
	account, err := h.provider.GetAccount(req.Context(), id)
	if writeProviderError(w, err) {
		return true
	}
	if strings.HasPrefix(account.Username, "service-account-") {
		fail(w, http.StatusConflict, "platform service accounts cannot be administered here")
		return true
	}
	return false
}

func temporaryPassword() (string, error) {
	bytes := make([]byte, 24)
	if _, err := rand.Read(bytes); err != nil {
		return "", err
	}
	return base64.RawURLEncoding.EncodeToString(bytes), nil
}

func decode(w http.ResponseWriter, req *http.Request, target any) bool {
	req.Body = http.MaxBytesReader(w, req.Body, 16<<10)
	decoder := json.NewDecoder(req.Body)
	decoder.DisallowUnknownFields()
	if err := decoder.Decode(target); err != nil {
		fail(w, http.StatusBadRequest, "invalid JSON request")
		return false
	}
	if err := decoder.Decode(&struct{}{}); !errors.Is(err, io.EOF) {
		fail(w, http.StatusBadRequest, "one JSON object is required")
		return false
	}
	return true
}

func writeProviderError(w http.ResponseWriter, err error) bool {
	if err == nil {
		return false
	}
	var provider *ProviderError
	if errors.As(err, &provider) {
		switch provider.Status {
		case http.StatusBadRequest:
			fail(w, http.StatusBadRequest, "Keycloak rejected the account details")
		case http.StatusNotFound:
			fail(w, http.StatusNotFound, "unknown account")
		case http.StatusConflict:
			fail(w, http.StatusConflict, "username or email is already taken")
		default:
			logf("Keycloak account administration failed: %v", err)
			fail(w, http.StatusServiceUnavailable, "identity provider unavailable")
		}
		return true
	}
	logf("Keycloak account administration failed: %v", err)
	fail(w, http.StatusServiceUnavailable, "identity provider unavailable")
	return true
}

func writeStoreError(w http.ResponseWriter, err error) {
	if errors.Is(err, ErrConflict) {
		fail(w, http.StatusConflict, "username or email is already taken")
		return
	}
	logf("account mirror failed: %v", err)
	fail(w, http.StatusServiceUnavailable, "account mirror unavailable")
}

func fail(w http.ResponseWriter, status int, message string) {
	respond(w, status, map[string]string{"error": message})
}

func respond(w http.ResponseWriter, status int, body any) {
	w.Header().Set("Content-Type", "application/json")
	w.Header().Set("Cache-Control", "no-store")
	w.WriteHeader(status)
	_ = json.NewEncoder(w).Encode(body)
}
