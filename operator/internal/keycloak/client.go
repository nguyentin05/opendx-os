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

// Package keycloak keeps the platform's role definitions as client roles of
// the Keycloak client dxos-runtime (ADR 0017). It uses only the standard
// library and the Keycloak Admin REST API.
package keycloak

import (
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"net/http"
	"net/url"
	"regexp"
	"sort"
	"strings"
	"sync"
	"time"
)

const (
	// Realm is the Keycloak realm the platform runs in.
	Realm = "dxos"
	// OperatorClientID is the confidential client whose service account holds
	// manage-clients, query-clients and view-clients.
	OperatorClientID = "dxos-operator-keycloak"
	// RuntimeClientID is the client whose client roles Hasura maps to
	// x-hasura-allowed-roles.
	RuntimeClientID = "dxos-runtime"

	requestTimeout = 10 * time.Second
)

// rolePattern matches the names that belong to the platform. Any other client
// role would reach Hasura as an allowed role, so it is removed.
var rolePattern = regexp.MustCompile(`^role_`)

// Result names what a sync changed. Deleted holds every removed role; Foreign
// is the subset whose name does not match ^role_ (risk R1).
type Result struct {
	Created []string
	Updated []string
	Deleted []string
	Foreign []string
}

// Client is the Keycloak Admin API over the operator service account. It
// caches one access token until shortly before it expires.
type Client struct {
	base   string
	secret string
	http   *http.Client
	now    func() time.Time

	mu          sync.Mutex
	accessToken string
	renewAt     time.Time
}

// New returns a client for the Keycloak at baseURL, for example
// http://keycloak:8085, acting as dxos-operator-keycloak.
func New(baseURL, secret string, client *http.Client) (*Client, error) {
	u, err := url.Parse(baseURL)
	if err != nil || u.Host == "" || (u.Scheme != "http" && u.Scheme != "https") ||
		u.User != nil || u.RawQuery != "" || u.Fragment != "" {
		return nil, errors.New("KEYCLOAK_URL must be the http(s) base URL of Keycloak")
	}
	if strings.TrimSpace(secret) == "" {
		return nil, errors.New("KEYCLOAK_OPERATOR_SECRET is required with KEYCLOAK_URL")
	}
	if client == nil {
		client = &http.Client{Timeout: requestTimeout}
	}
	return &Client{
		base:   strings.TrimRight(baseURL, "/"),
		secret: secret,
		http:   client,
		now:    time.Now,
	}, nil
}

type role struct {
	Name        string `json:"name"`
	Description string `json:"description"`
}

type keycloakClient struct {
	ID       string `json:"id"`
	ClientID string `json:"clientId"`
}

// memberRole is the realm's default role (realm-export.json), never deleted here.
const memberRole = "role_member"

// SyncRoles makes the client roles of dxos-runtime equal to desired, which
// maps a role name to its description: missing roles are created, changed
// descriptions are updated, roles that match ^role_ and are not desired are
// deleted (except role_member), and every role that does not match ^role_ is
// deleted too. Nothing is deleted when the roles cannot be listed.
func (c *Client) SyncRoles(ctx context.Context, desired map[string]string) (Result, error) {
	var res Result
	clientID, err := c.runtimeClientUUID(ctx)
	if err != nil {
		return res, err
	}
	live, err := c.clientRoles(ctx, clientID)
	if err != nil {
		return res, err
	}
	existing := make(map[string]string, len(live))
	for _, r := range live {
		existing[r.Name] = r.Description
	}

	var errs []error
	names := make([]string, 0, len(desired))
	for name := range desired {
		names = append(names, name)
	}
	sort.Strings(names)
	for _, name := range names {
		description := desired[name]
		have, exists := existing[name]
		switch {
		case !exists:
			if err := c.createRole(ctx, clientID, name, description); err != nil {
				errs = append(errs, err)
				continue
			}
			res.Created = append(res.Created, name)
		case have != description:
			if err := c.updateRole(ctx, clientID, name, description); err != nil {
				errs = append(errs, err)
				continue
			}
			res.Updated = append(res.Updated, name)
		}
	}

	var stale, foreign []string
	for _, r := range live {
		// role_member is declared by the realm file as its default role;
		// deleting it would drop it from default-roles-dxos for good.
		if _, keep := desired[r.Name]; keep || r.Name == memberRole {
			continue
		}
		if rolePattern.MatchString(r.Name) {
			stale = append(stale, r.Name)
		} else {
			foreign = append(foreign, r.Name)
		}
	}
	sort.Strings(stale)
	sort.Strings(foreign)
	for _, name := range append(stale, foreign...) {
		if err := c.deleteRole(ctx, clientID, name); err != nil {
			errs = append(errs, err)
			continue
		}
		res.Deleted = append(res.Deleted, name)
		if !rolePattern.MatchString(name) {
			res.Foreign = append(res.Foreign, name)
		}
	}
	return res, errors.Join(errs...)
}

// runtimeClientUUID returns the Keycloak id of the runtime client.
func (c *Client) runtimeClientUUID(ctx context.Context) (string, error) {
	path := fmt.Sprintf("/admin/realms/%s/clients?clientId=%s", url.PathEscape(Realm), url.QueryEscape(RuntimeClientID))
	var clients []keycloakClient
	if _, err := c.request(ctx, "find client "+RuntimeClientID, http.MethodGet, path, nil, &clients); err != nil {
		return "", err
	}
	for _, client := range clients {
		if client.ClientID == RuntimeClientID && client.ID != "" {
			return client.ID, nil
		}
	}
	return "", fmt.Errorf("keycloak: client %s not found", RuntimeClientID)
}

// clientRoles reads every client role, one page at a time.
func (c *Client) clientRoles(ctx context.Context, clientID string) ([]role, error) {
	const pageSize = 100
	var out []role
	for first := 0; ; first += pageSize {
		path := fmt.Sprintf("/admin/realms/%s/clients/%s/roles?first=%d&max=%d",
			url.PathEscape(Realm), url.PathEscape(clientID), first, pageSize)
		var page []role
		if _, err := c.request(ctx, "list client roles", http.MethodGet, path, nil, &page); err != nil {
			return nil, err
		}
		out = append(out, page...)
		if len(page) < pageSize {
			return out, nil
		}
	}
}

func (c *Client) createRole(ctx context.Context, clientID, name, description string) error {
	path := fmt.Sprintf("/admin/realms/%s/clients/%s/roles", url.PathEscape(Realm), url.PathEscape(clientID))
	body := role{Name: name, Description: description}
	_, err := c.request(ctx, "create client role "+name, http.MethodPost, path, body, nil)
	return err
}

func (c *Client) updateRole(ctx context.Context, clientID, name, description string) error {
	path := fmt.Sprintf("/admin/realms/%s/clients/%s/roles/%s",
		url.PathEscape(Realm), url.PathEscape(clientID), url.PathEscape(name))
	body := role{Name: name, Description: description}
	_, err := c.request(ctx, "update client role "+name, http.MethodPut, path, body, nil)
	return err
}

func (c *Client) deleteRole(ctx context.Context, clientID, name string) error {
	path := fmt.Sprintf("/admin/realms/%s/clients/%s/roles/%s",
		url.PathEscape(Realm), url.PathEscape(clientID), url.PathEscape(name))
	status, err := c.request(ctx, "delete client role "+name, http.MethodDelete, path, nil, nil)
	if status == http.StatusNotFound {
		return nil
	}
	return err
}

// request performs one authenticated Admin API call. The returned status is
// meaningful when the caller tolerates a missing resource; errors carry the
// operation name and status, never the response body or the credentials.
func (c *Client) request(ctx context.Context, what, method, path string, in, out any) (int, error) {
	token, err := c.token(ctx)
	if err != nil {
		return 0, err
	}
	ctx, cancel := context.WithTimeout(ctx, requestTimeout)
	defer cancel()

	var body io.Reader
	if in != nil {
		encoded, err := json.Marshal(in)
		if err != nil {
			return 0, fmt.Errorf("keycloak %s: encode request: %w", what, err)
		}
		body = bytes.NewReader(encoded)
	}
	req, err := http.NewRequestWithContext(ctx, method, c.base+path, body)
	if err != nil {
		return 0, fmt.Errorf("keycloak %s: invalid request", what)
	}
	req.Header.Set("Authorization", "Bearer "+token)
	if in != nil {
		req.Header.Set("Content-Type", "application/json")
	}
	resp, err := c.http.Do(req)
	if err != nil {
		return 0, fmt.Errorf("keycloak %s: unreachable", what)
	}
	defer func() { _ = resp.Body.Close() }()
	if resp.StatusCode < 200 || resp.StatusCode > 299 {
		_, _ = io.Copy(io.Discard, io.LimitReader(resp.Body, 4<<10))
		return resp.StatusCode, fmt.Errorf("keycloak %s: HTTP %d", what, resp.StatusCode)
	}
	if out == nil {
		return resp.StatusCode, nil
	}
	if err := json.NewDecoder(io.LimitReader(resp.Body, 4<<20)).Decode(out); err != nil {
		return resp.StatusCode, fmt.Errorf("keycloak %s: unexpected answer", what)
	}
	return resp.StatusCode, nil
}

// token returns a cached access token, renewing it at three quarters of its
// lifetime.
func (c *Client) token(ctx context.Context) (string, error) {
	c.mu.Lock()
	defer c.mu.Unlock()
	if c.accessToken != "" && c.now().Before(c.renewAt) {
		return c.accessToken, nil
	}
	token, lifetime, err := c.fetchToken(ctx)
	if err != nil {
		return "", err
	}
	c.accessToken = token
	c.renewAt = c.now().Add(lifetime * 3 / 4)
	return token, nil
}

func (c *Client) fetchToken(ctx context.Context) (string, time.Duration, error) {
	ctx, cancel := context.WithTimeout(ctx, requestTimeout)
	defer cancel()

	form := url.Values{}
	form.Set("grant_type", "client_credentials")
	form.Set("client_id", OperatorClientID)
	form.Set("client_secret", c.secret)
	endpoint := c.base + "/realms/" + url.PathEscape(Realm) + "/protocol/openid-connect/token"
	req, err := http.NewRequestWithContext(ctx, http.MethodPost, endpoint, strings.NewReader(form.Encode()))
	if err != nil {
		return "", 0, errors.New("keycloak token request unavailable")
	}
	req.Header.Set("Content-Type", "application/x-www-form-urlencoded")
	resp, err := c.http.Do(req)
	if err != nil {
		return "", 0, errors.New("keycloak token endpoint unreachable")
	}
	defer func() { _ = resp.Body.Close() }()
	if resp.StatusCode != http.StatusOK {
		_, _ = io.Copy(io.Discard, io.LimitReader(resp.Body, 4<<10))
		return "", 0, fmt.Errorf("keycloak token endpoint answered HTTP %d", resp.StatusCode)
	}
	raw, err := io.ReadAll(io.LimitReader(resp.Body, 16<<10))
	if err != nil {
		return "", 0, errors.New("keycloak token response unavailable")
	}
	var body struct {
		AccessToken string `json:"access_token"`
		TokenType   string `json:"token_type"`
		ExpiresIn   int    `json:"expires_in"`
	}
	if json.Unmarshal(raw, &body) != nil || body.AccessToken == "" ||
		!strings.EqualFold(body.TokenType, "bearer") || body.ExpiresIn < 1 {
		return "", 0, errors.New("keycloak token response invalid")
	}
	return body.AccessToken, time.Duration(body.ExpiresIn) * time.Second, nil
}
