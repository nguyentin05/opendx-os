//go:build integration

// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 DX-OS Open-Core Contributors
package files

import (
	"context"
	"github.com/opendx-os/opendx-os/capabilities/internal/auth"
	"net/http/httptest"
	"testing"
	"time"
)

type changingDelegation struct {
	grant SourceGrant
	calls int
}

func (v *changingDelegation) ValidateDelegation(context.Context, string, string, string) (SourceGrant, error) {
	v.calls++
	if v.calls > 1 {
		return SourceGrant{}, ErrDenied
	}
	return v.grant, nil
}
func TestDelegatedRevokedAfterFetch(t *testing.T) {
	s, db, a, _ := libraryFixture(t)
	f := privateUpload(t, s, a)
	if e := s.ScanPending(context.Background(), 10); e != nil {
		t.Fatal(e)
	}
	var hash string
	if e := db.QueryRow(`SELECT sha256_hash FROM core.files WHERE id=$1`, f.ID).Scan(&hash); e != nil {
		t.Fatal(e)
	}
	service := "77777777-7777-4777-8777-777777777777"
	verifier := serviceVerifier(func(context.Context, string) (auth.Subject, error) {
		return auth.Subject{UserID: service, ExpiresAt: time.Now().Add(time.Hour)}, nil
	})
	v := &changingDelegation{grant: SourceGrant{SourceKind: "UPLOAD", SourceID: f.ID, SHA256: hash, OwnerID: a.UserID, AppID: "procurement",
		ReadPolicy: "OWNER_ONLY", WorkerID: service, DocumentID: f.ID, VersionID: f.ID,
		JobID: f.ID, LeaseID: f.ID, ExpiresAt: time.Now().Add(time.Minute)}}
	h := s.DelegatedHandler(verifier, service, v)
	r := httptest.NewRequest("GET", "/internal/v1/files/"+f.ID, nil)
	r.Header.Set("Authorization", "Bearer service-token")
	r.Header.Set("X-Source-Delegation", "opaque-source-token")
	w := httptest.NewRecorder()
	h.ServeHTTP(w, r)
	if w.Code != 404 || v.calls != 2 {
		t.Fatal("revoked delegation emitted bytes", w.Code, v.calls)
	}
}

type validateGrant func(context.Context, string, string, string) (SourceGrant, error)

func (v validateGrant) ValidateDelegation(ctx context.Context, token, worker, file string) (SourceGrant, error) {
	return v(ctx, token, worker, file)
}

func TestKnowledgeDelegationBindsPolicyAppVersion(t *testing.T) {
	s, p, manager, _ := knowledgeFixture(t)
	migrateKnowledge(t, p)
	file := uploadKnowledgePDF(t, s, manager)
	if err := s.ScanPending(context.Background(), 10); err != nil {
		t.Fatal(err)
	}
	worker := "77777777-7777-4777-8777-777777777777"
	grant := SourceGrant{
		SourceKind: "UPLOAD", SourceID: file.ID, AppID: "procurement", ReadPolicy: "APP_KNOWLEDGE",
		WorkerID: worker, OwnerID: manager.UserID, DocumentID: file.ID, VersionID: file.ID, JobID: file.ID,
		LeaseID: file.ID, ExpiresAt: time.Now().UTC().Add(time.Minute),
	}
	if err := p.Admin.QueryRow("SELECT sha256_hash FROM core.files WHERE id=$1", file.ID).Scan(&grant.SHA256); err != nil {
		t.Fatal(err)
	}
	verifier := serviceVerifier(func(context.Context, string) (auth.Subject, error) {
		return auth.Subject{UserID: worker, ExpiresAt: time.Now().Add(time.Hour)}, nil
	})
	wrongApp, wrongPolicy, wrongVersion := grant, grant, grant
	wrongApp.AppID = "foreign"
	wrongPolicy.ReadPolicy = "OWNER_ONLY"
	wrongVersion.VersionID = worker
	for _, check := range []struct {
		name         string
		first, final SourceGrant
		want         int
	}{
		{name: "matches", first: grant, final: grant, want: 200},
		{name: "wrong app", first: wrongApp, final: grant, want: 404},
		{name: "wrong policy", first: wrongPolicy, final: grant, want: 404},
		{name: "version changed", first: grant, final: wrongVersion, want: 404},
	} {
		t.Run(check.name, func(t *testing.T) {
			calls := 0
			handler := s.DelegatedHandler(verifier, worker, validateGrant(
				func(context.Context, string, string, string) (SourceGrant, error) {
					calls++
					if calls == 1 {
						return check.first, nil
					}
					return check.final, nil
				},
			))
			request := httptest.NewRequest("GET", "/internal/v1/files/"+file.ID, nil)
			request.Header.Set("Authorization", "Bearer worker-token")
			request.Header.Set("X-Source-Delegation", "opaque-source-token")
			w := httptest.NewRecorder()
			handler.ServeHTTP(w, request)
			if w.Code != check.want {
				t.Fatalf("delegated source: status %d, expected %d", w.Code, check.want)
			}
		})
	}
}
