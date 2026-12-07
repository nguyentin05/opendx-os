// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 DX-OS Open-Core Contributors

package identity

import (
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"

	"github.com/opendx-os/opendx-os/capabilities/internal/auth"
	"github.com/opendx-os/opendx-os/capabilities/internal/authz"
)

const (
	operatorID = "22222222-2222-4222-8222-222222222222"
	newUserID  = "44444444-4444-4444-8444-444444444444"
)

type fakeSessions struct{ forgotten []string }

func (f *fakeSessions) Resolve(_ context.Context, token string) (*authz.Session, error) {
	if token == "bad" {
		return nil, authz.ErrUnauthenticated
	}
	s := &authz.Session{User: auth.Principal{Subject: operatorID, Email: "operator@example.test"}}
	if token == "operator" {
		s.Grants = []authz.Grant{{Role: authz.OperatorRole}}
	}
	return s, nil
}

func (f *fakeSessions) ForgetAccount(id string) { f.forgotten = append(f.forgotten, id) }

type recordedAccount struct {
	actor, action string
	account       Account
}

type fakeStore struct {
	records []recordedAccount
	err     error
}

func (f *fakeStore) RecordAccount(_ context.Context, actor, action string, account Account) error {
	f.records = append(f.records, recordedAccount{actor: actor, action: action, account: account})
	return f.err
}

type fakeProvider struct {
	created, updated, got Account
	createdPassword       string
	gotID                 string
	updatedID, resetID    string
	resetPassword         string
	patch                 AccountPatch
	calls                 int
	err                   error
}

func (f *fakeProvider) CreateAccount(_ context.Context, account Account, password string) (Account, error) {
	f.calls++
	f.createdPassword = password
	if f.err != nil {
		return Account{}, f.err
	}
	account.ID, account.Enabled = newUserID, true
	f.created = account
	return account, nil
}

func (f *fakeProvider) GetAccount(_ context.Context, id string) (Account, error) {
	f.calls++
	f.gotID = id
	if f.err != nil {
		return Account{}, f.err
	}
	f.got = Account{ID: id, Username: "new.person", Email: "new@example.test", FirstName: "New", LastName: "Person", Enabled: true}
	if id == serviceAccountID {
		f.got.Username = "service-account-dxos-identity-admin"
	}
	return f.got, nil
}

func (f *fakeProvider) UpdateAccount(_ context.Context, id string, patch AccountPatch) (Account, error) {
	f.calls++
	f.updatedID, f.patch = id, patch
	if f.err != nil {
		return Account{}, f.err
	}
	f.updated = Account{ID: id, Username: "new.person", Email: "new@example.test", FirstName: "New", LastName: "Person", Enabled: true}
	if patch.Email != nil {
		f.updated.Email = *patch.Email
	}
	if patch.Enabled != nil {
		f.updated.Enabled = *patch.Enabled
	}
	return f.updated, nil
}

func (f *fakeProvider) ResetPassword(_ context.Context, id, password string) error {
	f.calls++
	f.resetID, f.resetPassword = id, password
	return f.err
}

// serviceAccountID is the service account of dxos-identity-admin in the realm file.
const serviceAccountID = "33333333-3333-4333-8333-000000000003"

func fixture() (http.Handler, *fakeSessions, *fakeStore, *fakeProvider) {
	sessions, store, provider := &fakeSessions{}, &fakeStore{}, &fakeProvider{}
	return Handler(sessions, store, provider), sessions, store, provider
}

func request(t *testing.T, h http.Handler, method, target, token, body string) *httptest.ResponseRecorder {
	t.Helper()
	req := httptest.NewRequest(method, target, strings.NewReader(body))
	if token != "" {
		req.Header.Set("Authorization", "Bearer "+token)
	}
	response := httptest.NewRecorder()
	h.ServeHTTP(response, req)
	return response
}

func createBody() string {
	return `{"username":"new.person","email":"new@example.test","first_name":"New","last_name":"Person"}`
}

func TestCreateAccountReturnsThePasswordOnceAndAudits(t *testing.T) {
	h, _, store, provider := fixture()
	response := request(t, h, http.MethodPost, "/api/identity/users", "operator", createBody())
	if response.Code != http.StatusCreated || response.Header().Get("Cache-Control") != "no-store" {
		t.Fatalf("create: %d %v", response.Code, response.Header())
	}
	var account Account
	if err := json.Unmarshal(response.Body.Bytes(), &account); err != nil {
		t.Fatal(err)
	}
	if account.ID != newUserID || account.TemporaryPassword == "" || len(account.TemporaryPassword) != 32 {
		t.Fatalf("account = %+v", account)
	}
	if account.TemporaryPassword != provider.createdPassword || provider.created.TemporaryPassword != "" {
		t.Fatal("the temporary password escaped the one-time response path")
	}
	if len(store.records) != 1 || store.records[0].actor != operatorID || store.records[0].action != "CREATE_ACCOUNT" ||
		store.records[0].account.displayName() != "New Person" {
		t.Fatalf("audit = %+v", store.records)
	}
}

func TestGetAccountReturnsTheKeycloakAccount(t *testing.T) {
	h, _, store, provider := fixture()
	response := request(t, h, http.MethodGet, "/api/identity/users/"+newUserID, "operator", "")
	if response.Code != http.StatusOK {
		t.Fatalf("get: %d %s", response.Code, response.Body.String())
	}
	var account Account
	if err := json.Unmarshal(response.Body.Bytes(), &account); err != nil {
		t.Fatal(err)
	}
	if account.ID != newUserID || account.Username != "new.person" || account.Email != "new@example.test" ||
		account.FirstName != "New" || account.LastName != "Person" || !account.Enabled {
		t.Fatalf("account = %+v", account)
	}
	if account.TemporaryPassword != "" {
		t.Fatal("get must not expose a password")
	}
	if provider.gotID != newUserID || len(store.records) != 0 {
		t.Fatalf("get called %q and recorded %+v", provider.gotID, store.records)
	}

	if response := request(t, h, http.MethodGet, "/api/identity/users/not-a-uuid", "operator", ""); response.Code != http.StatusNotFound {
		t.Fatalf("invalid id: %d", response.Code)
	}
	for status, wanted := range map[int]int{http.StatusNotFound: 404, http.StatusInternalServerError: 503} {
		provider.err = &ProviderError{Status: status}
		if response := request(t, h, http.MethodGet, "/api/identity/users/"+newUserID, "operator", ""); response.Code != wanted {
			t.Errorf("Keycloak %d: %d, want %d", status, response.Code, wanted)
		}
	}
}

func TestAccountAdministrationRequiresAnOperator(t *testing.T) {
	h, _, store, provider := fixture()
	for _, tc := range []struct{ method, path, body string }{
		{http.MethodGet, "/api/identity/users/" + newUserID, ""},
		{http.MethodPost, "/api/identity/users", createBody()},
		{http.MethodPatch, "/api/identity/users/" + newUserID, `{"enabled":false}`},
		{http.MethodPost, "/api/identity/users/" + newUserID + "/password-reset", ""},
	} {
		if response := request(t, h, tc.method, tc.path, "person", tc.body); response.Code != http.StatusForbidden {
			t.Errorf("non-operator %s: %d", tc.method, response.Code)
		}
		if response := request(t, h, tc.method, tc.path, "bad", tc.body); response.Code != http.StatusUnauthorized {
			t.Errorf("invalid token %s: %d", tc.method, response.Code)
		}
		if response := request(t, h, tc.method, tc.path, "", tc.body); response.Code != http.StatusUnauthorized {
			t.Errorf("missing token %s: %d", tc.method, response.Code)
		}
	}
	if provider.calls != 0 || len(store.records) != 0 {
		t.Fatal("an unauthorized caller reached account administration")
	}
}

func TestCreateValidationAndProviderErrors(t *testing.T) {
	h, _, _, provider := fixture()
	for name, body := range map[string]string{
		"short username": `{"username":"ab","email":"new@example.test","first_name":"New","last_name":"Person"}`,
		"prohibited":     `{"username":"new<person","email":"new@example.test","first_name":"New","last_name":"Person"}`,
		"email":          `{"username":"new.person","email":"invalid","first_name":"New","last_name":"Person"}`,
		"name":           `{"username":"new.person","email":"new@example.test","first_name":"<New>","last_name":"Person"}`,
		"unknown field":  `{"username":"new.person","email":"new@example.test","first_name":"New","last_name":"Person","password":"forbidden"}`,
		"malformed":      `{`,
	} {
		if response := request(t, h, http.MethodPost, "/api/identity/users", "operator", body); response.Code != http.StatusBadRequest {
			t.Errorf("%s: %d, want 400", name, response.Code)
		}
	}
	for status, wanted := range map[int]int{http.StatusBadRequest: 400, http.StatusConflict: 409, http.StatusInternalServerError: 503} {
		provider.err = &ProviderError{Status: status}
		if response := request(t, h, http.MethodPost, "/api/identity/users", "operator", createBody()); response.Code != wanted {
			t.Errorf("Keycloak %d: %d, want %d", status, response.Code, wanted)
		}
	}
}

func TestUpdateDisableAndPasswordReset(t *testing.T) {
	h, sessions, store, provider := fixture()
	email := "changed@example.test"
	response := request(t, h, http.MethodPatch, "/api/identity/users/"+newUserID, "operator", `{"email":"`+email+`"}`)
	if response.Code != http.StatusOK || store.records[len(store.records)-1].action != "UPDATE_ACCOUNT" {
		t.Fatalf("update: %d %+v", response.Code, store.records)
	}

	enabled := false
	response = request(t, h, http.MethodPatch, "/api/identity/users/"+newUserID, "operator", `{"enabled":false}`)
	if response.Code != http.StatusOK || provider.patch.Enabled == nil || *provider.patch.Enabled != enabled {
		t.Fatalf("disable: %d %+v", response.Code, provider.patch)
	}
	last := store.records[len(store.records)-1]
	if last.action != "DISABLE_ACCOUNT" || last.account.Enabled || len(sessions.forgotten) != 2 {
		t.Fatalf("disable audit/cache = %+v %v", last, sessions.forgotten)
	}

	response = request(t, h, http.MethodPost, "/api/identity/users/"+newUserID+"/password-reset", "operator", "")
	if response.Code != http.StatusOK || provider.resetID != newUserID || len(provider.resetPassword) != 32 {
		t.Fatalf("reset: %d %s", response.Code, response.Body.String())
	}
	last = store.records[len(store.records)-1]
	if last.action != "RESET_PASSWORD" || last.account.Email != "" || len(sessions.forgotten) != 3 {
		t.Fatalf("reset audit/cache = %+v %v", last, sessions.forgotten)
	}
	var body map[string]string
	_ = json.Unmarshal(response.Body.Bytes(), &body)
	if body["temporary_password"] != provider.resetPassword {
		t.Fatal("reset did not return the generated password")
	}
}

func TestTemporaryPasswordsAreNeverLogged(t *testing.T) {
	var logs bytes.Buffer
	previous := logf
	logf = func(format string, args ...any) { _, _ = fmt.Fprintf(&logs, format+"\n", args...) }
	defer func() { logf = previous }()

	h, _, store, provider := fixture()
	store.err = errors.New("database down")
	for _, target := range []string{"/api/identity/users", "/api/identity/users/" + newUserID + "/password-reset"} {
		response := request(t, h, http.MethodPost, target, "operator", createBody())
		if response.Code != http.StatusServiceUnavailable {
			t.Fatalf("store failure: %d", response.Code)
		}
	}
	for _, password := range []string{provider.createdPassword, provider.resetPassword} {
		if password == "" || strings.Contains(logs.String(), password) {
			t.Fatalf("password appeared in logs: %q", logs.String())
		}
	}
}

func TestCreateAccountSendsThePasswordInOneCall(t *testing.T) {
	const prefix = "/admin/realms/dxos/users"
	var requests []string
	var payload map[string]any
	var server *httptest.Server
	server = httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		requests = append(requests, r.Method+" "+r.URL.Path)
		if r.Method != http.MethodPost || r.URL.Path != prefix {
			w.WriteHeader(http.StatusNotFound)
			return
		}
		if err := json.NewDecoder(r.Body).Decode(&payload); err != nil {
			t.Error(err)
		}
		w.Header().Set("Location", server.URL+prefix+"/"+newUserID)
		w.WriteHeader(http.StatusCreated)
	}))
	defer server.Close()
	admin := &KeycloakAdmin{base: server.URL, realm: "dxos", token: auth.StaticToken("service"), http: server.Client()}

	created, err := admin.CreateAccount(context.Background(), Account{Username: "new.person",
		Email: "new@example.test", FirstName: "New", LastName: "Person"}, "first-temporary-password")
	if err != nil || created.ID != newUserID || !created.Enabled {
		t.Fatalf("create: %+v %v", created, err)
	}
	credentials, _ := payload["credentials"].([]any)
	if len(credentials) != 1 {
		t.Fatalf("credentials = %+v", payload["credentials"])
	}
	credential, _ := credentials[0].(map[string]any)
	if credential["type"] != "password" || credential["value"] != "first-temporary-password" || credential["temporary"] != true {
		t.Fatalf("credential = %+v", credential)
	}
	if len(requests) != 1 {
		t.Fatalf("create must not make a second call: %v", requests)
	}

	failing := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		requests = append(requests, r.Method+" "+r.URL.Path)
		w.WriteHeader(http.StatusConflict)
	}))
	defer failing.Close()
	admin.base, requests = failing.URL, nil
	_, err = admin.CreateAccount(context.Background(), Account{}, "unused")
	var providerError *ProviderError
	if !errors.As(err, &providerError) || providerError.Status != http.StatusConflict {
		t.Fatalf("duplicate = %v", err)
	}
	if fmt.Sprint(requests) != fmt.Sprint([]string{"POST " + prefix}) {
		t.Fatalf("failed create must not make a second call: %v", requests)
	}
}

func TestKeycloakAdminLifecycle(t *testing.T) {
	const prefix = "/admin/realms/dxos/users"
	representation := map[string]any{}
	var requests []string
	var credential map[string]any
	var server *httptest.Server
	server = httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.Header.Get("Authorization") != "Bearer service" {
			w.WriteHeader(http.StatusUnauthorized)
			return
		}
		requests = append(requests, r.Method+" "+r.URL.Path)
		switch {
		case r.Method == http.MethodPost && r.URL.Path == prefix:
			if err := json.NewDecoder(r.Body).Decode(&representation); err != nil {
				t.Error(err)
			}
			representation["id"] = newUserID
			w.Header().Set("Location", server.URL+prefix+"/"+newUserID)
			w.WriteHeader(http.StatusCreated)
		case r.Method == http.MethodGet && r.URL.Path == prefix+"/"+newUserID:
			_ = json.NewEncoder(w).Encode(representation)
		case r.Method == http.MethodPut && r.URL.Path == prefix+"/"+newUserID:
			representation = map[string]any{}
			_ = json.NewDecoder(r.Body).Decode(&representation)
			w.WriteHeader(http.StatusNoContent)
		case r.Method == http.MethodPut && r.URL.Path == prefix+"/"+newUserID+"/reset-password":
			_ = json.NewDecoder(r.Body).Decode(&credential)
			w.WriteHeader(http.StatusNoContent)
		case r.Method == http.MethodPost && r.URL.Path == prefix+"/"+newUserID+"/logout":
			w.WriteHeader(http.StatusNoContent)
		default:
			w.WriteHeader(http.StatusNotFound)
		}
	}))
	defer server.Close()
	admin := &KeycloakAdmin{base: server.URL, realm: "dxos", token: auth.StaticToken("service"), http: server.Client()}

	created, err := admin.CreateAccount(context.Background(), Account{Username: "new.person", Email: "new@example.test", FirstName: "New", LastName: "Person"}, "first-temporary-password")
	if err != nil || created.ID != newUserID || !created.Enabled {
		t.Fatalf("create: %+v %v", created, err)
	}

	disabled := false
	updated, err := admin.UpdateAccount(context.Background(), newUserID, AccountPatch{Enabled: &disabled})
	if err != nil || updated.Enabled || representation["enabled"] != false {
		t.Fatalf("disable: %+v %v", updated, err)
	}
	if err := admin.ResetPassword(context.Background(), newUserID, "next-temporary-password"); err != nil {
		t.Fatal(err)
	}
	if credential["value"] != "next-temporary-password" {
		t.Fatalf("reset credential = %+v", credential)
	}
	want := []string{"POST " + prefix,
		"GET " + prefix + "/" + newUserID, "PUT " + prefix + "/" + newUserID,
		"POST " + prefix + "/" + newUserID + "/logout", "PUT " + prefix + "/" + newUserID + "/reset-password",
		"POST " + prefix + "/" + newUserID + "/logout"}
	if fmt.Sprint(requests) != fmt.Sprint(want) {
		t.Fatalf("requests = %v, want %v", requests, want)
	}

	duplicate := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, _ *http.Request) {
		w.WriteHeader(http.StatusConflict)
	}))
	defer duplicate.Close()
	admin.base = duplicate.URL
	_, err = admin.CreateAccount(context.Background(), Account{}, "unused")
	var providerError *ProviderError
	if !errors.As(err, &providerError) || providerError.Status != http.StatusConflict {
		t.Fatalf("duplicate = %v", err)
	}
}

func TestKeycloakAdminReadsOneAccount(t *testing.T) {
	const prefix = "/admin/realms/dxos/users"
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.Method != http.MethodGet || r.URL.Path != prefix+"/"+newUserID {
			w.WriteHeader(http.StatusNotFound)
			return
		}
		_ = json.NewEncoder(w).Encode(map[string]any{
			"id": strings.ToUpper(newUserID), "username": "new.person", "email": "new@example.test",
			"firstName": "New", "lastName": "Person", "enabled": false,
		})
	}))
	defer server.Close()
	admin := &KeycloakAdmin{base: server.URL, realm: "dxos", token: auth.StaticToken("service"), http: server.Client()}

	account, err := admin.GetAccount(context.Background(), newUserID)
	if err != nil || account.ID != newUserID || account.Username != "new.person" || account.Email != "new@example.test" ||
		account.FirstName != "New" || account.LastName != "Person" || account.Enabled {
		t.Fatalf("get: %+v %v", account, err)
	}

	missing := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, _ *http.Request) {
		w.WriteHeader(http.StatusNotFound)
	}))
	defer missing.Close()
	admin.base = missing.URL
	var providerError *ProviderError
	if _, err := admin.GetAccount(context.Background(), newUserID); !errors.As(err, &providerError) || providerError.Status != http.StatusNotFound {
		t.Fatalf("missing account = %v", err)
	}
}

func TestUpdateCannotDisableTheCallersOwnAccount(t *testing.T) {
	h, _, store, provider := fixture()
	response := request(t, h, http.MethodPatch, "/api/identity/users/"+operatorID, "operator", `{"enabled":false}`)
	if response.Code != http.StatusConflict {
		t.Fatalf("self-disable: %d %s", response.Code, response.Body.String())
	}
	var body map[string]string
	_ = json.Unmarshal(response.Body.Bytes(), &body)
	if body["error"] != "you cannot disable your own account" {
		t.Fatalf("error = %q", body["error"])
	}
	if provider.calls != 0 || len(store.records) != 0 {
		t.Fatal("self-disable reached Keycloak or the audit log")
	}
}

func TestStoreFailureAfterKeycloakCreateExposesTheAccountID(t *testing.T) {
	var logs bytes.Buffer
	previous := logf
	logf = func(format string, args ...any) { _, _ = fmt.Fprintf(&logs, format+"\n", args...) }
	defer func() { logf = previous }()

	h, _, store, provider := fixture()
	store.err = errors.New("database down")
	response := request(t, h, http.MethodPost, "/api/identity/users", "operator", createBody())
	if response.Code != http.StatusServiceUnavailable {
		t.Fatalf("unmirrored create: %d", response.Code)
	}
	var body map[string]string
	_ = json.Unmarshal(response.Body.Bytes(), &body)
	if body["error"] != "account created in Keycloak but not recorded; reset its password to recover" || body["id"] != newUserID {
		t.Fatalf("body = %+v", body)
	}
	if !strings.Contains(logs.String(), newUserID) || strings.Contains(logs.String(), provider.createdPassword) {
		t.Fatalf("log = %q", logs.String())
	}
}

// A client's service account is refused before Keycloak is changed: disabling
// it or resetting its password would cut the platform off from Keycloak.
func TestServiceAccountsAreNotAdministered(t *testing.T) {
	h, _, store, provider := fixture()
	for name, call := range map[string][3]string{
		"disable": {http.MethodPatch, "/api/identity/users/" + serviceAccountID, `{"enabled":false}`},
		"reset":   {http.MethodPost, "/api/identity/users/" + serviceAccountID + "/password-reset", ""},
	} {
		if response := request(t, h, call[0], call[1], "operator", call[2]); response.Code != http.StatusConflict {
			t.Errorf("%s: %d, want 409", name, response.Code)
		}
	}
	if provider.updatedID != "" || provider.resetID != "" || len(store.records) != 0 {
		t.Fatalf("a service account reached Keycloak: updated=%q reset=%q records=%v", provider.updatedID, provider.resetID, store.records)
	}
}

// Only a new email address is marked unverified; an edit that resends the
// current one, in any case, keeps the verification.
func TestUpdateKeepsVerificationOfAnUnchangedEmail(t *testing.T) {
	representation := map[string]any{"id": newUserID, "username": "new.person", "email": "new@example.test", "emailVerified": true}
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.Method == http.MethodPut {
			representation = map[string]any{}
			_ = json.NewDecoder(r.Body).Decode(&representation)
			w.WriteHeader(http.StatusNoContent)
			return
		}
		_ = json.NewEncoder(w).Encode(representation)
	}))
	defer server.Close()
	admin := &KeycloakAdmin{base: server.URL, realm: "dxos", token: auth.StaticToken("service"), http: server.Client()}
	for _, step := range []struct {
		email    string
		verified bool
	}{{"New@Example.test", true}, {"other@example.test", false}} {
		email := step.email
		if _, err := admin.UpdateAccount(context.Background(), newUserID, AccountPatch{Email: &email}); err != nil {
			t.Fatal(err)
		}
		if representation["emailVerified"] != step.verified || representation["email"] != email {
			t.Fatalf("email %s: %v", email, representation)
		}
	}
}
