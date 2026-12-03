# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 DX-OS Open-Core Contributors
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.
"""The benchmark record writer follows opendx-bench-v1 and never passes an empty measurement."""
import json
import pathlib
import sys
import tempfile
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent / "lib"))
import benchlib  # noqa: E402

SUBJECT = {"tag": "v0.0.0-test", "commit": "0" * 40, "archive_sha256": "a" * 64, "images": {}}
PASSING = {"server_errors": "PASS", "audit": "PASS", "outbox": "PASS", "effects_once": "PASS", "orphans": "PASS"}


def record(**kw):
    kw.setdefault("subj", SUBJECT)
    kw.setdefault("env_digest", "env:test")
    return benchlib.make_record("load", "unit test", **kw)


class RecordTests(unittest.TestCase):
    def test_every_required_field_is_written(self):
        with tempfile.TemporaryDirectory() as out:
            path = benchlib.write_record(record(results={"latency_ms": {"samples": 10, "p50": 1}}, status="PASS",
                                                invariants=PASSING, dataset="sha256:x"), out)
            rec = json.loads(path.read_text())
        for field in benchlib.REQUIRED:
            self.assertIn(field, rec)
        for field in ("tag", "commit", "archive_sha256", "images"):
            self.assertIn(field, rec["subject"])
        self.assertEqual(rec["schema"], "opendx-bench-v1")
        self.assertEqual(rec["status"], "PASS")
        self.assertEqual(benchlib.validate(rec), [])

    def test_zero_samples_never_pass(self):
        for results in ({}, {"latency_ms": {"samples": 0}}, {"runs": []}, {"requests": 0, "p95": 3}):
            rec = record(results=results, status="PASS", invariants=PASSING)
            self.assertNotEqual(rec["status"], "PASS", results)
            self.assertIn("no samples", rec["reason"])

    def test_missing_measurement_never_passes(self):
        rec = record(status="PASS", invariants=PASSING)
        self.assertEqual(rec["status"], "FAIL")
        hand_made = dict(record(results={"samples": 1}, status="PASS", invariants=PASSING), results={})
        self.assertIn("PASS without samples", benchlib.validate(hand_made))
        with tempfile.TemporaryDirectory() as out:
            rec = json.loads(benchlib.write_record(hand_made, out).read_text())
        self.assertEqual(rec["status"], "FAIL")

    def test_failed_invariant_is_fail(self):
        rec = record(results={"samples": 5}, status="PASS", invariants=dict(PASSING, audit="FAIL"))
        self.assertEqual(rec["status"], "FAIL")
        self.assertIn("audit", rec["reason"])

    def test_not_run_needs_a_reason(self):
        self.assertIn("NOT_RUN without reason", benchlib.validate(record(status="NOT_RUN")))
        self.assertEqual(benchlib.validate(record(status="NOT_RUN", reason="EKS not available")), [])

    def test_latency_summary(self):
        s = benchlib.latency_summary([float(i) for i in range(1, 101)])
        self.assertEqual((s["samples"], s["p50"], s["p95"], s["p99"], s["max"]), (100, 50.0, 95.0, 99.0, 100.0))
        self.assertEqual(benchlib.latency_summary([]), {"samples": 0})

    def test_dataset_digest_is_order_independent(self):
        self.assertEqual(benchlib.dataset_digest({"a": 1, "b": 2}, 7), benchlib.dataset_digest({"b": 2, "a": 1}, 7))
        self.assertNotEqual(benchlib.dataset_digest({"a": 1}, 7), benchlib.dataset_digest({"a": 1}, 8))


if __name__ == "__main__":
    unittest.main()
