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

The ``MAX_ESCAPED_BODY_CHARS`` budget below is what the parser splits against, so
``build_index_text`` never has to refuse parser output: the body always fits, and
the context lines fit or are dropped. Keeping the escape measurement here means
one definition of "serialized size" for both bound checks.
"""

from __future__ import annotations

import json
import re
import unicodedata
from functools import lru_cache
from typing import TYPE_CHECKING

if TYPE_CHECKING:  # The parser imports this module's bounds; keep the runtime dependency one-way.
    from dxos_ai.knowledge.parser import Chunk

INDEX_PROFILE = "contextual-v2-figures"
# 8 * 2800 + 20 characters of {"input": [...]} framing = 22420 < 24000.
MAX_INDEX_ITEM_CHARS = 2800
# Context is search-only, so it is bounded instead of the evidence body.
MAX_TITLE_CHARS = 300
MAX_SECTION_CHARS = 300
# Serialized room kept free for the index context lines (and the JSON quotes), so a
# parser body of at most this escaped size leaves the builder's guard unreachable:
# the minimal "Kind: Text" header occupies 16 serialized characters, far below slack.
CONTEXT_SLACK_CHARS = 300
MAX_ESCAPED_BODY_CHARS = MAX_INDEX_ITEM_CHARS - CONTEXT_SLACK_CHARS
KIND_LABELS = {"TEXT": "Text", "TABLE": "Table", "FIGURE": "Figure"}

_FOLD_D_STROKE = str.maketrans({"đ": "d", "Đ": "D"})
# Characters JSON writes escaped: the quote, the backslash, C0 controls, surrogates.
_ESCAPED_CHAR = re.compile('["\\\\\x00-\x1f\ud800-\udfff]')


def serialized_size(text: str) -> int:
    """Characters *text* occupies as one JSON string exactly as the provider receives it."""
    return len(json.dumps(text, ensure_ascii=False))


def escaped_size(text: str) -> int:
    """Characters *text* occupies inside a JSON string, without the two quotes."""
    return serialized_size(text) - 2


@lru_cache(maxsize=None)
def _escape_cost(char: str) -> int:
    return escaped_size(char)


def escaped_prefix_length(text: str, budget: int) -> int:
    """Longest prefix of *text* whose escaped form fits *budget* characters.

    Only characters JSON escapes cost more than one character, so the scan is
    proportional to the number of quoted/control characters, not to the text
    length. Every character costs at least one, so no prefix longer than *budget*
    can fit and only that leading region is scanned. Returned indices are
    exclusive: ``escaped_size(text[:n]) <= budget``.
    """
    extra = 0
    for match in _ESCAPED_CHAR.finditer(text[:budget]):
        if match.end() + extra + _escape_cost(match.group()) - 1 > budget:
            # The plain characters before this one still cost one each.
            return max(0, min(match.start(), budget - extra))
        extra += _escape_cost(match.group()) - 1
    return max(0, min(len(text), budget - extra))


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
