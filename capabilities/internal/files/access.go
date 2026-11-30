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
	"database/sql"
	"encoding/json"
	"errors"
	"regexp"
	"strings"
	"time"

	"github.com/opendx-os/opendx-os/capabilities/internal/auth"
	"github.com/opendx-os/opendx-os/capabilities/internal/registry"
)

var uuid = regexp.MustCompile(`^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$`)

// application returns the app when the caller's role has any access rule in
// it: only such roles may upload files for it.
func (s *Service) application(ctx context.Context, id *auth.Identity, app string) (*registry.AppDefinition, error) {
	if id == nil || !uuid.MatchString(id.UserID) {
		return nil, ErrDenied
	}
	a, e := s.apps.Load(ctx, app)
	if e != nil || (!a.HasRole(id.Role) && !a.AllowsPersonalLibrary(id.Role)) {
		return nil, ErrDenied
	}
	return a, nil
}

type readAccess struct {
	key, hash, status, name string
	knowledge               knowledgeReadGrant
}

// readable returns where a file is stored when the caller may read it: they
// uploaded it, or it is attached to a record their role can read with the
// attachment column visible (scope and record filter included).
func (s *Service) readable(ctx context.Context, id *auth.Identity, file string) (readAccess, error) {
	if id == nil || !uuid.MatchString(file) {
		return readAccess{}, ErrDenied
	}
	var app, owner, policy string
	e := s.db.QueryRowContext(ctx, `SELECT app_id,uploaded_by::text,read_policy FROM core.files WHERE id=$1 AND bucket=$2`, file, s.bucket).Scan(&app, &owner, &policy)
	if e != nil {
		return readAccess{}, ErrDenied
	}
	if policy == "APP_KNOWLEDGE" {
		return s.knowledgeReadable(ctx, id, strings.ToLower(file), app)
	}
	if policy == "OWNER_ONLY" {
		if !strings.EqualFold(owner, id.UserID) {
			return readAccess{}, ErrDenied
		}
		if err := CheckIdentity(ctx, s.db, id); err != nil {
			return readAccess{}, privateAuthorityError(err)
		}
	}
	a, e := s.application(ctx, id, app)
	if e != nil {
		return readAccess{}, ErrDenied
	}
	if policy == "OWNER_ONLY" && !a.AllowsPersonalLibrary(id.Role) {
		return readAccess{}, ErrDenied
	}
	if policy != "OWNER_ONLY" && policy != "APP_ATTACHMENT" {
		return readAccess{}, ErrDenied
	}
	allowed := strings.EqualFold(owner, id.UserID)
	if !allowed {
		viewer, e := a.Viewer(ctx, s.db, strings.ToLower(id.UserID), id.Role)
		if e != nil {
			return readAccess{}, ErrDenied
		}
		for i := range a.Spec.Tables {
			table := &a.Spec.Tables[i]
			for _, attachment := range table.Attachments {
				rows, e := s.db.QueryContext(ctx, `SELECT to_jsonb(d) FROM `+table.Name+` d WHERE `+attachment.Column+`=$1`, file)
				if e != nil {
					return readAccess{}, ErrDenied
				}
				for rows.Next() && !allowed {
					var raw []byte
					if rows.Scan(&raw) != nil {
						continue
					}
					var row map[string]any
					d := json.NewDecoder(bytes.NewReader(raw))
					d.UseNumber()
					if d.Decode(&row) != nil {
						continue
					}
					ok, e := a.CanSee(table, viewer, row, attachment.Column)
					allowed = e == nil && ok
				}
				e = rows.Err()
				_ = rows.Close()
				if e != nil {
					return readAccess{}, ErrDenied
				}
			}
		}
	}
	if !allowed {
		return readAccess{}, ErrDenied
	}
	var access readAccess
	e = s.db.QueryRowContext(ctx, `SELECT object_key,sha256_hash,scan_status,file_name FROM core.files WHERE id=$1 AND app_id=$2 AND bucket=$3`, file, app, s.bucket).Scan(&access.key, &access.hash, &access.status, &access.name)
	return access, e
}

func (s *Service) knowledgeReadable(ctx context.Context, id *auth.Identity, file, app string) (readAccess, error) {
	if s.knowledgeReader == nil || id.Role == "" || !uuid.MatchString(id.UserID) {
		return readAccess{}, ErrDenied
	}
	proof, err := s.knowledgeReader.validateKnowledgeRead(ctx, id, file)
	if err != nil || proof.FileID != file || proof.AppID != app || proof.ReadPolicy != "APP_KNOWLEDGE" ||
		!uuid.MatchString(proof.DocumentID) || !uuid.MatchString(proof.VersionID) {
		return readAccess{}, ErrDenied
	}
	access := readAccess{hash: proof.SHA256, status: "CLEAN", knowledge: proof}
	err = s.db.QueryRowContext(ctx, `SELECT object_key,file_name FROM core.files
		WHERE id=$1 AND app_id=$2 AND bucket=$3 AND sha256_hash=$4
		  AND scan_status='CLEAN' AND read_policy='APP_KNOWLEDGE'`,
		file, app, s.bucket, proof.SHA256).Scan(&access.key, &access.name)
	if err != nil {
		return readAccess{}, ErrDenied
	}
	return access, nil
}

func privateAuthorityError(err error) error {
	if errors.Is(err, auth.ErrUnauthenticated) || errors.Is(err, auth.ErrForbidden) {
		return ErrDenied
	}
	return ErrAuthorityUnavailable
}

func (s *Service) manageKnowledge(ctx context.Context, actor *auth.Identity, appID string) error {
	if actor == nil || actor.Role == "" || !uuid.MatchString(actor.UserID) {
		return ErrDenied
	}
	if err := CheckIdentity(ctx, s.db, actor); err != nil {
		return privateAuthorityError(err)
	}
	app, err := s.apps.Load(ctx, appID)
	if err != nil || !app.ManagesApplicationKnowledge(actor.Role) {
		return ErrDenied
	}
	return nil
}

func (s *Service) knowledgeStatus(ctx context.Context, actor *auth.Identity, fileID string) (*FileObject, error) {
	if actor == nil || !uuid.MatchString(actor.UserID) || !uuid.MatchString(fileID) {
		return nil, ErrDenied
	}
	ctx, cancel := context.WithTimeout(ctx, 2*time.Second)
	defer cancel()
	status := FileObject{ID: strings.ToLower(fileID)}
	var app string
	err := s.db.QueryRowContext(ctx, `SELECT app_id,scan_status FROM core.files
		WHERE id=$1 AND bucket=$2 AND uploaded_by=$3 AND read_policy='APP_KNOWLEDGE'`,
		fileID, s.bucket, actor.UserID).Scan(&app, &status.ScanStatus)
	if errors.Is(err, sql.ErrNoRows) {
		return nil, ErrDenied
	}
	if err != nil {
		return nil, err
	}
	if err := s.manageKnowledge(ctx, actor, app); err != nil {
		return nil, err
	}
	return &status, nil
}
