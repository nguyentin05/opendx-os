// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 DX-OS Open-Core Contributors

package files

import (
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"io"
	"net/http"
	"net/url"
	"strings"
	"time"

	"github.com/opendx-os/opendx-os/capabilities/internal/auth"
)

type SourceGrant struct {
	AppID      string    `json:"app_id"`
	ReadPolicy string    `json:"read_policy"`
	DocumentID string    `json:"document_id"`
	VersionID  string    `json:"version_id"`
	JobID      string    `json:"job_id"`
	LeaseID    string    `json:"lease_id"`
	WorkerID   string    `json:"worker_id"`
	SourceKind string    `json:"source_kind"`
	SourceID   string    `json:"source_id"`
	SHA256     string    `json:"sha256"`
	OwnerID    string    `json:"owner_id"`
	ExpiresAt  time.Time `json:"expires_at"`
}

type DelegationValidator interface {
	ValidateDelegation(context.Context, string, string, string) (SourceGrant, error)
}

func (s *Service) DelegatedHandler(verifier auth.SubjectVerifier, workerSubject string, validator DelegationValidator) http.Handler {
	mux := http.NewServeMux()
	mux.HandleFunc("GET /internal/v1/files/{id}", func(w http.ResponseWriter, r *http.Request) {
		source := strings.ToLower(r.PathValue("id"))
		tokens := r.Header.Values("X-Source-Delegation")
		if validator == nil || !uuid.MatchString(source) || len(tokens) != 1 || len(tokens[0]) > 200 {
			fileError(w, 404)
			return
		}
		worker := ServiceSubject(r.Context())
		grant, err := validator.ValidateDelegation(r.Context(), tokens[0], worker, source)
		if err != nil || grant.SourceKind != "UPLOAD" || grant.SourceID != source ||
			grant.WorkerID != worker || !grant.ExpiresAt.After(time.Now()) ||
			!uuid.MatchString(grant.DocumentID) || !uuid.MatchString(grant.VersionID) ||
			!uuid.MatchString(grant.JobID) || !uuid.MatchString(grant.LeaseID) ||
			!uuid.MatchString(grant.OwnerID) || (grant.ReadPolicy != "OWNER_ONLY" && grant.ReadPolicy != "APP_KNOWLEDGE") {
			fileError(w, 404)
			return
		}
		key, err := s.delegatedSource(r.Context(), grant)
		if err != nil {
			fileError(w, 404)
			return
		}
		data, err := s.verified(r.Context(), key, grant.SHA256)
		if err != nil {
			fileError(w, 503)
			return
		}
		final, err := validator.ValidateDelegation(r.Context(), tokens[0], worker, source)
		grant.ExpiresAt = grant.ExpiresAt.UTC()
		final.ExpiresAt = final.ExpiresAt.UTC()
		if err != nil || final != grant || !final.ExpiresAt.After(time.Now()) {
			fileError(w, 404)
			return
		}
		if _, err = s.delegatedSource(r.Context(), final); err != nil {
			fileError(w, 404)
			return
		}
		w.Header().Set("Cache-Control", "no-store")
		w.Header().Set("Content-Type", "application/octet-stream")
		w.Header().Set("Content-Disposition", "attachment")
		w.Header().Set("X-Content-Type-Options", "nosniff")
		_, _ = w.Write(data)
	})
	return ServiceMiddleware(verifier, workerSubject, mux)
}

func (s *Service) delegatedSource(ctx context.Context, g SourceGrant) (string, error) {
	var key string
	err := s.db.QueryRowContext(ctx, `SELECT object_key FROM core.files WHERE id=$1 AND bucket=$2 AND uploaded_by=$3 AND sha256_hash=$4 AND scan_status='CLEAN' AND read_policy=$5 AND app_id=$6`, g.SourceID, s.bucket, g.OwnerID, g.SHA256, g.ReadPolicy, g.AppID).Scan(&key)
	return key, err
}

type DelegationClient struct {
	endpoint string
	token    auth.TokenGetter
	client   *http.Client
}

func NewDelegationClient(endpoint string, token auth.TokenGetter) (*DelegationClient, error) {
	u, err := url.Parse(endpoint)
	if err != nil || u.Host == "" || u.User != nil || (u.Scheme != "http" && u.Scheme != "https") || u.RawQuery != "" || u.Fragment != "" || token == nil {
		return nil, errors.New("invalid internal validator configuration")
	}
	return &DelegationClient{endpoint: strings.TrimRight(endpoint, "/") + "/internal/v1/", token: token, client: &http.Client{Timeout: 3 * time.Second, CheckRedirect: func(*http.Request, []*http.Request) error { return http.ErrUseLastResponse }}}, nil
}

func (c *DelegationClient) ValidateDelegation(ctx context.Context, token, workerID, sourceID string) (SourceGrant, error) {
	var grant SourceGrant
	err := c.validate(ctx, "source-delegations/validate", map[string]string{
		"token": token, "worker_id": workerID, "source_id": sourceID,
	}, &grant)
	return grant, err
}

type knowledgeReadGrant struct {
	FileID     string `json:"file_id"`
	AppID      string `json:"app_id"`
	DocumentID string `json:"document_id"`
	VersionID  string `json:"version_id"`
	ReadPolicy string `json:"read_policy"`
	SHA256     string `json:"sha256"`
}

func (c *DelegationClient) validateKnowledgeRead(ctx context.Context, actor *auth.Identity, fileID string) (knowledgeReadGrant, error) {
	var grant knowledgeReadGrant
	err := c.validate(ctx, "knowledge-file-access/validate", map[string]string{
		"actor_id": actor.UserID, "role": actor.Role, "file_id": fileID,
	}, &grant)
	return grant, err
}

func (c *DelegationClient) validate(ctx context.Context, endpoint string, payload map[string]string, out any) error {
	bearer, err := c.token(ctx)
	if err != nil || strings.TrimSpace(bearer) == "" {
		return ErrAuthorityUnavailable
	}
	body, _ := json.Marshal(payload)
	req, err := http.NewRequestWithContext(ctx, "POST", c.endpoint+endpoint, bytes.NewReader(body))
	if err != nil {
		return ErrAuthorityUnavailable
	}
	req.Header.Set("Authorization", "Bearer "+bearer)
	req.Header.Set("Content-Type", "application/json")
	response, err := c.client.Do(req)
	if err != nil {
		return ErrAuthorityUnavailable
	}
	defer func() { _ = response.Body.Close() }()
	if response.StatusCode != http.StatusOK {
		return ErrDenied
	}
	raw, err := io.ReadAll(io.LimitReader(response.Body, 16385))
	if err != nil || len(raw) > 16384 || json.Unmarshal(raw, out) != nil {
		return ErrAuthorityUnavailable
	}
	return nil
}
