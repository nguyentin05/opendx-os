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
	"strconv"
	"strings"
	"testing"

	"github.com/opendx-os/opendx-os/capabilities/internal/auth"
	"github.com/opendx-os/opendx-os/capabilities/internal/authz"
)

// The account reader pages through the whole realm, and refuses to call a
// partial read complete.
func TestListPagesThroughTheRealm(t *testing.T) {
	var pages []string
	kc := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.Header.Get("Authorization") != "Bearer svc" || r.URL.Path != "/admin/realms/dxos/users" || r.Method != "GET" {
			w.WriteHeader(http.StatusForbidden)
			return
		}
		first, _ := strconv.Atoi(r.URL.Query().Get("first"))
		pages = append(pages, r.URL.Query().Get("first"))
		if first > 0 {
			_, _ = io.WriteString(w, `[{"id":"88888888-8888-4888-8888-888888888888","username":"an","email":"an@example.org","enabled":true}]`)
			return
		}
		// A full page: the reader must ask for the next one.
		users := []string{
			`{"id":"44444444-4444-4444-8444-44444444444A","username":"hoa.pham","email":"hoa@example.org","firstName":"Phạm Thị","lastName":"Hoa","enabled":true}`,
			`{"id":"55555555-5555-4555-8555-555555555555","username":"service-account-dxos-rag-worker","email":"","enabled":true}`,
			`{"id":"66666666-6666-4666-8666-666666666666","username":"no.mail","enabled":true}`,
			`{"id":"77777777-7777-4777-8777-777777777777","username":"left","email":"left@example.org","enabled":false}`,
		}
		for i := len(users); i < accountPage; i++ {
			users = append(users, fmt.Sprintf(`{"id":"not-a-uuid-%d","username":"x%d","email":"x%d@example.org","enabled":true}`, i, i, i))
		}
		_, _ = io.WriteString(w, "["+strings.Join(users, ",")+"]")
	}))
	defer kc.Close()
	k := &KeycloakAdmin{base: kc.URL, realm: "dxos", token: auth.StaticToken("svc"), http: kc.Client()}
	people, err := k.List(context.Background())
	if err != nil {
		t.Fatal(err)
	}
	want := []authz.Person{
		{Principal: auth.Principal{Subject: "44444444-4444-4444-8444-44444444444a", Email: "hoa@example.org", Name: "Phạm Thị Hoa"}, Enabled: true},
		{Principal: auth.Principal{Subject: "55555555-5555-4555-8555-555555555555", Name: "service-account-dxos-rag-worker"}, Enabled: true, Service: true},
		{Principal: auth.Principal{Subject: "66666666-6666-4666-8666-666666666666", Name: "no.mail"}, Enabled: true},
		{Principal: auth.Principal{Subject: "77777777-7777-4777-8777-777777777777", Email: "left@example.org", Name: "left"}},
		{Principal: auth.Principal{Subject: "88888888-8888-4888-8888-888888888888", Email: "an@example.org", Name: "an"}, Enabled: true},
	}
	if fmt.Sprint(people) != fmt.Sprint(want) {
		t.Fatalf("people = %v, want %v", people, want)
	}
	if fmt.Sprint(pages) != "[0 200]" {
		t.Fatalf("pages = %v", pages)
	}

	k.token = auth.StaticToken("wrong")
	if _, err := k.List(context.Background()); err == nil {
		t.Fatal("a refused read must fail")
	}

	// A realm that never ends a page is never reported as complete.
	full := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		users := make([]string, accountPage)
		for i := range users {
			users[i] = `{"id":"88888888-8888-4888-8888-888888888888","username":"same","email":"s@example.org","enabled":true}`
		}
		_, _ = io.WriteString(w, "["+strings.Join(users, ",")+"]")
	}))
	defer full.Close()
	k = &KeycloakAdmin{base: full.URL, realm: "dxos", token: auth.StaticToken("svc"), http: full.Client()}
	if _, err := k.List(context.Background()); !errors.Is(err, errTooManyAccounts) {
		t.Fatalf("an endless realm: %v, want errTooManyAccounts", err)
	}
}
