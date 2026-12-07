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

// Command dxos-identity is the platform's identity service (ADR 0017): it
// mirrors Keycloak's accounts and role assignments into core.users and
// core.user_roles, serves /api/auth/me and the UI registry, and administers
// accounts and roles through the Keycloak Admin API. Hasura verifies tokens
// itself in JWT mode.
package main

import (
	"context"
	"database/sql"
	"errors"
	"log"
	"net/http"
	"os"
	"os/signal"
	"syscall"
	"time"

	_ "github.com/lib/pq"
	"github.com/opendx-os/opendx-os/capabilities/internal/auth"
	"github.com/opendx-os/opendx-os/capabilities/internal/authz"
	"github.com/opendx-os/opendx-os/capabilities/internal/identity"
	"github.com/opendx-os/opendx-os/capabilities/internal/telemetry"
)

func main() {
	ctx, stop := signal.NotifyContext(context.Background(), os.Interrupt, syscall.SIGTERM)
	defer stop()

	shutdownTelemetry, err := telemetry.Start(ctx, "dxos-identity")
	if err != nil {
		log.Fatalf("telemetry: %v", err)
	}
	defer func() {
		shutdown, cancel := context.WithTimeout(context.Background(), 5*time.Second)
		defer cancel()
		if err := shutdownTelemetry(shutdown); err != nil {
			log.Printf("telemetry shutdown: %v", err)
		}
	}()

	port := envOr("PORT", "8090")
	ttl, err := time.ParseDuration(envOr("ROLE_CACHE_TTL", "5s"))
	if err != nil || ttl < 0 || ttl > time.Minute {
		log.Fatal("ROLE_CACHE_TTL must be a duration between 0 and 1m")
	}
	dsn := os.Getenv("DATABASE_URL")
	if dsn == "" {
		log.Fatal("DATABASE_URL is required")
	}
	db, err := sql.Open("postgres", dsn)
	if err != nil {
		log.Fatalf("open database: %v", err)
	}
	defer func() { _ = db.Close() }()

	cfg := auth.VerifierConfig{IssuerURL: os.Getenv("OIDC_ISSUER_URL"), JWKSURL: os.Getenv("OIDC_JWKS_URL"), Audience: os.Getenv("OIDC_AUDIENCE")}
	authn, err := auth.WaitForAuthenticator(ctx, cfg, time.Minute, log.Printf)
	if err != nil {
		log.Fatal(err)
	}

	// Keycloak holds accounts and role assignments (ADR 0017); this service
	// administers both through the client dxos-identity-admin.
	secret := os.Getenv("KEYCLOAK_IDENTITY_SECRET")
	if secret == "" {
		log.Fatal("KEYCLOAK_IDENTITY_SECRET is required (scripts/init-env.sh generates it)")
	}
	keycloak, err := identity.NewKeycloakAdmin(envOr("KEYCLOAK_URL", "http://keycloak:8085"), envOr("KEYCLOAK_REALM", "dxos"), secret)
	if err != nil {
		log.Fatalf("identity administration: %v", err)
	}
	every, err := time.ParseDuration(envOr("ACCOUNT_SYNC_INTERVAL", "5m"))
	if err != nil || every < time.Minute {
		log.Fatal("ACCOUNT_SYNC_INTERVAL must be a duration of at least 1m")
	}

	store := authz.PostgresStore{DB: db}
	resolver := authz.NewResolver(authn, store, ttl)
	// Grant and revoke write Keycloak first, then the database mirror; the
	// periodic sync keeps core.users and core.user_roles equal to Keycloak.
	// BOOTSTRAP_OPERATOR_EMAIL names the account that becomes the first
	// operator of a new installation.
	resolver.Administer(store, keycloak, os.Getenv("BOOTSTRAP_OPERATOR_EMAIL"))
	go resolver.RunAccountSync(ctx, every)
	mux := http.NewServeMux()
	mux.Handle("/api/identity/", identity.Handler(resolver, identity.PostgresStore{DB: db}, keycloak))
	mux.Handle("/", authz.Handler(resolver))
	srv := &http.Server{
		Addr:              ":" + port,
		Handler:           telemetry.Handler(mux),
		ReadHeaderTimeout: 5 * time.Second,
	}
	go func() {
		<-ctx.Done()
		shutdown, cancel := context.WithTimeout(context.Background(), 5*time.Second)
		defer cancel()
		_ = srv.Shutdown(shutdown)
	}()
	log.Printf("dxos-identity listening on :%s (role cache %s)", port, ttl)
	if err := srv.ListenAndServe(); err != nil && !errors.Is(err, http.ErrServerClosed) {
		log.Fatal(err)
	}
}

func envOr(key, fallback string) string {
	if v := os.Getenv(key); v != "" {
		return v
	}
	return fallback
}
