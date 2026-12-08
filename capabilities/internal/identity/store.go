// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 DX-OS Open-Core Contributors

package identity

import (
	"context"
	"database/sql"
	"errors"

	"github.com/lib/pq"
)

// ErrConflict means the mirrored email already belongs to another account.
var ErrConflict = errors.New("account already exists")

// AccountStore records an administered account and its audit action.
type AccountStore interface {
	RecordAccount(ctx context.Context, actor, action string, account Account) error
}

// PostgresStore administers accounts through the restricted database function.
type PostgresStore struct{ DB *sql.DB }

// RecordAccount implements AccountStore.
func (s PostgresStore) RecordAccount(ctx context.Context, actor, action string, account Account) error {
	var email, name, enabled any
	if action != "RESET_PASSWORD" {
		email, name, enabled = account.Email, account.displayName(), account.Enabled
	}
	_, err := s.DB.ExecContext(ctx, `SELECT core.administer_account($1, $2, $3, $4, $5, $6)`,
		actor, account.ID, action, email, name, enabled)
	var pqErr *pq.Error
	if errors.As(err, &pqErr) && pqErr.Code == "23505" {
		return ErrConflict
	}
	return err
}
