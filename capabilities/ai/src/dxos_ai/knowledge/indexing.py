# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 DX-OS Open-Core Contributors

"""Deterministic search representation for parsed knowledge chunks.

``Chunk.text`` stays the evidence body: the text that is stored, retrieved and
cited. The index representation is what an embedding model sees. It combines the
document title, the section path and the chunk kind with the body for search
only, so context never leaks into evidence.

The representation is a pure function of ``(title, chunk)``; any change to how it
is built must bump ``INDEX_PROFILE``. The external manifest profile
(``standard-text-v1``) is not affected by this internal profile.

The item budget is enforced on the serialized JSON form, which is exactly what a
provider receives. Eight maximal items always fit the default 24000
``input_chars`` binding, including JSON escaping and full contextual metadata.
"""

import json
import unicodedata

from dxos_ai.knowledge.parser import Chunk

INDEX_PROFILE = "contextual-v2"
# 8 * 2800 + 20 characters of {"input": [...]} framing = 22420 < 24000.
MAX_INDEX_ITEM_CHARS = 2800
# Context is search-only, so it is bounded instead of the evidence body.
MAX_TITLE_CHARS = 300
MAX_SECTION_CHARS = 300
KIND_LABELS = {"TEXT": "Text", "TABLE": "Table", "FIGURE": "Figure"}

_FOLD_D_STROKE = str.maketrans({"đ": "d", "Đ": "D"})


def serialized_size(text: str) -> int:
    """Characters *text* occupies as one JSON string exactly as the provider receives it."""
    return len(json.dumps(text, ensure_ascii=False))


def _headings(chunk: Chunk) -> str:
    return " > ".join(part.strip() for part in chunk.section_path if part.strip())


def build_index_text(title: str, chunk: Chunk) -> str:
    """Return the deterministic search representation of one chunk.

    Context lines are dropped from the end of the undroppable list (section path,
    then title) if the serialized item would exceed ``MAX_INDEX_ITEM_CHARS``. The
    evidence body is never shortened: an unrepresentable body raises instead.
    """
    body = chunk.text
    kind = f"Kind: {KIND_LABELS[chunk.kind]}"
    name = title.strip()[:MAX_TITLE_CHARS]
    section = _headings(chunk)[:MAX_SECTION_CHARS]
    full = [line for line in (
        f"Document: {name}" if name else "",
        f"Section: {section}" if section else "",
        kind,
    ) if line]
    without_section = [line for line in full if not line.startswith("Section: ")]
    for header in (full, without_section, [kind]):
        head = "\n".join(header)
        text = f"{head}\n\n{body}" if body else head
        if serialized_size(text) <= MAX_INDEX_ITEM_CHARS:
            return text
    raise ValueError("INDEX_ITEM_TOO_LARGE")


def build_lexical_fields(title: str, chunk: Chunk) -> tuple[str, str, str]:
    """Return the original ``(title, headings, body)`` for exact lexical matching.

    Exact identifiers stay matchable through this branch; ``normalize_lexical`` is
    only ever applied to a copy for complementary folded matching.
    """
    return title, _headings(chunk), chunk.text


def normalize_lexical(text: str) -> str:
    """Fold combining accents and ``đ``/``Đ`` for folded matching; idempotent.

    Handles composed and decomposed input. This is a search-time transform only:
    stored evidence text is never rewritten.
    """
    decomposed = unicodedata.normalize("NFD", text)
    stripped = "".join(char for char in decomposed if not unicodedata.combining(char))
    return unicodedata.normalize("NFC", stripped.translate(_FOLD_D_STROKE))
