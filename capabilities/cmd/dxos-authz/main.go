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

// Command dxos-authz is the platform's authorization service (ADR 0007): the
// Hasura authentication webhook and the /api/auth/me endpoint. Keycloak
// authenticates; this service decides which roles a caller holds, from
// core.user_roles.
package main

import (
	"context"
	"database/sql"
	"errors"
	"fmt"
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
	if len(os.Args) > 1 && os.Args[1] == "migrate-roles" {
		if err := migrateRoles(os.Args[2:]); err != nil {
			log.Fatal(err)
		}
		return
	}

	ctx, stop := signal.NotifyContext(context.Background(), os.Interrupt, syscall.SIGTERM)
	defer stop()

	shutdownTelemetry, err := telemetry.Start(ctx, "dxos-authz")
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
	// One switch decides whether the role mirror writes (ADR 0016): unset or
	// webhook-shadow reports, jwt applies. Any other value is refused.
	mode, err := authz.ParseAuthMode(os.Getenv("AUTH_MODE"))
	if err != nil {
		log.Fatal(err)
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

	store := authz.PostgresStore{DB: db}
	resolver := authz.NewResolver(authn, store, ttl)
	// Operators manage role assignments here. BOOTSTRAP_OPERATOR_EMAIL names
	// the account that becomes the first operator of a new installation.
	resolver.Administer(store, os.Getenv("BOOTSTRAP_OPERATOR_EMAIL"))
	// With the read-only Keycloak client dxos-directory
	// (platform/keycloak/service-clients.sh), the platform follows Keycloak:
	// people appear before their first sign-in, and accounts disabled or
	// deleted there are refused here.
	sync := false
	if secret := os.Getenv("KEYCLOAK_DIRECTORY_SECRET"); secret != "" {
		accounts, err := authz.NewKeycloakAccounts(envOr("KEYCLOAK_URL", "http://keycloak:8085"), envOr("KEYCLOAK_REALM", "dxos"), secret)
		if err != nil {
			log.Fatalf("account directory: %v", err)
		}
		resolver.MirrorAccounts(accounts)
		sync = true
	}
	var administration identity.Accounts
	var keycloakAdmin *identity.KeycloakAdmin
	if secret := os.Getenv("KEYCLOAK_IDENTITY_SECRET"); secret != "" {
		keycloakAdmin, err = identity.NewKeycloakAdmin(envOr("KEYCLOAK_URL", "http://keycloak:8085"),
			envOr("KEYCLOAK_REALM", "dxos"), secret)
		if err != nil {
			log.Fatalf("identity administration: %v", err)
		}
		administration = keycloakAdmin
		// Keycloak owns role assignments (ADR 0016): grant and revoke write the
		// dxos-runtime client-role mapping first, then the database mirror.
		resolver.MapRolesWith(keycloakAdmin)
		// The same credential reads who holds each client role, so the mirror
		// can compare it with core.user_roles on the account-sync tick.
		resolver.MirrorAssignments(keycloakAdmin, store, mode)
		sync = true
	} else if mode == authz.MirrorApply {
		log.Fatal("AUTH_MODE=jwt needs KEYCLOAK_IDENTITY_SECRET: the mirror cannot read the identity provider")
	}
	if sync {
		every, err := time.ParseDuration(envOr("ACCOUNT_SYNC_INTERVAL", "5m"))
		if err != nil || every < time.Minute {
			log.Fatal("ACCOUNT_SYNC_INTERVAL must be a duration of at least 1m")
		}
		go resolver.RunAccountSync(ctx, every)
	}
	mux := http.NewServeMux()
	mux.Handle("/api/identity/", identity.Handler(resolver, identity.PostgresStore{DB: db}, administration))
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
	log.Printf("dxos-authz listening on :%s (role cache %s)", port, ttl)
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

// migrateRoles backfills the identity provider's role mappings from
// core.user_roles (ADR 0016). It is a dry run unless --apply is given, and it
// prints counts only.
func migrateRoles(args []string) error {
	apply := false
	for _, arg := range args {
		switch arg {
		case "--apply":
			apply = true
		case "--dry-run":
		default:
			return fmt.Errorf("migrate-roles: unknown argument %q (usage: migrate-roles [--apply])", arg)
		}
	}
	secret := os.Getenv("KEYCLOAK_IDENTITY_SECRET")
	if secret == "" {
		return errors.New("migrate-roles: KEYCLOAK_IDENTITY_SECRET is required")
	}
	dsn := os.Getenv("DATABASE_URL")
	if dsn == "" {
		return errors.New("migrate-roles: DATABASE_URL is required")
	}
	db, err := sql.Open("postgres", dsn)
	if err != nil {
		return fmt.Errorf("migrate-roles: open database: %w", err)
	}
	defer func() { _ = db.Close() }()
	admin, err := identity.NewKeycloakAdmin(envOr("KEYCLOAK_URL", "http://keycloak:8085"),
		envOr("KEYCLOAK_REALM", "dxos"), secret)
	if err != nil {
		return fmt.Errorf("migrate-roles: identity provider: %w", err)
	}
	migration := identity.RoleMigration{Assignments: identity.PostgresAssignments{DB: db}, Mappings: admin}
	report, err := migration.Run(context.Background(), apply)
	if err != nil {
		return fmt.Errorf("migrate-roles: %w", err)
	}
	mode := "dry run"
	if apply {
		mode = "applied"
	}
	if apply {
		log.Printf("migrate-roles (%s): already mapped %d, added %d, unknown user %d, role unavailable %d",
			mode, report.AlreadyMapped, report.Added, report.UnknownUser, report.RoleUnavailable)
	} else {
		log.Printf("migrate-roles (%s): already mapped %d, to add %d, unknown user %d, role unavailable %d",
			mode, report.AlreadyMapped, report.ToAdd, report.UnknownUser, report.RoleUnavailable)
	}
	return nil
}
