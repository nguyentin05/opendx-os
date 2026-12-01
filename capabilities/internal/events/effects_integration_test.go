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

package events

import (
	"context"
	"database/sql"
	"net/http"
	"net/http/httptest"
	"testing"

	"github.com/opendx-os/opendx-os/capabilities/internal/testutil"
)

// deliveredEvent records a command event of the sample application as
// delivered ago (an SQL interval) after attempts delivery attempts.
func deliveredEvent(t *testing.T, db *sql.DB, id, entity, command string, attempts int, ago string) {
	t.Helper()
	if _, err := db.Exec(`INSERT INTO core.outbox_events(id,app_id,event_type,entity_type,entity_id,entity_version,payload,delivery_status,attempt_count,delivered_at)
		VALUES($1::uuid,'procurement','command.committed','domain.procurement_requests',$2,2,
		jsonb_build_object('event_id',$1::text,'app_id','procurement','event_type','command.committed','payload',jsonb_build_object('command',$3::text)),
		'delivered',$4,now()-$5::interval)`, id, entity, command, attempts, ago); err != nil {
		t.Fatal(err)
	}
}

func eventState(t *testing.T, db *sql.DB, id string) (state, lastError string) {
	t.Helper()
	var note sql.NullString
	if err := db.QueryRow(`SELECT delivery_status, last_error FROM core.outbox_events WHERE id = $1`, id).Scan(&state, &note); err != nil {
		t.Fatal(err)
	}
	return state, note.String
}

// A delivered event whose declared effect never ran goes back to the outbox,
// one whose effect ran or is not due yet is left alone, and an event that has
// used its attempts is closed with a visible reason instead of retried forever.
func TestMissingWorkflowEffectsAreDeliveredAgain(t *testing.T) {
	p := testutil.NewPlatform(t)
	deployFlow(t, p.Admin)
	const (
		missing   = "10000000-0000-4000-8000-000000000001"
		done      = "10000000-0000-4000-8000-000000000002"
		exhausted = "10000000-0000-4000-8000-000000000003"
		recent    = "10000000-0000-4000-8000-000000000004"
		noEffect  = "10000000-0000-4000-8000-000000000005"
	)
	deliveredEvent(t, p.Admin, missing, "20000000-0000-4000-8000-000000000001", "submit", 1, "10 minutes")
	deliveredEvent(t, p.Admin, done, "20000000-0000-4000-8000-000000000002", "submit", 1, "10 minutes")
	deliveredEvent(t, p.Admin, exhausted, "20000000-0000-4000-8000-000000000003", "submit", maxDeliveries, "10 minutes")
	deliveredEvent(t, p.Admin, recent, "20000000-0000-4000-8000-000000000004", "submit", 1, "1 second")
	deliveredEvent(t, p.Admin, noEffect, "20000000-0000-4000-8000-000000000005", "edit", 1, "10 minutes")
	if _, err := p.Admin.Exec(`INSERT INTO cap_process.processed_workflow_steps(event_id,step_name,app_id,result,outcome)
		VALUES($1,'create_review','procurement','{}','success')`, done); err != nil {
		t.Fatal(err)
	}

	var sent []string
	engine := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		sent = append(sent, r.Header.Get("Idempotency-Key"))
		w.WriteHeader(200)
	}))
	defer engine.Close()
	publisher := newTestPublisher(t, p.Process, engine.Client(), engine.URL)
	ctx := context.Background()

	if err := publisher.RedeliverMissingEffects(ctx, 50); err != nil {
		t.Fatal(err)
	}
	for id, want := range map[string][2]string{
		missing:   {"pending", redelivering},
		done:      {"delivered", ""},
		exhausted: {"delivered", effectMissing},
		recent:    {"delivered", ""},
		noEffect:  {"delivered", ""},
	} {
		if state, note := eventState(t, p.Admin, id); state != want[0] || note != want[1] {
			t.Fatalf("event %s: %s %q, want %s %q", id, state, note, want[0], want[1])
		}
	}

	// The publisher sends the event to its flow again with the same id.
	if err := publisher.PublishPending(ctx, 10); err != nil {
		t.Fatal(err)
	}
	if len(sent) != 1 || sent[0] != missing {
		t.Fatalf("sent %v, want only %s", sent, missing)
	}
	if state, note := eventState(t, p.Admin, missing); state != "delivered" || note != "" {
		t.Fatalf("after delivery: %s %q", state, note)
	}

	// Once the effect ran, the event is not delivered again.
	if _, err := p.Admin.Exec(`UPDATE core.outbox_events SET delivered_at = now() - interval '10 minutes' WHERE id = $1`, missing); err != nil {
		t.Fatal(err)
	}
	if _, err := p.Admin.Exec(`INSERT INTO cap_process.processed_workflow_steps(event_id,step_name,app_id,result,outcome)
		VALUES($1,'create_review','procurement','{}','success')`, missing); err != nil {
		t.Fatal(err)
	}
	if err := publisher.RedeliverMissingEffects(ctx, 50); err != nil {
		t.Fatal(err)
	}
	if state, _ := eventState(t, p.Admin, missing); state != "delivered" {
		t.Fatalf("an event whose effect ran was put back: %s", state)
	}
}
