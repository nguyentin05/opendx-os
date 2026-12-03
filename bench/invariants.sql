-- SPDX-License-Identifier: Apache-2.0
-- Copyright 2026 DX-OS Open-Core Contributors
--
-- Licensed under the Apache License, Version 2.0 (the "License");
-- you may not use this file except in compliance with the License.
-- You may obtain a copy of the License at
--
--     http://www.apache.org/licenses/LICENSE-2.0
--
-- Unless required by applicable law or agreed to in writing, software
-- distributed under the License is distributed on an "AS IS" BASIS,
-- WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
-- See the License for the specific language governing permissions and
-- limitations under the License.
-- Invariants after a load or fault run (docs/reference/performance.md, Invariants).
-- :marker is a condition on r (domain.procurement_requests) that selects the
-- records the run created, e.g. psql -v marker="r.vendor_name = 'L-r8-rep1'".
-- One row per check, "name|value". The 5xx count comes from the load
-- generator, not from SQL (bench/lib/invariants.py).
WITH run AS (SELECT r.* FROM domain.procurement_requests r WHERE :marker),
audit AS (
    SELECT r.id, r.version, (SELECT count(*) FROM core.audit_logs a
        WHERE a.entity_id = r.id AND a.action IN ('submit','approve','approve_budget','reject','cancel')) AS n
    FROM run r),
outbox AS (SELECT o.* FROM core.outbox_events o JOIN run r ON o.entity_id = r.id),
work AS (SELECT r.id, r.status, (SELECT count(*) FROM cap_work.work_items w WHERE w.source_id = r.id) AS n FROM run r)
SELECT 'records', count(*)::text FROM run
UNION ALL SELECT 'command_audits', coalesce(sum(n), 0)::text FROM audit
UNION ALL SELECT 'records_audit_mismatch', count(*) FILTER (WHERE n <> version - 1)::text FROM audit
UNION ALL SELECT 'events', count(*)::text FROM outbox
UNION ALL SELECT 'undelivered', count(*) FILTER (WHERE delivery_status <> 'delivered')::text FROM outbox
UNION ALL SELECT 'retried_deliveries', count(*) FILTER (WHERE attempt_count > 1)::text FROM outbox
UNION ALL SELECT 'redelivery_attempts', coalesce(sum(greatest(attempt_count - 1, 0)), 0)::text FROM outbox
UNION ALL SELECT 'events_with_last_error', count(*) FILTER (WHERE last_error IS NOT NULL)::text FROM outbox
UNION ALL SELECT 'missing_work_items', count(*) FILTER (WHERE n = 0 AND status IN ('SUBMITTED','BUDGET_REVIEW','APPROVED'))::text FROM work
UNION ALL SELECT 'duplicate_work_items', count(*) FILTER (WHERE n > 1)::text FROM work
UNION ALL SELECT 'orphan_work_items', (SELECT count(*) FROM cap_work.work_items w JOIN run r ON w.source_id = r.id
                                      WHERE w.board_column <> 'DONE' AND r.status <> 'SUBMITTED')::text
UNION ALL SELECT 'duplicate_workflow_steps', (SELECT count(*) FROM (SELECT p.event_id, p.step_name FROM cap_process.processed_workflow_steps p
                                      JOIN outbox o ON o.id = p.event_id WHERE p.outcome = 'success'
                                      GROUP BY 1, 2 HAVING count(*) > 1) d)::text;
