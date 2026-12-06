//go:build integration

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

package apply

import (
	"context"
	"testing"

	"github.com/opendx-os/opendx-os/operator/internal/keycloak"
	"github.com/opendx-os/opendx-os/operator/internal/testutil"
)

type recordingSyncer struct {
	desired map[string]string
	result  keycloak.Result
	err     error
}

func (s *recordingSyncer) SyncRoles(_ context.Context, desired map[string]string) (keycloak.Result, error) {
	s.desired = desired
	return s.result, s.err
}

func TestSyncRolesReadsCoreRolesIntegration(t *testing.T) {
	db := testutil.NewDatabase(t)
	if _, err := db.Exec(`
		INSERT INTO core.roles (name, description) VALUES
			('role_alpha', 'first'),
			('role_beta', 'second')`); err != nil {
		t.Fatal(err)
	}
	syncer := &recordingSyncer{result: keycloak.Result{Created: []string{"role_alpha", "role_beta"}}}
	runner := NewRunner(db, Config{}, nil)
	runner.SyncRolesTo(syncer)

	res, err := runner.SyncRoles(context.Background())
	if err != nil {
		t.Fatalf("sync roles: %v", err)
	}
	if len(res.Created) != 2 {
		t.Fatalf("result = %+v, want the syncer's result", res)
	}
	if got := syncer.desired["role_alpha"]; got != "first" {
		t.Fatalf("desired[role_alpha] = %q, want first (all: %v)", got, syncer.desired)
	}
	if got := syncer.desired["role_beta"]; got != "second" {
		t.Fatalf("desired[role_beta] = %q, want second", got)
	}
	if got := syncer.desired["role_operator"]; got != "Platform operations" {
		t.Fatalf("desired[role_operator] = %q, want the seeded platform role", got)
	}
}

func TestSyncRolesWithoutSyncerTouchesNothingIntegration(t *testing.T) {
	db := testutil.NewDatabase(t)
	runner := NewRunner(db, Config{}, nil)
	if _, err := runner.SyncRoles(context.Background()); err != nil {
		t.Fatalf("without a syncer: %v", err)
	}
}
