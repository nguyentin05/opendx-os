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
	"encoding/json"
	"errors"
	"io"
	"mime"
	"net/http"
	"path"
	"strings"
	"unicode"

	"github.com/opendx-os/opendx-os/capabilities/internal/auth"
)

func fileError(w http.ResponseWriter, status int) {
	w.Header().Set("Content-Type", "application/json")
	w.WriteHeader(status)
	_ = json.NewEncoder(w).Encode(map[string]any{"error": map[string]string{"code": http.StatusText(status), "message": http.StatusText(status)}}) // Best-effort response; the client may have disconnected.
}

// refuseContent answers an upload the client can correct with a code and a
// message; other content refusals keep the status-only envelope.
func refuseContent(w http.ResponseWriter, e error, private bool) {
	refusal := map[string]any{}
	status := 400
	switch {
	case errors.Is(e, ErrFormat):
		status = 415
		refusal["code"], refusal["message"], refusal["accepted"] = "UNSUPPORTED_FORMAT", "This file format is not accepted", AttachmentTypes
		if private {
			refusal["accepted"] = LibraryTypes
		}
	case errors.Is(e, ErrFileName):
		refusal["code"], refusal["message"], refusal["field"] = "INVALID_FILE_NAME", "The file name is empty, too long or contains control characters", "file"
	default:
		fileError(w, status)
		return
	}
	w.Header().Set("Content-Type", "application/json")
	w.WriteHeader(status)
	_ = json.NewEncoder(w).Encode(map[string]any{"error": refusal}) // Best-effort response; the client may have disconnected.
}

func (s *Service) AuthenticatedHandler(v auth.Authorizer) http.Handler {
	mux := http.NewServeMux()
	mux.HandleFunc("POST /api/cap/process/files/upload", s.uploadHTTP)
	mux.HandleFunc("POST /api/cap/process/files/private/upload", func(w http.ResponseWriter, r *http.Request) {
		if !s.privateUploadsEnabled {
			fileError(w, 503)
			return
		}
		s.uploadHTTP(w, r)
	})
	mux.HandleFunc("POST /api/cap/process/files/knowledge/upload", func(w http.ResponseWriter, r *http.Request) {
		if !s.knowledgeUploadsEnabled {
			fileError(w, 503)
			return
		}
		s.uploadHTTP(w, r)
	})
	mux.HandleFunc("GET /api/cap/process/files/knowledge/{file_id}/status", s.knowledgeStatusHTTP)
	mux.HandleFunc("GET /api/cap/process/files/{file_id}", s.downloadHTTP)
	return auth.Middleware(v, mux)
}

func (s *Service) uploadHTTP(w http.ResponseWriter, r *http.Request) {
	id, e := auth.ExtractIdentity(r)
	if e != nil {
		fileError(w, 401)
		return
	}
	r.Body = http.MaxBytesReader(w, r.Body, MaxSize+(64<<10))
	reader, e := r.MultipartReader()
	if e != nil {
		fileError(w, 400)
		return
	}
	knowledge := r.URL.Path == "/api/cap/process/files/knowledge/upload"
	private := knowledge || r.URL.Path == "/api/cap/process/files/private/upload"
	var app, name string
	var content []byte
	seen := map[string]bool{}
	for {
		p, e := reader.NextPart()
		if e == io.EOF {
			break
		}
		if e != nil {
			fileError(w, 400)
			return
		}
		field := p.FormName()
		if seen[field] || field != "app_id" && field != "file" {
			_ = p.Close()
			fileError(w, 400)
			return
		}
		seen[field] = true
		if field == "app_id" {
			b, e := io.ReadAll(io.LimitReader(p, 257))
			if e != nil || len(b) > 256 || p.FileName() != "" {
				_ = p.Close()
				fileError(w, 400)
				return
			}
			app = string(b)
		} else {
			var e error
			if private {
				content, _, e = readPrivateContent(p.FileName(), p)
			} else {
				content, _, e = readContent(p)
			}
			if e != nil {
				_ = p.Close()
				refuseContent(w, e, private)
				return
			}
			name = p.FileName()
		}
		_ = p.Close()
	}
	if !seen["file"] || !seen["app_id"] {
		fileError(w, 400)
		return
	}
	var f *FileObject
	if knowledge {
		f, e = s.UploadKnowledge(r.Context(), id, app, name, bytes.NewReader(content))
	} else if private {
		f, e = s.UploadPrivate(r.Context(), id, app, name, bytes.NewReader(content))
	} else {
		f, e = s.Upload(r.Context(), id, app, name, bytes.NewReader(content))
	}
	if e != nil {
		status := 503
		if errors.Is(e, ErrDenied) {
			status = 403
		} else if errors.Is(e, ErrContent) {
			refuseContent(w, e, private)
			return
		}
		fileError(w, status)
		return
	}
	w.Header().Set("Content-Type", "application/json")
	_ = json.NewEncoder(w).Encode(f) // Best-effort response; the client may have disconnected.
}

func (s *Service) knowledgeStatusHTTP(w http.ResponseWriter, r *http.Request) {
	actor, err := auth.ExtractIdentity(r)
	if err != nil {
		fileError(w, http.StatusUnauthorized)
		return
	}
	status, err := s.knowledgeStatus(r.Context(), actor, r.PathValue("file_id"))
	if err != nil {
		code := http.StatusServiceUnavailable
		if errors.Is(err, ErrDenied) {
			code = http.StatusNotFound
		}
		fileError(w, code)
		return
	}
	w.Header().Set("Cache-Control", "no-store")
	w.Header().Set("Content-Type", "application/json")
	_ = json.NewEncoder(w).Encode(status)
}

func (s *Service) downloadHTTP(w http.ResponseWriter, r *http.Request) {
	id, e := auth.ExtractIdentity(r)
	if e != nil {
		fileError(w, 401)
		return
	}
	stream, name, e := s.download(r.Context(), id, r.PathValue("file_id"))
	if e != nil {
		status := 503
		if errors.Is(e, ErrDenied) {
			status = 404
		} else if errors.Is(e, ErrUnclean) {
			status = 422
		}
		fileError(w, status)
		return
	}
	defer func() { _ = stream.Close() }()
	w.Header().Set("Content-Type", "application/octet-stream")
	w.Header().Set("Content-Disposition", attachmentDisposition(name))
	w.Header().Set("X-Content-Type-Options", "nosniff")
	w.Header().Set("Cache-Control", "no-store")
	_, _ = io.Copy(w, stream) // The response may already be partially written.
}

func attachmentDisposition(stored string) string {
	name := strings.Map(func(r rune) rune {
		if unicode.IsControl(r) {
			return -1
		}
		return r
	}, path.Base(stored))
	if name == "" {
		return "attachment"
	}
	if value := mime.FormatMediaType("attachment", map[string]string{"filename": name}); value != "" {
		return value
	}
	return "attachment"
}
