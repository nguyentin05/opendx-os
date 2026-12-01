#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 DX-OS Open-Core Contributors

"""Assemble the published site around the MkDocs build.

    mkdocs build --strict -d site/docs     # Vietnamese docs, English in docs/en/
    scripts/assemble-docs-site.py site

The landing page docs/index.html, the assets it uses (docs/assets/) and the
docs 404 page go to the site root. Every page built at site/docs/<path>/ also
gets a redirect page at site/<path>/, because the docs used to be published at
the site root: the old URLs /opendx-os/<path>/ and /opendx-os/en/<path>/ keep
working. Paths that moved inside the docs are then redirected by
mkdocs-redirects.
"""

from __future__ import annotations

import html
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"

REDIRECT = (
    '<!doctype html><html><head><meta charset="utf-8"><title>Redirecting...</title>'
    '<link rel="canonical" href="{url}"><meta name="robots" content="noindex">'
    '<script>var a=location.hash;location.replace("{url}"+a)</script>'
    '<meta http-equiv="refresh" content="0; url={url}"></head>'
    '<body><a href="{url}">Redirecting...</a></body></html>\n'
)


def write_redirects(site: Path) -> list[Path]:
    """Write site/<path>/index.html -> docs/<path>/ for each built docs page."""
    docs = site / "docs"
    written = []
    for page in sorted(docs.rglob("index.html")):
        rel = page.parent.relative_to(docs)
        if rel == Path("."):
            continue  # the docs home; the site root is the landing page
        stub = site / rel / "index.html"
        if stub.exists():
            continue  # never overwrite a real file at the root
        # Relative, so the redirect also works under a local preview's base path.
        url = html.escape("../" * len(rel.parts) + f"docs/{rel.as_posix()}/", quote=True)
        stub.parent.mkdir(parents=True, exist_ok=True)
        stub.write_text(REDIRECT.format(url=url), encoding="utf-8")
        written.append(stub)
    return written


def assemble(site: Path) -> list[Path]:
    if not (site / "docs" / "index.html").is_file():
        raise SystemExit(f"{site}/docs/index.html is missing; run mkdocs build -d {site}/docs first")
    shutil.copy2(DOCS / "index.html", site / "index.html")
    if (site / "docs" / "404.html").is_file():
        # GitHub Pages serves the root 404.html; its links are absolute.
        shutil.copy2(site / "docs" / "404.html", site / "404.html")
    shutil.copytree(DOCS / "assets", site / "assets", dirs_exist_ok=True)
    return write_redirects(site)


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("usage: scripts/assemble-docs-site.py SITE_DIR")
    stubs = assemble(Path(sys.argv[1]))
    print(f"landing page copied, {len(stubs)} redirect pages written")
