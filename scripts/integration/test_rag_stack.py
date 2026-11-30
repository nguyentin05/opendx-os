# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 DX-OS Open-Core Contributors
import os
import subprocess
import sys
import unittest
from pathlib import Path

SCRIPT = Path(__file__).with_name('rag_stack.py')


class RagStackTest(unittest.TestCase):
    def test_refuses_a_database_not_named_for_tests(self):
        env = {**os.environ, 'POSTGRES_DB': 'dxos_db'}
        result = subprocess.run([sys.executable, str(SCRIPT)], env=env, capture_output=True, text=True, timeout=30)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('NOT_RUN', result.stderr)


if __name__ == '__main__':
    unittest.main()
