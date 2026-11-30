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

package files

import (
	"bytes"
	"context"
	"encoding/json"
	"github.com/opendx-os/opendx-os/capabilities/internal/auth"
	"mime/multipart"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
)

type verifier struct{}

func (verifier) Authorize(context.Context, string, string) (*auth.Identity, error) {
	return &auth.Identity{UserID: "22222222-2222-4222-8222-222222222222", Role: "role_procurement_requester"}, nil
}
func TestOrdinaryUserCannotMarkClean(t *testing.T) {
	s := &Service{}
	r := httptest.NewRequest("POST", "/api/cap/process/files/x/clean", strings.NewReader(`{"scan_status":"CLEAN"}`))
	r.Header.Set("Authorization", "Bearer valid")
	w := httptest.NewRecorder()
	s.AuthenticatedHandler(verifier{}).ServeHTTP(w, r)
	if w.Code != 404 {
		t.Fatalf("status %d", w.Code)
	}
}
func TestUploadRequiresAuthentication(t *testing.T) {
	w := httptest.NewRecorder()
	(&Service{}).AuthenticatedHandler(verifier{}).ServeHTTP(w, httptest.NewRequest(http.MethodPost, "/api/cap/process/files/upload", nil))
	if w.Code != 401 {
		t.Fatal(w.Code)
	}
}

func TestAttachmentDisposition(t *testing.T) {
	cases := []struct {
		stored string
		want   string
	}{
		{"quote.pdf", `attachment; filename=quote.pdf`},
		{"báo giá.pdf", `attachment; filename*=utf-8''b%C3%A1o%20gi%C3%A1.pdf`},
		{"../../etc/passwd.pdf", `attachment; filename=passwd.pdf`},
		{"bad\"name\r\n.pdf", `attachment; filename="bad\"name.pdf"`},
		{"\r\n", "attachment"},
	}
	for _, test := range cases {
		if got := attachmentDisposition(test.stored); got != test.want {
			t.Errorf("attachmentDisposition(%q) = %q, want %q", test.stored, got, test.want)
		}
	}
	if got := attachmentDisposition("bad\r\nname.pdf"); strings.ContainsAny(got, "\r\n") {
		t.Errorf("header injection in %q", got)
	}
}

func TestUnsupportedUploadNamesTheAcceptedTypes(t *testing.T) {
	for _, c := range []struct {
		path     string
		accepted []string
	}{
		{"/api/cap/process/files/upload", AttachmentTypes},
		{"/api/cap/process/files/private/upload", LibraryTypes},
		{"/api/cap/process/files/knowledge/upload", []string{"application/pdf", "text/markdown"}},
	} {
		var body bytes.Buffer
		form := multipart.NewWriter(&body)
		_ = form.WriteField("app_id", "procurement")
		part, _ := form.CreateFormFile("file", "report.docx")
		_, _ = part.Write([]byte("PK\x03\x04\x14\x00\x06\x00word/document.xml"))
		_ = form.Close()
		r := httptest.NewRequest(http.MethodPost, c.path, &body)
		r.Header.Set("Content-Type", form.FormDataContentType())
		r.Header.Set("Authorization", "Bearer valid")
		w := httptest.NewRecorder()
		(&Service{privateUploadsEnabled: true, knowledgeUploadsEnabled: true}).AuthenticatedHandler(verifier{}).ServeHTTP(w, r)
		var reply struct {
			Error struct {
				Code, Message string
				Accepted      []string
			}
		}
		if e := json.Unmarshal(w.Body.Bytes(), &reply); e != nil || w.Code != 415 || reply.Error.Code != "UNSUPPORTED_FORMAT" || reply.Error.Message == "" || strings.Join(reply.Error.Accepted, ",") != strings.Join(c.accepted, ",") {
			t.Fatalf("%s: %d %s", c.path, w.Code, w.Body)
		}
	}
}

func TestKnowledgeRoutesRequireAuthentication(t *testing.T) {
	s := (&Service{}).AuthenticatedHandler(verifier{})
	for _, c := range []struct {
		method, path string
	}{
		{http.MethodPost, "/api/cap/process/files/knowledge/upload"},
		{http.MethodGet, "/api/cap/process/files/knowledge/00000000-0000-4000-8000-000000000001/status"},
	} {
		w := httptest.NewRecorder()
		s.ServeHTTP(w, httptest.NewRequest(c.method, c.path, nil))
		if w.Code != 401 {
			t.Fatalf("%s %s: status %d", c.method, c.path, w.Code)
		}
	}
}

func TestKnowledgeUploadRejectsClientPolicyField(t *testing.T) {
	var body bytes.Buffer
	form := multipart.NewWriter(&body)
	_ = form.WriteField("app_id", "procurement")
	_ = form.WriteField("read_policy", "OWNER_ONLY")
	part, _ := form.CreateFormFile("file", "policy.md")
	_, _ = part.Write([]byte("# Policy\n"))
	_ = form.Close()
	r := httptest.NewRequest(http.MethodPost, "/api/cap/process/files/knowledge/upload", &body)
	r.Header.Set("Content-Type", form.FormDataContentType())
	r.Header.Set("Authorization", "Bearer valid")
	w := httptest.NewRecorder()
	(&Service{knowledgeUploadsEnabled: true}).AuthenticatedHandler(verifier{}).ServeHTTP(w, r)
	if w.Code != 400 {
		t.Fatalf("client policy field accepted: %d %s", w.Code, w.Body)
	}
}

func TestInvalidFileNameNamesTheField(t *testing.T) {
	w := httptest.NewRecorder()
	refuseContent(w, ErrFileName, false)
	var reply struct{ Error map[string]string }
	if e := json.Unmarshal(w.Body.Bytes(), &reply); e != nil || w.Code != 400 || reply.Error["code"] != "INVALID_FILE_NAME" || reply.Error["field"] != "file" {
		t.Fatalf("%d %s", w.Code, w.Body)
	}
	// Other content refusals keep the status-only envelope.
	w = httptest.NewRecorder()
	refuseContent(w, ErrContent, false)
	if w.Code != 400 || !strings.Contains(w.Body.String(), `"code":"Bad Request"`) {
		t.Fatalf("%d %s", w.Code, w.Body)
	}
}
