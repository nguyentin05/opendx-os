// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 DX-OS Open-Core Contributors

package identity

import (
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"net/http"
	"net/url"
	"path"
	"regexp"
	"strings"
	"time"

	"github.com/opendx-os/opendx-os/capabilities/internal/auth"
	"github.com/opendx-os/opendx-os/capabilities/internal/telemetry"
)

var accountID = regexp.MustCompile(`^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$`)

// Account is one Keycloak account. TemporaryPassword is set only in the create
// or reset response; it is never read back from Keycloak or stored in Postgres.
type Account struct {
	ID                string `json:"id"`
	Username          string `json:"username"`
	Email             string `json:"email"`
	FirstName         string `json:"first_name"`
	LastName          string `json:"last_name"`
	Enabled           bool   `json:"enabled"`
	TemporaryPassword string `json:"temporary_password,omitempty"`
}

type keycloakAccount struct {
	ID        string `json:"id,omitempty"`
	Username  string `json:"username"`
	Email     string `json:"email"`
	FirstName string `json:"firstName"`
	LastName  string `json:"lastName"`
	Enabled   bool   `json:"enabled"`
}

type passwordCredential struct {
	Type      string `json:"type"`
	Value     string `json:"value"`
	Temporary bool   `json:"temporary"`
}

func (a Account) displayName() string {
	name := strings.TrimSpace(a.FirstName + " " + a.LastName)
	if name == "" {
		return a.Username
	}
	return name
}

func (a keycloakAccount) account() Account {
	return Account{ID: strings.ToLower(a.ID), Username: a.Username, Email: a.Email,
		FirstName: a.FirstName, LastName: a.LastName, Enabled: a.Enabled}
}

// AccountPatch contains the mutable fields of an account. Nil fields stay as
// they are in Keycloak. Username and account deletion are intentionally absent.
type AccountPatch struct {
	Email     *string `json:"email,omitempty"`
	FirstName *string `json:"first_name,omitempty"`
	LastName  *string `json:"last_name,omitempty"`
	Enabled   *bool   `json:"enabled,omitempty"`
}

// Accounts is the identity-provider behavior the administration API needs.
type Accounts interface {
	CreateAccount(ctx context.Context, account Account, temporaryPassword string) (Account, error)
	GetAccount(ctx context.Context, id string) (Account, error)
	UpdateAccount(ctx context.Context, id string, patch AccountPatch) (Account, error)
	ResetPassword(ctx context.Context, id, temporaryPassword string) error
}

// ProviderError reports a Keycloak status without returning its response body.
type ProviderError struct{ Status int }

func (e *ProviderError) Error() string { return fmt.Sprintf("keycloak answered %d", e.Status) }

// KeycloakAdmin uses the confidential dxos-identity-admin service account.
type KeycloakAdmin struct {
	base  string
	realm string
	token auth.TokenGetter
	http  *http.Client
}

// NewKeycloakAdmin constructs an account administrator for realm at baseURL.
func NewKeycloakAdmin(baseURL, realm, clientSecret string) (*KeycloakAdmin, error) {
	base := strings.TrimRight(baseURL, "/")
	credentials, err := auth.NewClientCredentials(base+"/realms/"+url.PathEscape(realm)+"/protocol/openid-connect/token",
		"dxos-identity-admin", clientSecret)
	if err != nil {
		return nil, err
	}
	return &KeycloakAdmin{base: base, realm: realm, token: credentials.Token,
		http: &http.Client{Timeout: 10 * time.Second, Transport: telemetry.Client(nil)}}, nil
}

func (k *KeycloakAdmin) call(ctx context.Context, method, target string, input, output any, wanted ...int) (http.Header, error) {
	token, err := k.token(ctx)
	if err != nil {
		return nil, err
	}
	var body io.Reader
	if input != nil {
		encoded, err := json.Marshal(input)
		if err != nil {
			return nil, err
		}
		body = bytes.NewReader(encoded)
	}
	req, err := http.NewRequestWithContext(ctx, method, k.base+target, body)
	if err != nil {
		return nil, err
	}
	req.Header.Set("Authorization", "Bearer "+token)
	if input != nil {
		req.Header.Set("Content-Type", "application/json")
	}
	response, err := k.http.Do(req)
	if err != nil {
		return nil, err
	}
	defer func() { _ = response.Body.Close() }()
	ok := false
	for _, status := range wanted {
		ok = ok || response.StatusCode == status
	}
	if !ok {
		_, _ = io.Copy(io.Discard, io.LimitReader(response.Body, 32<<10))
		return nil, &ProviderError{Status: response.StatusCode}
	}
	if output != nil {
		return response.Header, json.NewDecoder(io.LimitReader(response.Body, 1<<20)).Decode(output)
	}
	_, _ = io.Copy(io.Discard, io.LimitReader(response.Body, 32<<10))
	return response.Header, nil
}

func (k *KeycloakAdmin) userPath(id string) string {
	return "/admin/realms/" + url.PathEscape(k.realm) + "/users/" + url.PathEscape(id)
}

// CreateAccount creates an enabled Keycloak account with its temporary password
// in one request, so a failure cannot leave a passwordless account behind.
func (k *KeycloakAdmin) CreateAccount(ctx context.Context, account Account, temporaryPassword string) (Account, error) {
	created := keycloakAccount{Username: account.Username, Email: account.Email,
		FirstName: account.FirstName, LastName: account.LastName, Enabled: true}
	payload := struct {
		keycloakAccount
		EmailVerified bool                 `json:"emailVerified"`
		Credentials   []passwordCredential `json:"credentials"`
	}{keycloakAccount: created, EmailVerified: true,
		Credentials: []passwordCredential{{Type: "password", Value: temporaryPassword, Temporary: true}}}
	header, err := k.call(ctx, http.MethodPost, "/admin/realms/"+url.PathEscape(k.realm)+"/users",
		payload, nil, http.StatusCreated)
	if err != nil {
		return Account{}, err
	}
	location, err := url.Parse(header.Get("Location"))
	if err != nil {
		return Account{}, errors.New("keycloak returned an invalid account location")
	}
	created.ID = path.Base(location.Path)
	if !accountID.MatchString(created.ID) {
		return Account{}, errors.New("keycloak returned no account id")
	}
	return created.account(), nil
}

// GetAccount reads one account so an operator can prefill an edit form.
func (k *KeycloakAdmin) GetAccount(ctx context.Context, id string) (Account, error) {
	var representation keycloakAccount
	if _, err := k.call(ctx, http.MethodGet, k.userPath(id), nil, &representation, http.StatusOK); err != nil {
		return Account{}, err
	}
	if !accountID.MatchString(representation.ID) {
		return Account{}, errors.New("keycloak returned an invalid account")
	}
	return representation.account(), nil
}

// UpdateAccount updates the mutable fields and revokes sessions when disabling.
func (k *KeycloakAdmin) UpdateAccount(ctx context.Context, id string, patch AccountPatch) (Account, error) {
	var representation map[string]any
	if _, err := k.call(ctx, http.MethodGet, k.userPath(id), nil, &representation, http.StatusOK); err != nil {
		return Account{}, err
	}
	if patch.Email != nil {
		representation["email"] = *patch.Email
		representation["emailVerified"] = false
	}
	if patch.FirstName != nil {
		representation["firstName"] = *patch.FirstName
	}
	if patch.LastName != nil {
		representation["lastName"] = *patch.LastName
	}
	if patch.Enabled != nil {
		representation["enabled"] = *patch.Enabled
	}
	if _, err := k.call(ctx, http.MethodPut, k.userPath(id), representation, nil, http.StatusNoContent); err != nil {
		return Account{}, err
	}
	if patch.Enabled != nil && !*patch.Enabled {
		if err := k.logout(ctx, id); err != nil {
			return Account{}, err
		}
	}
	encoded, err := json.Marshal(representation)
	if err != nil {
		return Account{}, err
	}
	var updated keycloakAccount
	if err := json.Unmarshal(encoded, &updated); err != nil {
		return Account{}, err
	}
	if !accountID.MatchString(updated.ID) {
		return Account{}, errors.New("keycloak returned an invalid account")
	}
	return updated.account(), nil
}

func (k *KeycloakAdmin) resetPassword(ctx context.Context, id, temporaryPassword string) error {
	credential := passwordCredential{Type: "password", Temporary: true, Value: temporaryPassword}
	_, err := k.call(ctx, http.MethodPut, k.userPath(id)+"/reset-password", credential, nil, http.StatusNoContent)
	return err
}

func (k *KeycloakAdmin) logout(ctx context.Context, id string) error {
	_, err := k.call(ctx, http.MethodPost, k.userPath(id)+"/logout", nil, nil, http.StatusNoContent)
	return err
}

// ResetPassword replaces all sessions with one temporary-password sign-in.
func (k *KeycloakAdmin) ResetPassword(ctx context.Context, id, temporaryPassword string) error {
	if err := k.resetPassword(ctx, id, temporaryPassword); err != nil {
		return err
	}
	return k.logout(ctx, id)
}
