//go:build integration

// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 DX-OS Open-Core Contributors

package files

import (
	"bytes"
	"context"
	"encoding/json"
	"mime/multipart"
	"net/http"
	"net/http/httptest"
	"os"
	"strings"
	"sync/atomic"
	"testing"

	"github.com/opendx-os/opendx-os/capabilities/internal/auth"
	"github.com/opendx-os/opendx-os/capabilities/internal/testutil"
)

const knowledgePolicy = `{"version":1,"application":{"allowedRoles":["role_procurement_requester","role_procurement_finance"],"manageRoles":["role_procurement_manager"]}}`

func knowledgeFixture(t *testing.T) (*Service, *testutil.Platform, *auth.Identity, *auth.Identity) {
	t.Helper()
	s, db, requester, _, _ := fileFixture(t)
	p := platforms[requester]
	if _, err := db.Exec(`INSERT INTO core.capabilities (cap_id,display_name,category_hpdi,base_route,enabled)
VALUES ('cap-ai','AI','I','/api/cap/ai',true) ON CONFLICT DO NOTHING`); err != nil {
		t.Fatal(err)
	}
	if _, err := db.Exec(`INSERT INTO core.app_capabilities (app_id,cap_id) VALUES ('procurement','cap-ai')`); err != nil {
		t.Fatal(err)
	}
	if _, err := db.Exec(`UPDATE core.apps SET spec=jsonb_set(
		jsonb_set(spec,'{capabilities}',(spec->'capabilities')||'"cap-ai"'::jsonb),'{knowledge}',$1::jsonb)
		WHERE app_id='procurement'`, knowledgePolicy); err != nil {
		t.Fatal(err)
	}
	role := "role_procurement_manager"
	manager := &auth.Identity{UserID: p.User(t, "manager", p.OrgUnit(t, "B"), role), Role: role}
	s.EnableKnowledgeUploads(true)
	return s, p, manager, requester
}

func knowledgeRequest(s *Service, actor *auth.Identity, r *http.Request) *httptest.ResponseRecorder {
	w := httptest.NewRecorder()
	r.Header.Set("Authorization", "Bearer valid")
	s.AuthenticatedHandler(identityAuthorizer{actor}).ServeHTTP(w, r)
	return w
}

type identityAuthorizer struct{ actor *auth.Identity }

func (a identityAuthorizer) Authorize(context.Context, string, string) (*auth.Identity, error) {
	return a.actor, nil
}

func postKnowledge(t *testing.T, s *Service, actor *auth.Identity) *httptest.ResponseRecorder {
	t.Helper()
	var body bytes.Buffer
	form := multipart.NewWriter(&body)
	if err := form.WriteField("app_id", "procurement"); err != nil {
		t.Fatal(err)
	}
	part, err := form.CreateFormFile("file", "knowledge.pdf")
	if err != nil {
		t.Fatal(err)
	}
	if _, err := part.Write([]byte("%PDF-1.7\napplication knowledge")); err != nil {
		t.Fatal(err)
	}
	if err := form.Close(); err != nil {
		t.Fatal(err)
	}
	r := httptest.NewRequest(http.MethodPost, "/api/cap/process/files/knowledge/upload", &body)
	r.Header.Set("Content-Type", form.FormDataContentType())
	return knowledgeRequest(s, actor, r)
}

func migrateKnowledge(t *testing.T, p *testutil.Platform) {
	t.Helper()
	migration, err := os.ReadFile("../../../platform/postgres/migrations/core/0009_app_knowledge_policy.sql")
	if err != nil {
		t.Fatal(err)
	}
	if _, err := p.Admin.Exec(string(migration)); err != nil {
		t.Fatal(err)
	}
}

func uploadKnowledgePDF(t *testing.T, s *Service, manager *auth.Identity) FileObject {
	t.Helper()
	w := postKnowledge(t, s, manager)
	var file FileObject
	if w.Code != http.StatusOK || json.Unmarshal(w.Body.Bytes(), &file) != nil ||
		file.ID == "" || file.ScanStatus != "QUARANTINED" {
		t.Fatalf("upload: HTTP %d %s", w.Code, w.Body)
	}
	return file
}

func TestKnowledgeUploadManagerOnly(t *testing.T) {
	s, p, manager, requester := knowledgeFixture(t)
	migrateKnowledge(t, p)
	if w := postKnowledge(t, s, requester); w.Code != http.StatusForbidden {
		t.Fatalf("upload without MANAGE: HTTP %d %s", w.Code, w.Body)
	}
	file := uploadKnowledgePDF(t, s, manager)
	var app, owner, policy string
	err := p.Admin.QueryRow(`SELECT app_id, uploaded_by::text, read_policy FROM core.files WHERE id=$1`,
		file.ID).Scan(&app, &owner, &policy)
	if err != nil || app != "procurement" || owner != manager.UserID || policy != "APP_KNOWLEDGE" {
		t.Fatalf("upload metadata app=%q owner=%q policy=%q: %v", app, owner, policy, err)
	}
}

func TestKnowledgeScanStatusIsUploaderOnly(t *testing.T) {
	s, p, manager, _ := knowledgeFixture(t)
	migrateKnowledge(t, p)
	file := uploadKnowledgePDF(t, s, manager)
	if err := s.ScanPending(context.Background(), 10); err != nil {
		t.Fatal(err)
	}
	path := "/api/cap/process/files/knowledge/" + file.ID + "/status"
	w := knowledgeRequest(s, manager, httptest.NewRequest(http.MethodGet, path, nil))
	var body map[string]string
	if err := json.Unmarshal(w.Body.Bytes(), &body); err != nil || w.Code != http.StatusOK ||
		len(body) != 2 || body["file_id"] != file.ID || body["scan_status"] != "CLEAN" {
		t.Fatalf("scan status: HTTP %d %s", w.Code, w.Body)
	}
	other := &auth.Identity{UserID: p.User(t, "other-manager", "", manager.Role), Role: manager.Role}
	w = knowledgeRequest(s, other, httptest.NewRequest(http.MethodGet, path, nil))
	if w.Code != http.StatusNotFound {
		t.Fatalf("another manager polled upload: HTTP %d %s", w.Code, w.Body)
	}
	if _, err := p.Admin.Exec(`DELETE FROM core.user_roles WHERE user_id=$1 AND role_name=$2`, manager.UserID, manager.Role); err != nil {
		t.Fatal(err)
	}
	w = knowledgeRequest(s, manager, httptest.NewRequest(http.MethodGet, path, nil))
	if w.Code != http.StatusNotFound {
		t.Fatalf("revoked manager polled upload: HTTP %d %s", w.Code, w.Body)
	}
}

func TestKnowledgeCannotAttachOrReadAsAttachment(t *testing.T) {
	s, p, manager, _ := knowledgeFixture(t)
	migrateKnowledge(t, p)
	file := uploadKnowledgePDF(t, s, manager)
	if err := s.ScanPending(context.Background(), 10); err != nil {
		t.Fatal(err)
	}
	if _, err := p.Admin.Exec(`INSERT INTO core.user_roles(user_id,role_name) VALUES ($1,'role_procurement_requester')`, manager.UserID); err != nil {
		t.Fatal(err)
	}
	values := map[string]any{"vendor_name": "test", "item_description": "test", "quoted_amount": 100, "quote_file_id": file.ID}
	if _, err := p.TryInsert(manager.UserID, "role_procurement_requester", values); err == nil ||
		!strings.Contains(err.Error(), "only a file you uploaded to this application can be attached") {
		t.Fatalf("ordinary attachment write should reject a clean knowledge file: %v", err)
	}
	w := knowledgeRequest(s, manager, httptest.NewRequest(http.MethodGet, "/api/cap/process/files/"+file.ID, nil))
	if w.Code != http.StatusNotFound || bytes.Contains(w.Body.Bytes(), []byte("%PDF")) {
		t.Fatalf("generic download returned knowledge: HTTP %d", w.Code)
	}
}

func TestAppKnowledgePolicyMigration(t *testing.T) {
	_, p, manager, _ := knowledgeFixture(t)
	db := p.Admin
	oldAttachment := p.File(t, manager.UserID, "CLEAN")
	insert := func(name, mimeType, policy string) error {
		_, err := db.Exec(`INSERT INTO core.files
			(app_id,bucket,object_key,file_name,sha256_hash,uploaded_by,mime_type,size_bytes,read_policy)
			VALUES ('procurement','bucket',$1,$1,repeat('a',64),$2,$3,10,$4)`,
			name, manager.UserID, mimeType, policy)
		return err
	}
	if err := insert("private.md", "text/markdown", "OWNER_ONLY"); err != nil {
		t.Fatal(err)
	}
	migrateKnowledge(t, p)
	if err := insert("knowledge.pdf", "application/pdf", "APP_KNOWLEDGE"); err != nil {
		t.Fatal(err)
	}
	if err := insert("knowledge.md", "text/markdown", "APP_KNOWLEDGE"); err != nil {
		t.Fatal(err)
	}
	if err := insert("unknown.pdf", "application/pdf", "UNKNOWN"); err == nil {
		t.Fatal("unknown policy accepted")
	}
	if err := insert("attachment.md", "text/markdown", "APP_ATTACHMENT"); err == nil {
		t.Fatal("ordinary Markdown attachment accepted")
	}
	for _, id := range []string{oldAttachment, p.File(t, manager.UserID, "CLEAN")} {
		var policy string
		if err := db.QueryRow(`SELECT read_policy FROM core.files WHERE id=$1`, id).Scan(&policy); err != nil ||
			policy != "APP_ATTACHMENT" {
			t.Fatalf("attachment policy %q: %v", policy, err)
		}
	}
	if _, err := db.Exec(`UPDATE core.files SET read_policy='OWNER_ONLY' WHERE object_key='knowledge.pdf'`); err == nil {
		t.Fatal("knowledge file relabeled")
	}
	if _, err := db.Exec(`UPDATE core.files SET read_policy='APP_KNOWLEDGE' WHERE id=$1`, oldAttachment); err == nil {
		t.Fatal("ordinary attachment promoted")
	}
	var privatePolicy string
	if err := db.QueryRow(`SELECT read_policy FROM core.files WHERE object_key='private.md'`).Scan(&privatePolicy); err != nil ||
		privatePolicy != "OWNER_ONLY" {
		t.Fatalf("personal Markdown policy %q: %v", privatePolicy, err)
	}
}

func TestKnowledgeDownloadRechecksRead(t *testing.T) {
	s, p, manager, reader := knowledgeFixture(t)
	migrateKnowledge(t, p)
	file := uploadKnowledgePDF(t, s, manager)
	if err := s.ScanPending(context.Background(), 10); err != nil {
		t.Fatal(err)
	}
	var hash string
	if err := p.Admin.QueryRow("SELECT sha256_hash FROM core.files WHERE id=$1", file.ID).Scan(&hash); err != nil {
		t.Fatal(err)
	}
	var revoked atomic.Bool
	var checks atomic.Int32
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		checks.Add(1)
		if r.URL.Path != "/internal/v1/knowledge-file-access/validate" || r.Header.Get("Authorization") != "Bearer service" {
			t.Errorf("unexpected validation request %s", r.URL.Path)
			w.WriteHeader(http.StatusForbidden)
			return
		}
		var args map[string]string
		if err := json.NewDecoder(r.Body).Decode(&args); err != nil || revoked.Load() ||
			args["actor_id"] != reader.UserID || args["role"] != reader.Role || args["file_id"] != file.ID {
			w.WriteHeader(http.StatusNotFound)
			return
		}
		_ = json.NewEncoder(w).Encode(map[string]string{
			"file_id": file.ID, "sha256": hash, "app_id": "procurement", "read_policy": "APP_KNOWLEDGE",
			"document_id": "77777777-7777-4777-8777-777777777777", "version_id": "88888888-8888-4888-8888-888888888888",
		})
	}))
	t.Cleanup(server.Close)
	client, err := NewDelegationClient(server.URL, func(context.Context) (string, error) { return "service", nil })
	if err != nil {
		t.Fatal(err)
	}
	s.ConfigureKnowledgeReader(client)
	route := "/api/cap/process/files/" + file.ID
	w := knowledgeRequest(s, reader, httptest.NewRequest(http.MethodGet, route, nil))
	if w.Code != http.StatusOK || !bytes.Contains(w.Body.Bytes(), []byte("%PDF")) || checks.Load() != 2 {
		t.Fatalf("authorized original: HTTP %d, %d checks", w.Code, checks.Load())
	}
	s.storage = revokeStorage{Storage: s.storage, before: func() { revoked.Store(true) }}
	w = knowledgeRequest(s, reader, httptest.NewRequest(http.MethodGet, route, nil))
	if w.Code != http.StatusNotFound || bytes.Contains(w.Body.Bytes(), []byte("%PDF")) || checks.Load() != 4 {
		t.Fatalf("revoked original leaked: HTTP %d, %d checks", w.Code, checks.Load())
	}
}

func TestKnowledgeUploadRequiresLiveAppCapabilityBindings(t *testing.T) {
	s, p, manager, _ := knowledgeFixture(t)
	migrateKnowledge(t, p)
	if _, err := p.Admin.Exec("DELETE FROM core.app_capabilities WHERE app_id='procurement' AND cap_id='cap-ai'"); err != nil {
		t.Fatal(err)
	}
	if w := postKnowledge(t, s, manager); w.Code != http.StatusForbidden {
		t.Fatalf("declared but unbound AI dependency admitted an upload: HTTP %d", w.Code)
	}
}
