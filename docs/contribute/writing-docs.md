---
title: Writing docs
description: Diataxis page types, front matter, navigation, and docs checks.
diataxis: how-to
status: active
last_reviewed: 2026-11-30
---

# Writing docs

Documentation is part of the product. It is built with MkDocs Material from
`docs/`, checked in CI, and published from `main`.

## Choose a page type

Each page has one Diataxis type:

| Type | Use it for | Example |
| --- | --- | --- |
| `tutorial` | A guided first experience with a known end state | [Installation](../get-started/installation.md) |
| `how-to` | Steps to accomplish a specific task | [Requests](../tasks/use/requests.md) |
| `reference` | Required behavior, fields, routes, and contracts | [Manifest schema](../reference/manifest/schema.md) |
| `explanation` | Why the system is shaped this way | [Three tiers](../concepts/architecture/tiers.md) |

Don't mix types on one page. For another type, link to its canonical page
instead of copying it.

## Add front matter

Every published page starts with:

```yaml
---
title: Data contracts
description: One sentence that explains what the page covers.
diataxis: reference
status: active
last_reviewed: 2026-11-16
---
```

| Field | Allowed values |
| --- | --- |
| `diataxis` | `tutorial`, `how-to`, `reference`, `explanation` |
| `status` | `draft`, `proposed`, `active`, `deprecated`, `historical` |
| `last_reviewed` | `YYYY-MM-DD` |

`draft`, `proposed`, `deprecated`, and `historical` pages get a banner from
`docs/status_banner.py`. Don't claim more than the implementation supports.

## Add the page to navigation

Add every published page to `nav` in `mkdocs.yml`. A page that is not reachable
from navigation fails the docs test. The exception is an ADR: only the
foundation decisions appear in `nav`, and every ADR must be linked from
`adr/index.md` (listed in `not_in_nav` so the strict build stays quiet).
`docs/` holds published pages only: keep plans and raw evidence out of it, and
publish benchmark method and results in
[Performance](../reference/performance.md). In the Vietnamese
site, `extra.nav_vi` in `mkdocs.yml` translates navigation titles; add an entry
for each new title.

## Translate a page

The docs are bilingual. Vietnamese is the default language, served under
`/opendx-os/docs/`, and English is served under `/opendx-os/docs/en/`. English
pages are the source of truth. `docs/index.md` is the docs home.

- A translation sits next to its source as `page.vi.md` and keeps the same front
  matter, plus `source_reviewed`: the source's `last_reviewed` date at the time of
  translation. Links stay relative to the English file names.
- A page without a translation shows the English text with a short notice.
- When the source's `last_reviewed` is newer than `source_reviewed`, the
  translation shows a "may be outdated" notice linking to the English page.

`docs/i18n.py` implements this: `mkdocs.yml` builds the Vietnamese site, and
`mkdocs.en.yml` inherits it, excludes `*.vi.md`, and is built into `en/` after the
main build. Keep the two `exclude_docs` lists identical apart from `*.vi.md`.

## Use the site features

| Feature | How |
| --- | --- |
| Glossary tooltips | Add `*[TERM]: Meaning` to `docs/_snippets/abbreviations.md`; it is appended to every page |
| Code annotations | End a code line with `# (1)!` and add a numbered list right after the block |
| Linked tabs | `=== "Docker Compose"` blocks; choosing a tab switches every tab with the same label |
| Diagrams | Fenced ` ```mermaid ` blocks |
| Landing page | `docs/index.html` is a static, Vietnamese-only page at the site root (`/opendx-os/`), outside the MkDocs build; see [Publish the site](#publish-the-site) |

Social preview cards need the Cairo library. Without it, build with
`DOCS_SOCIAL=false`. The build also writes `llms.txt` for AI agents.

## Publish the site

`.github/workflows/docs.yml` builds the Vietnamese docs into `site/docs/` (the
English site lands in `site/docs/en/`), then runs
`scripts/assemble-docs-site.py site`. The script copies the landing page and
`docs/assets/` to the site root and writes a redirect page at `site/<path>/`
for every docs page, so URLs from before the docs moved under `/docs/` keep
working. Reproduce the published layout locally with the same two commands:

```bash
mkdocs build --strict -d site/docs
python3 scripts/assemble-docs-site.py site
python3 -m http.server -d site    # then open http://127.0.0.1:8000/
```

The local server serves the site at `/`, not `/opendx-os/`, so the logo link to
the landing page doesn't resolve there.

## Search

Search is [Algolia DocSearch](https://docsearch.algolia.com/). The Algolia crawler
indexes the published site weekly; results are filtered to the language being
read through the `lang` facet. `extra.algolia` in `mkdocs.yml` holds the
application ID, the search-only key, and the index name, and
`docs/overrides/main.html` mounts the search button. Without `extra.algolia` the
site has no search. A local preview searches the published index and links
results to the local host. `mkdocs serve` doesn't reload changes under
`docs/overrides/`; restart it.

## Write links

- Use relative links between pages, including the `.md` extension.
- Link to the canonical page, not a duplicate section.
- Repository files outside `docs/` are not part of the site; name them in code
  style instead of linking to them.
- After moving a page, add a redirect in `mkdocs.yml` and update references in
  `AGENTS.md`, the root `README.md`, and `contracts/`.

## Run the checks

```bash
python3 -m venv .venv-docs
. .venv-docs/bin/activate
pip install -r requirements-docs.txt
mkdocs serve      # http://127.0.0.1:8000/opendx-os/docs/ and /opendx-os/docs/en/
mkdocs build --strict
python3 -m unittest tests.test_docs -v
vale sync && vale docs   # prose lint, https://vale.sh
```

Set `DOCS_SKIP_EN=1` to build only the Vietnamese site while iterating.
`tests/test_docs.py` checks front matter, navigation, relative links, the
landing page links and the site assembly, translations, ADR coverage, and stale
data-model terms. See
[Verification](verification.md) for evidence statuses.
