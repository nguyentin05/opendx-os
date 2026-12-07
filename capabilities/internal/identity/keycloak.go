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
	"strconv"
	"strings"
	"sync"
	"time"

	"github.com/opendx-os/opendx-os/capabilities/internal/auth"
	"github.com/opendx-os/opendx-os/capabilities/internal/authz"
	"github.com/opendx-os/opendx-os/capabilities/internal/telemetry"
)

// runtimeClientID owns the platform's role names: a client role mapping there
// is a role assignment (ADR 0017).
const runtimeClientID = "dxos-runtime"

// KeycloakAdmin is the identity provider of role administration and the mirror.
var _ authz.IdentityProvider = (*KeycloakAdmin)(nil)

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

	mu         sync.Mutex
	clientUUID string // internal id of the runtime client, looked up once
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
	if !auth.UUID.MatchString(created.ID) {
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
	if !auth.UUID.MatchString(representation.ID) {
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
		// Only a new address needs verifying again; an edit form resends the old one.
		if current, _ := representation["email"].(string); !strings.EqualFold(current, *patch.Email) {
			representation["emailVerified"] = false
		}
		representation["email"] = *patch.Email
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
	if !auth.UUID.MatchString(updated.ID) {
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

// keycloakRole is the part of a client-role representation that a mapping needs.
type keycloakRole struct {
	ID   string `json:"id"`
	Name string `json:"name"`
}

// runtimeClient returns the internal id of the runtime client, looked up once
// and cached; concurrent callers may repeat the lookup harmlessly.
func (k *KeycloakAdmin) runtimeClient(ctx context.Context) (string, error) {
	k.mu.Lock()
	cached := k.clientUUID
	k.mu.Unlock()
	if cached != "" {
		return cached, nil
	}
	target := "/admin/realms/" + url.PathEscape(k.realm) + "/clients?clientId=" + url.QueryEscape(runtimeClientID)
	var clients []struct {
		ID       string `json:"id"`
		ClientID string `json:"clientId"`
	}
	if _, err := k.call(ctx, http.MethodGet, target, nil, &clients, http.StatusOK); err != nil {
		return "", err
	}
	for _, c := range clients {
		if c.ClientID == runtimeClientID && c.ID != "" {
			k.mu.Lock()
			k.clientUUID = c.ID
			k.mu.Unlock()
			return c.ID, nil
		}
	}
	return "", fmt.Errorf("keycloak: client %s not found", runtimeClientID)
}

// role reads a client role by name; a 404 means the operator has not created
// the role in Keycloak yet.
func (k *KeycloakAdmin) role(ctx context.Context, clientID, name string) (keycloakRole, error) {
	target := "/admin/realms/" + url.PathEscape(k.realm) + "/clients/" + url.PathEscape(clientID) + "/roles/" + url.PathEscape(name)
	var role keycloakRole
	if _, err := k.call(ctx, http.MethodGet, target, nil, &role, http.StatusOK); err != nil {
		var provider *ProviderError
		if errors.As(err, &provider) && provider.Status == http.StatusNotFound {
			return keycloakRole{}, authz.ErrRoleUnavailable
		}
		return keycloakRole{}, err
	}
	return role, nil
}

func (k *KeycloakAdmin) mappingPath(clientID, userID string) string {
	return "/admin/realms/" + url.PathEscape(k.realm) + "/users/" + url.PathEscape(userID) +
		"/role-mappings/clients/" + url.PathEscape(clientID)
}

// setRole adds (POST) or removes (DELETE) one client-role mapping. The role is
// resolved first, so a later 404 can only mean Keycloak does not know the user.
func (k *KeycloakAdmin) setRole(ctx context.Context, userID, name, method string) error {
	clientID, err := k.runtimeClient(ctx)
	if err != nil {
		return err
	}
	representation, err := k.role(ctx, clientID, name)
	if err != nil {
		return err
	}
	_, err = k.call(ctx, method, k.mappingPath(clientID, userID), []keycloakRole{representation}, nil, http.StatusNoContent)
	if err != nil {
		var provider *ProviderError
		if errors.As(err, &provider) && provider.Status == http.StatusNotFound {
			return authz.ErrUnknownUser
		}
	}
	return err
}

// MapRole gives user the client role name of dxos-runtime.
func (k *KeycloakAdmin) MapRole(ctx context.Context, userID, name string) error {
	return k.setRole(ctx, userID, name, http.MethodPost)
}

// UnmapRole takes the client role name of dxos-runtime from user.
func (k *KeycloakAdmin) UnmapRole(ctx context.Context, userID, name string) error {
	return k.setRole(ctx, userID, name, http.MethodDelete)
}

// accountPage and accountLimit bound one read of the realm's accounts.
const accountPage, accountLimit = 200, 20000

// errTooManyAccounts keeps a realm larger than accountLimit from being read as complete.
var errTooManyAccounts = errors.New("the realm has more accounts than one read covers")

// List returns every account of the realm, one page at a time; a read it
// cannot finish is an error, never a partial list.
func (k *KeycloakAdmin) List(ctx context.Context) ([]authz.Person, error) {
	var people []authz.Person
	for first := 0; ; first += accountPage {
		if first >= accountLimit {
			return nil, errTooManyAccounts
		}
		target := "/admin/realms/" + url.PathEscape(k.realm) + "/users?briefRepresentation=true&first=" +
			strconv.Itoa(first) + "&max=" + strconv.Itoa(accountPage)
		var page []keycloakAccount
		if _, err := k.call(ctx, http.MethodGet, target, nil, &page, http.StatusOK); err != nil {
			return nil, err
		}
		for _, a := range page {
			if !auth.UUID.MatchString(a.ID) {
				continue
			}
			account := a.account()
			people = append(people, authz.Person{
				Principal: auth.Principal{Subject: account.ID, Email: account.Email, Name: account.displayName()},
				Enabled:   account.Enabled,
				Service:   strings.HasPrefix(account.Username, "service-account-"),
			})
		}
		if len(page) < accountPage {
			return people, nil
		}
	}
}

// roleMemberPage bounds one page of role members.
const roleMemberPage = 100

// ClientRoles returns every client role of dxos-runtime, one page at a time.
// The mirror treats a name that does not start with role_ as foreign: it would
// reach Hasura as a privileged role (ADR 0017).
func (k *KeycloakAdmin) ClientRoles(ctx context.Context) ([]string, error) {
	clientID, err := k.runtimeClient(ctx)
	if err != nil {
		return nil, err
	}
	target := "/admin/realms/" + url.PathEscape(k.realm) + "/clients/" + url.PathEscape(clientID) + "/roles"
	names := []string{}
	for first := 0; ; first += roleMemberPage {
		pageTarget := target + "?first=" + strconv.Itoa(first) + "&max=" + strconv.Itoa(roleMemberPage)
		var page []keycloakRole
		if _, err := k.call(ctx, http.MethodGet, pageTarget, nil, &page, http.StatusOK); err != nil {
			return nil, err
		}
		for _, role := range page {
			names = append(names, role.Name)
		}
		if len(page) < roleMemberPage {
			return names, nil
		}
	}
}

// RoleMembers returns the ids of the users who hold the client role name
// directly, one page at a time. A 404 means Keycloak does not know the role.
func (k *KeycloakAdmin) RoleMembers(ctx context.Context, name string) ([]string, error) {
	clientID, err := k.runtimeClient(ctx)
	if err != nil {
		return nil, err
	}
	target := "/admin/realms/" + url.PathEscape(k.realm) + "/clients/" + url.PathEscape(clientID) +
		"/roles/" + url.PathEscape(name) + "/users"
	members := []string{}
	for first := 0; ; first += roleMemberPage {
		pageTarget := target + "?first=" + strconv.Itoa(first) + "&max=" + strconv.Itoa(roleMemberPage)
		var page []struct {
			ID string `json:"id"`
		}
		if _, err := k.call(ctx, http.MethodGet, pageTarget, nil, &page, http.StatusOK); err != nil {
			var provider *ProviderError
			if errors.As(err, &provider) && provider.Status == http.StatusNotFound {
				return nil, authz.ErrRoleUnavailable
			}
			return nil, err
		}
		for _, u := range page {
			if auth.UUID.MatchString(u.ID) {
				members = append(members, strings.ToLower(u.ID))
			}
		}
		if len(page) < roleMemberPage {
			return members, nil
		}
	}
}
