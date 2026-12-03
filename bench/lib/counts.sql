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
-- Row counts of the platform tables (from the 2026-11-30 regression, counts.sql).
SELECT 'users='||count(*) FROM core.users UNION ALL
SELECT 'user_roles='||count(*) FROM core.user_roles UNION ALL
SELECT 'apps='||string_agg(app_id||':'||status, ',' ORDER BY app_id) FROM core.apps UNION ALL
SELECT 'files='||count(*) FROM core.files UNION ALL
SELECT 'audit='||count(*) FROM core.audit_logs UNION ALL
SELECT 'proc_requests='||count(*)||' versions_sum='||sum(version) FROM domain.procurement_requests UNION ALL
SELECT 'work_items='||count(*) FROM cap_work.work_items UNION ALL
SELECT 'outbox='||count(*) FROM core.outbox_events;
