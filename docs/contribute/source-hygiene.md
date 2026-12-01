---
title: Source hygiene
description: SPDX headers, line endings, and required repository metadata.
diataxis: how-to
status: active
last_reviewed: 2026-11-30
---

# Licensing and source hygiene

Follow these rules when you create or edit source files, change distribution
metadata, or prepare a release. The project's own code uses the Apache-2.0
license.

"50/50" is the PoF goal. A score requires the official rules, the applicable
version, and matching evidence; the existence of a checklist doesn't establish
one.

## Headers by format

| Self-written file type | Rule |
| --- | --- |
| `.go`, `.ts`, `.tsx` | `// SPDX-License-Identifier: Apache-2.0` comment and a copyright line at the top of the file; keep valid prologues and build directives |
| `.py`, `.sh` | Keep the shebang on line 1 if present; keep a valid encoding declaration; place the `# SPDX-License-Identifier: Apache-2.0` comment and copyright immediately after the prologue |
| `.sql` | Use `--` comments for SPDX and copyright |
| `.yaml`, `.yml`, `Makefile`, `Dockerfile` | Use `#` comments for SPDX and copyright |
| JSON, lockfiles, Markdown, `SKILL.md`, binaries, and images | Don't insert an inline header; keep the format valid for its parser, and record the license scope and attribution in the appropriate distribution metadata |

The copyright line for self-written code is
`Copyright 2026 DX-OS Open-Core Contributors`. The full license text lives in
`LICENSE`; don't copy it into every file. Generated and third-party files keep
the metadata from their source or generator; don't relicense them under the
project's copyright. `SKILL.md` keeps its YAML front matter at the top of the
file.

## Automated checks

`make check-hygiene` runs `scripts/check_hygiene.py` with the Python standard
library only. It verifies that:

- The required distribution metadata exists and isn't empty: `LICENSE`,
  `NOTICE`, `COPYRIGHT.txt`, `README.md`, `CHANGELOG.md`, `CONTRIBUTING.md`,
  `CODE_OF_CONDUCT.md`, and `SECURITY.md`.
- The self-written source formats listed above carry the SPDX header and
  copyright line.
- Text files use UTF-8 and LF line endings.

The check doesn't inspect editor or ignore settings, dependency licenses, or
architecture boundaries. Dependency attribution stays part of release review,
and `make check-architecture` covers Tier boundaries.

## Hygiene and artifacts

Text files use UTF-8 and LF. Don't change the line endings of binaries. Restore
dependencies from their manifests and lockfiles; don't commit `node_modules/`,
`vendor/`, or `.venv/`, and don't copy library code into the project source.

[Releasing](releasing.md) defines the artifact contents, the SBOM, archive
exclusions, and installation evidence. When no official PoF rules are available,
report only the project requirements you actually checked; no checklist
guarantees a score.
