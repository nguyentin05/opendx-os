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
"""Write one opendx-bench-v1 record (schema in docs/reference/performance.md).

usage: record.py --suite D --target "..." --status PASS|FAIL|NOT_RUN
                 [--results JSON] [--sampling JSON] [--invariants JSON] [--dataset sha256:...]
                 [--override TEXT]... [--note TEXT]... [--reason TEXT]

Subject (tag, commit, archive SHA-256, image IDs) and the environment digest
are filled in by lib/benchlib.py. A PASS without samples, or with a failed
invariant, is written as FAIL with the reason (benchlib.enforce).
"""
import argparse
import json
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent / "lib"))
import benchlib  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("--suite", required=True)
ap.add_argument("--target", required=True)
ap.add_argument("--status", required=True, choices=benchlib.STATUSES)
ap.add_argument("--results", type=json.loads, default={})
ap.add_argument("--sampling", type=json.loads, default={})
ap.add_argument("--invariants", type=json.loads, default=None)
ap.add_argument("--dataset", default="none")
ap.add_argument("--override", action="append", default=[])
ap.add_argument("--note", action="append", default=[])
ap.add_argument("--reason", default="")
a = ap.parse_args()
benchlib.write_record(benchlib.make_record(
    a.suite, a.target, status=a.status, results=a.results, sampling=a.sampling, invariants=a.invariants,
    dataset=a.dataset, overrides=a.override, notes=a.note, reason=a.reason))
