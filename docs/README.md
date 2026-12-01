# Documentation map

This file is for readers browsing the repository on GitHub. It is excluded from
the published site. The docs home is [`index.md`](index.md), published at
<https://nguyentin05.github.io/opendx-os/docs/> (English under `docs/en/`); the
Vietnamese landing page [`index.html`](index.html) is published at the site root.

## Published documentation

| Area | Purpose |
| --- | --- |
| [`get-started/`](get-started/index.md) | Install the stack and complete a first flow |
| [`concepts/`](concepts/index.md) | Architecture, building blocks, data, security, intelligence, and design |
| [`tutorials/`](tutorials/index.md) | Guided builds: a first application and application knowledge |
| [`tasks/`](tasks/index.md) | Task guides: requests, administration, UI integration, workflows, installation, and operations |
| [`reference/`](reference/index.md) | Contracts: runtime rules, configuration, manifest, data model, security, API, the `dxos-operator` command, RAG, performance, and glossary |
| [`adr/`](adr/index.md) | Architecture decisions and their status |
| [`contribute/`](contribute/index.md) | Verification, source hygiene, release process, and docs conventions |

## Repository-only files

`README.md`, the MkDocs hooks (`*.py`), `overrides/` and `_snippets/` are
excluded from the site by `exclude_docs` in `mkdocs.yml`. Vietnamese
translations of published pages live next to them as `page.vi.md`. Plans and
raw evidence do not belong in `docs/`.

## Local checks

```bash
python3 -m venv .venv-docs
. .venv-docs/bin/activate
pip install -r requirements-docs.txt
mkdocs serve                                  # Vietnamese and English docs
mkdocs build --strict -d site/docs            # both, as published
python3 scripts/assemble-docs-site.py site    # landing page and old-URL redirects
python3 -m unittest tests.test_docs -v
```
