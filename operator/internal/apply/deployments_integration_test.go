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
	"errors"
	"io"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"

	"github.com/opendx-os/opendx-os/operator/internal/manifest"
	"github.com/opendx-os/opendx-os/operator/internal/planner"
	"github.com/opendx-os/opendx-os/operator/internal/testutil"
)

const openAttempts = `SELECT id::text FROM core.app_deployments WHERE app_id = 'procurement' AND (status = 'Applying' OR completed_at IS NULL)`

// A cancelled reconcile (controller shutdown) still closes its attempt as Failed.
func TestCancelledApplyClosesItsDeploymentAttempt(t *testing.T) {
	db := testutil.NewDatabase(t)
	ctx, cancel := context.WithCancel(context.Background())
	defer cancel()
	// Cancel while the attempt is open: during the Hasura snapshot export.
	hasura := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		_, _ = io.Copy(io.Discard, r.Body) // lets the server notice the client hang up
		cancel()
		<-r.Context().Done()
	}))
	defer hasura.Close()
	runner := NewRunner(db, Config{HasuraURL: hasura.URL}, hasura.Client())
	plan, err := planner.BuildPlan([]manifest.DXApplication{parseApp(t, "procurement")}, planner.ManagedState{})
	if err != nil {
		t.Fatal(err)
	}
	if err := runner.Run(ctx, plan, []string{"procurement"}); !errors.Is(err, context.Canceled) {
		t.Fatalf("Run = %v, want context.Canceled", err)
	}
	if got := textList(t, db, openAttempts); len(got) != 0 {
		t.Fatalf("open deployment attempts = %v, want none", got)
	}
	if got := textList(t, db, `SELECT status FROM core.app_deployments WHERE app_id = 'procurement'`); strings.Join(got, ",") != "Failed" {
		t.Fatalf("deployments = %v, want Failed", got)
	}
}

// An attempt left open by a killed controller is closed by the next attempt.
func TestNewAttemptClosesInterruptedDeploymentAttempts(t *testing.T) {
	db := testutil.NewDatabase(t)
	if _, err := db.Exec(`
		INSERT INTO core.apps (app_id, display_name, version, spec, status) VALUES ('procurement', 'Procurement', '0.3.0', '{}', 'Applying');
		INSERT INTO core.app_deployments (app_id, version, status) VALUES ('procurement', '0.3.0', 'Applying')`); err != nil {
		t.Fatal(err)
	}
	runner := NewRunner(db, Config{}, nil)
	plan, err := planner.BuildPlan([]manifest.DXApplication{parseApp(t, "procurement")}, planner.ManagedState{})
	if err != nil {
		t.Fatal(err)
	}
	if err := runner.Run(context.Background(), plan, []string{"procurement"}); err != nil {
		t.Fatal(err)
	}
	if got := textList(t, db, openAttempts); len(got) != 0 {
		t.Fatalf("open deployment attempts = %v, want none", got)
	}
	if got := textList(t, db, `SELECT status FROM core.app_deployments WHERE app_id = 'procurement'`); strings.Join(got, ",") != "Failed,Ready" {
		t.Fatalf("deployments = %v, want Failed,Ready", got)
	}
}
