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

package auth

import (
	"context"
	"crypto"
	"crypto/rand"
	"crypto/rsa"
	"crypto/sha256"
	"encoding/base64"
	"encoding/json"
	"math/big"
	"net/http"
	"net/http/httptest"
	"strings"
	"sync/atomic"
	"testing"
	"time"
)

const user = "22222222-2222-4222-8222-222222222222"

func signed(t *testing.T, k *rsa.PrivateKey, kid string, c map[string]any) string {
	t.Helper()
	h, _ := json.Marshal(map[string]string{"alg": "RS256", "kid": kid})
	p, _ := json.Marshal(c)
	s := base64.RawURLEncoding.EncodeToString(h) + "." + base64.RawURLEncoding.EncodeToString(p)
	d := sha256.Sum256([]byte(s))
	sig, e := rsa.SignPKCS1v15(rand.Reader, k, crypto.SHA256, d[:])
	if e != nil {
		t.Fatal(e)
	}
	return s + "." + base64.RawURLEncoding.EncodeToString(sig)
}
func claims() map[string]any {
	return map[string]any{"iss": "https://issuer.test", "aud": "runtime", "sub": user, "exp": time.Now().Add(time.Hour).Unix(), "email": "alice@example.test", "name": "Alice"}
}
func TestVerifiedJWT(t *testing.T) {
	k, _ := rsa.GenerateKey(rand.Reader, 2048)
	other, _ := rsa.GenerateKey(rand.Reader, 2048)
	kid := "one"
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		_ = json.NewEncoder(w).Encode(map[string]any{"keys": []any{map[string]string{"kty": "RSA", "alg": "RS256", "use": "sig", "kid": kid, "n": base64.RawURLEncoding.EncodeToString(k.N.Bytes()), "e": base64.RawURLEncoding.EncodeToString(big.NewInt(int64(k.E)).Bytes())}}}) // Best-effort response; the client may have disconnected.
	}))
	defer srv.Close()
	v, e := NewAuthenticator(context.Background(), VerifierConfig{IssuerURL: "https://issuer.test", Audience: "runtime", JWKSURL: srv.URL})
	if e != nil {
		t.Fatal(e)
	}
	for _, tc := range []struct {
		name    string
		change  func(map[string]any)
		key     *rsa.PrivateKey
		missing bool
	}{
		{name: "valid", key: k}, {name: "missing", missing: true, key: k},
		{name: "expired", key: k, change: func(c map[string]any) { c["exp"] = time.Now().Add(-time.Minute).Unix() }},
		{name: "not yet valid", key: k, change: func(c map[string]any) { c["nbf"] = time.Now().Add(time.Minute).Unix() }},
		{name: "issuer", key: k, change: func(c map[string]any) { c["iss"] = "other" }},
		{name: "audience", key: k, change: func(c map[string]any) { c["aud"] = "other" }},
		{name: "signature", key: other},
		{name: "subject", key: k, change: func(c map[string]any) { c["sub"] = "other" }},
	} {
		t.Run(tc.name, func(t *testing.T) {
			c := claims()
			if tc.change != nil {
				tc.change(c)
			}
			token := signed(t, tc.key, "one", c)
			if tc.missing {
				token = ""
			}
			p, e := v.Authenticate(context.Background(), token)
			if tc.name == "valid" {
				if e != nil || p.Subject != user || p.Email != "alice@example.test" {
					t.Fatalf("%+v %v", p, e)
				}
			} else if e == nil {
				t.Fatal("invalid token accepted")
			}
		})
	}
	kid = "rotated"
	if _, e := v.Authenticate(context.Background(), signed(t, k, kid, claims())); e != nil {
		t.Fatalf("rotation: %v", e)
	}
}

func TestRejectOversizedJWKS(t *testing.T) {
	k, _ := rsa.GenerateKey(rand.Reader, 2048)
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		_ = json.NewEncoder(w).Encode(map[string]any{"keys": []any{map[string]string{"kty": "RSA", "kid": "one", "n": base64.RawURLEncoding.EncodeToString(k.N.Bytes()), "e": "AQAB"}}}) // Best-effort response; the client may have disconnected.
		_, _ = w.Write(make([]byte, 1<<20))
	}))
	defer srv.Close()
	if _, err := NewAuthenticator(context.Background(), VerifierConfig{IssuerURL: "https://issuer.test", Audience: "runtime", JWKSURL: srv.URL}); err == nil {
		t.Fatal("oversized JWKS accepted")
	}
}

func TestKnownSigningKeysExpireAndRefresh(t *testing.T) {
	old, _ := rsa.GenerateKey(rand.Reader, 2048)
	replacement, _ := rsa.GenerateKey(rand.Reader, 2048)
	for _, mode := range []string{"removed", "same_kid_replacement", "unavailable"} {
		t.Run(mode, func(t *testing.T) {
			active := old
			status := http.StatusOK
			removed := false
			srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
				if status != http.StatusOK {
					w.WriteHeader(status)
					return
				}
				keys := []any{}
				if !removed {
					keys = append(keys, map[string]string{"kty": "RSA", "kid": "one", "alg": "RS256", "n": base64.RawURLEncoding.EncodeToString(active.N.Bytes()), "e": "AQAB"})
				}
				_ = json.NewEncoder(w).Encode(map[string]any{"keys": keys}) // Best-effort response; the client may have disconnected.
			}))
			defer srv.Close()
			verifier, err := NewAuthenticator(context.Background(), VerifierConfig{IssuerURL: "https://issuer.test", Audience: "runtime", JWKSURL: srv.URL})
			if err != nil {
				t.Fatal(err)
			}
			token := signed(t, old, "one", claims())
			if _, err = verifier.Authenticate(context.Background(), token); err != nil {
				t.Fatal(err)
			}
			switch mode {
			case "removed":
				removed = true
			case "same_kid_replacement":
				active = replacement
			case "unavailable":
				status = 503
			}
			v := verifier.(*jwtVerifier)
			age := func(d time.Duration) {
				v.mu.Lock()
				v.lastRefresh = time.Now().Add(-d)
				v.lastAttempt = time.Time{}
				v.mu.Unlock()
			}
			age(6 * time.Minute)
			_, err = verifier.Authenticate(context.Background(), token)
			switch mode {
			case "removed", "same_kid_replacement":
				// The issuer answered: a key it no longer lists is revoked.
				if err == nil {
					t.Fatal("revoked signing key accepted")
				}
			case "unavailable":
				// A short outage keeps the last keys in use.
				if err != nil {
					t.Fatalf("valid token rejected during a short outage: %v", err)
				}
				// Past the staleness bound, verification fails closed.
				age(jwksMaxStaleness + time.Minute)
				if _, err = verifier.Authenticate(context.Background(), token); err == nil {
					t.Fatal("key older than the staleness bound accepted")
				}
			}
			if mode == "same_kid_replacement" {
				if _, err = verifier.Authenticate(context.Background(), signed(t, replacement, "one", claims())); err != nil {
					t.Fatalf("replacement rejected: %v", err)
				}
			}
		})
	}
}

// A Keycloak token after ADR 0007 carries identity only: no Hasura claims.
func TestAuthenticateReturnsIdentityWithoutRoles(t *testing.T) {
	k, _ := rsa.GenerateKey(rand.Reader, 2048)
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		_ = json.NewEncoder(w).Encode(map[string]any{"keys": []any{map[string]string{"kty": "RSA", "alg": "RS256", "use": "sig", "kid": "one", "n": base64.RawURLEncoding.EncodeToString(k.N.Bytes()), "e": base64.RawURLEncoding.EncodeToString(big.NewInt(int64(k.E)).Bytes())}}})
	}))
	defer srv.Close()
	a, e := NewAuthenticator(context.Background(), VerifierConfig{IssuerURL: "https://issuer.test", Audience: "runtime", JWKSURL: srv.URL})
	if e != nil {
		t.Fatal(e)
	}
	identity := func() map[string]any {
		return map[string]any{"iss": "https://issuer.test", "aud": []string{"runtime", "account"}, "sub": "22222222-2222-4222-8222-22222222222A",
			"exp": time.Now().Add(time.Hour).Unix(), "email": "alice@example.test", "email_verified": true, "name": "Alice Nguyen", "preferred_username": "alice"}
	}

	p, e := a.Authenticate(context.Background(), signed(t, k, "one", identity()))
	if e != nil {
		t.Fatal(e)
	}
	if p.Subject != "22222222-2222-4222-8222-22222222222a" || p.Email != "alice@example.test" || p.Name != "Alice Nguyen" || !p.EmailVerified {
		t.Fatalf("principal = %+v", p)
	}

	c := identity()
	delete(c, "name")
	if p, e = a.Authenticate(context.Background(), signed(t, k, "one", c)); e != nil || p.Name != "alice" {
		t.Fatalf("name must fall back to preferred_username: %+v, %v", p, e)
	}
	for name, change := range map[string]func(map[string]any){
		"no email": func(c map[string]any) { delete(c, "email") },
		"audience": func(c map[string]any) { c["aud"] = "other" },
		"expired":  func(c map[string]any) { c["exp"] = time.Now().Add(-time.Minute).Unix() },
		"subject":  func(c map[string]any) { c["sub"] = "alice" },
	} {
		c := identity()
		change(c)
		if _, e := a.Authenticate(context.Background(), signed(t, k, "one", c)); e == nil {
			t.Fatalf("%s: token must be rejected", name)
		}
	}
}

// The platform roles are the dxos-runtime client roles the token carries
// (ADR 0017); other clients' roles and a token without the claim are not read.
func TestAuthenticateReadsRuntimeClientRoles(t *testing.T) {
	k, _ := rsa.GenerateKey(rand.Reader, 2048)
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		_ = json.NewEncoder(w).Encode(map[string]any{"keys": []any{map[string]string{"kty": "RSA", "alg": "RS256", "use": "sig", "kid": "one", "n": base64.RawURLEncoding.EncodeToString(k.N.Bytes()), "e": base64.RawURLEncoding.EncodeToString(big.NewInt(int64(k.E)).Bytes())}}})
	}))
	defer srv.Close()
	a, e := NewAuthenticator(context.Background(), VerifierConfig{IssuerURL: "https://issuer.test", Audience: "runtime", JWKSURL: srv.URL})
	if e != nil {
		t.Fatal(e)
	}
	with := func(access map[string]any) map[string]any {
		c := claims()
		if access != nil {
			c["resource_access"] = access
		}
		return c
	}

	p, e := a.Authenticate(context.Background(), signed(t, k, "one", with(map[string]any{
		"dxos-runtime": map[string]any{"roles": []string{"role_review", "role_member"}},
		"account":      map[string]any{"roles": []string{"manage-account"}},
	})))
	if e != nil {
		t.Fatal(e)
	}
	if got := strings.Join(p.Roles, ","); got != "role_review,role_member" {
		t.Fatalf("roles = %q, want only the dxos-runtime client roles", got)
	}

	for name, access := range map[string]map[string]any{
		"no resource_access": nil,
		"another client":     {"account": map[string]any{"roles": []string{"manage-account"}}},
	} {
		p, e = a.Authenticate(context.Background(), signed(t, k, "one", with(access)))
		if e != nil {
			t.Fatalf("%s: %v", name, e)
		}
		if p.Roles != nil {
			t.Fatalf("%s: roles = %v, want nil", name, p.Roles)
		}
	}
}

// QA finding: a slow JWKS fetch must not hold up requests whose key is known.
func TestKeyRefreshDoesNotBlockOtherRequests(t *testing.T) {
	k, _ := rsa.GenerateKey(rand.Reader, 2048)
	var calls int32
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if atomic.AddInt32(&calls, 1) > 1 {
			time.Sleep(2 * time.Second) // the refresh after start-up is slow
		}
		_ = json.NewEncoder(w).Encode(map[string]any{"keys": []any{map[string]string{"kty": "RSA", "kid": "one", "n": base64.RawURLEncoding.EncodeToString(k.N.Bytes()), "e": "AQAB"}}})
	}))
	defer srv.Close()
	a, err := NewAuthenticator(context.Background(), VerifierConfig{IssuerURL: "https://issuer.test", Audience: "runtime", JWKSURL: srv.URL})
	if err != nil {
		t.Fatal(err)
	}
	// An unknown key ID starts a refresh that takes two seconds.
	go func() { _, _ = a.Authenticate(context.Background(), signed(t, k, "rotated", claims())) }()
	time.Sleep(100 * time.Millisecond)
	start := time.Now()
	if _, err := a.Authenticate(context.Background(), signed(t, k, "one", claims())); err != nil {
		t.Fatal(err)
	}
	if waited := time.Since(start); waited > 500*time.Millisecond {
		t.Fatalf("a known key waited %v for an unrelated refresh", waited)
	}
}
