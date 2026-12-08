# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 DX-OS Open-Core Contributors

"""The gateway's public error type.

Lives in its own module so validation helpers can raise it without importing the
gateway module (which imports those helpers).
"""


class ModelError(Exception):
    pass
