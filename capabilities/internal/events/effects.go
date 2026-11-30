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
	"errors"

	"github.com/lib/pq"

	"github.com/opendx-os/opendx-os/capabilities/internal/registry"
	"github.com/opendx-os/opendx-os/capabilities/internal/telemetry"
)

// An engine that accepted an event has not necessarily run its effects: the
// execution can fail while cap-process is down, or stop for good when the
// engine itself is stopped. The event, the steps the manifest declares for it
// and cap_process.processed_workflow_steps tell whether an effect ran.
const (
	// effectGraceSeconds is how long after delivery an effect may still be
	// running, including the retries of the deployed flow.
	effectGraceSeconds = 300
	// maxDeliveries bounds the attempts to deliver one event, counting the
	// first delivery and its retries.
	maxDeliveries = 10
	// effectMissing is the last_error of a delivered event whose declared
	// effects did not run after maxDeliveries attempts.
	effectMissing = "workflow effect missing after the last delivery attempt"
	redelivering  = "workflow effect missing; delivering again"
)

// RedeliverMissingEffects finds up to limit delivered events that are older
// than the grace period and miss an effect their application declares for
// them, and puts each back in the outbox. Effects run at most once per event
// and step, so delivering an event again cannot repeat one. An event that has
// used its attempts is closed with effectMissing and logged as an error.
func (p *Publisher) RedeliverMissingEffects(ctx context.Context, limit int) error {
	if limit < 1 || limit > 1000 {
		return errors.New("invalid batch limit")
	}
	var apps, eventTypes, commands, steps []string
	rows, err := p.db.QueryContext(ctx, `SELECT app_id FROM core.apps WHERE status = 'Ready' ORDER BY app_id`)
	if err != nil {
		return err
	}
	var ids []string
	for rows.Next() {
		var id string
		if err := rows.Scan(&id); err != nil {
			_ = rows.Close()
			return err
		}
		ids = append(ids, id)
	}
	_ = rows.Close()
	if err := rows.Err(); err != nil {
		return err
	}
	store := registry.NewStore(p.db)
	for _, id := range ids {
		app, err := store.Load(ctx, id)
		if errors.Is(err, registry.ErrUnavailable) {
			continue
		}
		if err != nil {
			return err
		}
		for _, w := range app.Spec.Workflows {
			for _, eventType := range w.SubscribedEvents {
				for _, effect := range w.Effects {
					for _, command := range effect.WhenCommands {
						apps, eventTypes, commands, steps = append(apps, app.AppID), append(eventTypes, eventType), append(commands, command), append(steps, effect.StepName)
					}
				}
			}
		}
	}
	if len(apps) == 0 {
		return nil
	}

	// shortcut: scans the delivered events of the declared types on every
	// pass; add an index or a checked mark when the outbox grows large.
	rows, err = p.db.QueryContext(ctx, `
		SELECT o.id::text, o.attempt_count FROM core.outbox_events o
		 WHERE o.delivery_status = 'delivered' AND o.last_error IS NULL
		   AND o.delivered_at < now() - ($5 * interval '1 second')
		   AND EXISTS (
		       SELECT 1 FROM unnest($1::text[], $2::text[], $3::text[], $4::text[]) AS x(app_id, event_type, command, step_name)
		        WHERE x.app_id = o.app_id AND x.event_type = o.event_type AND x.command = o.payload->'payload'->>'command'
		          AND NOT EXISTS (SELECT 1 FROM cap_process.processed_workflow_steps s WHERE s.event_id = o.id AND s.step_name = x.step_name))
		 ORDER BY o.delivered_at LIMIT $6`,
		pq.Array(apps), pq.Array(eventTypes), pq.Array(commands), pq.Array(steps), effectGraceSeconds, limit)
	if err != nil {
		return err
	}
	type missing struct {
		id       string
		attempts int
	}
	var found []missing
	for rows.Next() {
		var m missing
		if err := rows.Scan(&m.id, &m.attempts); err != nil {
			_ = rows.Close()
			return err
		}
		found = append(found, m)
	}
	_ = rows.Close()
	if err := rows.Err(); err != nil {
		return err
	}

	log := telemetry.Logger(ctx)
	for _, m := range found {
		if m.attempts >= maxDeliveries {
			res, err := p.db.ExecContext(ctx, `UPDATE core.outbox_events SET last_error = $2 WHERE id = $1 AND delivery_status = 'delivered' AND last_error IS NULL`, m.id, effectMissing)
			if err != nil {
				return err
			}
			if n, _ := res.RowsAffected(); n == 1 {
				log.Error("workflow effect missing after the last delivery attempt", "event_id", m.id, "attempts", m.attempts)
			}
			continue
		}
		// The publisher clears last_error when it delivers the event again.
		res, err := p.db.ExecContext(ctx, `UPDATE core.outbox_events SET delivery_status = 'pending', delivered_at = NULL, next_attempt_at = now(), last_error = $2
			WHERE id = $1 AND delivery_status = 'delivered' AND last_error IS NULL`, m.id, redelivering)
		if err != nil {
			return err
		}
		if n, _ := res.RowsAffected(); n == 1 {
			log.Warn("workflow effect missing; delivering the event again", "event_id", m.id, "attempts", m.attempts)
		}
	}
	return nil
}
