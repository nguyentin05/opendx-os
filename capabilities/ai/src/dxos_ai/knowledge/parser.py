# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 DX-OS Open-Core Contributors

import logging
import re
from dataclasses import dataclass
from functools import lru_cache
from io import BytesIO
from pathlib import Path
from typing import Literal

from dxos_ai.config import settings
from dxos_ai.knowledge.indexing import MAX_ESCAPED_BODY_CHARS, escaped_prefix_length, escaped_size
from dxos_ai.knowledge.sources import MAX_BYTES, VerifiedSource

MAX_CHUNKS = 512
# Bounded structure-aware chunking. The token figures come from a conservative
# offline estimate (``count_tokens``); no tokenizer is loaded or downloaded. The
# character caps are the binding bound: they keep every chunk and its index
# representation inside the embedding batch budget (see ``knowledge.indexing``).
CHARS_PER_TOKEN = 3
TARGET_CHUNK_TOKENS = 400
MAX_TOKENS = 768
CHUNK_HEADROOM_TOKENS = 168
OVERLAP_TOKENS = 48
# Optional visual indexing is bounded: at most four figures, each a small PNG.
MAX_FIGURES = 4
MAX_FIGURE_BYTES = 1_000_000
FIGURE_MAX_DIMENSION = 512
MAX_CHUNK_TOKENS = MAX_TOKENS - CHUNK_HEADROOM_TOKENS
TARGET_CHUNK_CHARS = TARGET_CHUNK_TOKENS * CHARS_PER_TOKEN
MAX_CHUNK_CHARS = MAX_CHUNK_TOKENS * CHARS_PER_TOKEN
OVERLAP_CHARS = OVERLAP_TOKENS * CHARS_PER_TOKEN
# ``MAX_CHUNK_CHARS`` bounds raw characters and is the normal-case fast path.
# Escape-heavy text needs up to twice as many serialized characters, so every
# piece is additionally bounded by its JSON-escaped length. With that bound,
# ``knowledge.indexing.build_index_text`` can never refuse parser output.
MAX_CHUNK_ESCAPED_CHARS = MAX_ESCAPED_BODY_CHARS
# Pinned offline parsing assets. Docling resolves them under artifacts_path by repository folder.
LAYOUT_ASSETS = ("docling-project--docling-layout-heron", (
    "model.safetensors", "config.json", "preprocessor_config.json",
))
TABLE_ASSETS = ("docling-project--docling-models/model_artifacts/tableformer/accurate", (
    "tm_config.json", "tableformer_accurate.safetensors",
))


@dataclass(frozen=True)
class Chunk:
    text: str
    section_path: tuple[str, ...]
    element_ids: tuple[str, ...]
    pages: tuple[int, ...]
    kind: Literal["TEXT", "TABLE", "FIGURE"] = "TEXT"


@dataclass(frozen=True)
class Figure:
    element_id: str
    section_path: tuple[str, ...]
    pages: tuple[int, ...]
    image: bytes


@dataclass(frozen=True)
class ParsedDocument:
    chunks: list[Chunk]
    figures: list[Figure]


def count_tokens(text: str) -> int:
    """Conservative offline token estimate: one token per ``CHARS_PER_TOKEN`` chars."""
    return -(-len(text) // CHARS_PER_TOKEN)


_SENTENCE_BREAK = re.compile(r"(?<=[.!?…;:])\s+|\n+")
_WHITESPACE = re.compile(r"\s+")


def _sentence_cut(window: str) -> int:
    """Index of the last sentence boundary at or after the middle of *window*, else 0."""
    cut = 0
    for match in _SENTENCE_BREAK.finditer(window):
        if match.start() > 0:
            cut = match.start()
    return cut if cut * 2 >= len(window) else 0


def _word_cut(window: str) -> int:
    """Index of the last word boundary in the second half of *window*, else 0."""
    cut = max(
        (match.start() for match in _WHITESPACE.finditer(window) if match.start() > 0),
        default=0,
    )
    return cut if cut * 2 >= len(window) else 0


def _overlap_tail(text: str, limit: int) -> str:
    """Trailing words of *text* up to *limit* characters, aligned to a word start."""
    tail = text[-limit:]
    space = tail.find(" ")
    return tail[space + 1:].strip() if space >= 0 else ""


def _window(rest: str, char_limit: int) -> int:
    """Largest raw window of *rest* inside both the character and escaped bounds."""
    return max(1, min(char_limit, escaped_prefix_length(rest, MAX_CHUNK_ESCAPED_CHARS)))


def split_text(
    text: str, *, char_limit: int = MAX_CHUNK_CHARS, overlap: int = OVERLAP_CHARS,
) -> list[str]:
    """Split text at sentence, then word boundaries; no source content is dropped.

    Every piece is bounded twice: by *char_limit* raw characters (the normal-case
    fast path) and by its JSON-escaped length, so an escape-heavy body is split
    instead of overflowing the serialized index-item budget. Overlap is carried
    only where a sentence has to be broken mid-way, so a paragraph split at a
    sentence boundary never repeats itself.
    """
    pieces: list[str] = []
    rest = text.strip()
    while rest:
        limit = _window(rest, char_limit)
        if len(rest) <= limit:
            pieces.append(rest)
            break
        window = rest[:limit]
        cut = _sentence_cut(window)
        whole_sentence = bool(cut)
        if not cut:
            cut = _word_cut(window)
        if not cut:
            cut = limit
        pieces.append(rest[:cut].strip())
        carry = "" if whole_sentence else _overlap_tail(rest[:cut], overlap)
        rest = f"{carry} {rest[cut:]}".strip() if carry else rest[cut:].strip()
    return [piece for piece in pieces if piece]


_TABLE_RULE_CHARS = frozenset("|-: ")


def _is_table_rule(line: str) -> bool:
    stripped = line.strip()
    return (
        bool(stripped) and set(stripped) <= _TABLE_RULE_CHARS
        and "-" in stripped and "|" in stripped
    )


def split_table(markdown: str, *, char_limit: int = MAX_CHUNK_CHARS) -> list[str]:
    """Split a Markdown table at row boundaries, repeating the header on every piece.

    Cells of one row stay together: a row is the indivisible unit, so a single
    pathological row can exceed *char_limit* rather than lose its association.
    A piece whose JSON-escaped length would not fit the index-item budget is the
    one exception: it is split further at text boundaries, because that is the only
    way to keep the source content and the serialized bound at once.
    """
    lines = [line for line in markdown.splitlines() if line.strip()]
    if len(lines) < 3 or not _is_table_rule(lines[1]):
        return split_text(markdown, char_limit=char_limit)
    prefix = f"{lines[0]}\n{lines[1]}"
    pieces: list[str] = []
    current = prefix
    for row in lines[2:]:
        candidate = f"{current}\n{row}"
        if current != prefix and len(candidate) > char_limit:
            pieces.append(current)
            current = f"{prefix}\n{row}"
        else:
            current = candidate
    pieces.append(current)
    return [
        piece
        for oversized in pieces
        for piece in (
            split_text(oversized) if escaped_size(oversized) > MAX_CHUNK_ESCAPED_CHARS
            else [oversized]
        )
    ]


def _check_cap(chunks: list[Chunk]) -> None:
    if len(chunks) > MAX_CHUNKS:
        raise ValueError("PARSER_CHUNK_LIMIT")


def merge_paragraphs(
    paragraphs: list[tuple[str, str, tuple[int, ...]]], section_path: tuple[str, ...],
) -> list[Chunk]:
    """Merge short adjacent paragraphs of one section and split what is too long.

    ``paragraphs`` carries ``(body, element_id, pages)`` in source order. Only
    paragraphs of the same section reach this function, so unrelated sections are
    never merged. Merged chunks keep every contributing element id and page. A
    merged body is split instead of emitted when its JSON-escaped length would
    overflow the serialized index-item budget, so an escape-heavy group never
    reaches the index builder as an unrepresentable chunk.
    """
    chunks: list[Chunk] = []
    group: list[tuple[str, str, tuple[int, ...]]] = []
    length = 0

    def flush() -> None:
        nonlocal length
        if not group:
            return
        body = "\n\n".join(body for body, _, _ in group)
        element_ids = tuple(dict.fromkeys(element_id for _, element_id, _ in group))
        pages = tuple(sorted({page for _, _, pages in group for page in pages}))
        if escaped_size(body) > MAX_CHUNK_ESCAPED_CHARS:
            chunks.extend(
                Chunk(piece, section_path, element_ids, pages) for piece in split_text(body)
            )
        else:
            chunks.append(Chunk(body, section_path, element_ids, pages))
        group.clear()
        length = 0
        _check_cap(chunks)

    for body, element_id, pages in paragraphs:
        if len(body) > MAX_CHUNK_CHARS:
            flush()
            chunks.extend(
                Chunk(piece, section_path, (element_id,), pages)
                for piece in split_text(body)
            )
            _check_cap(chunks)
            continue
        # Two characters of "\n\n" separate merged paragraphs.
        if group and length + 2 + len(body) > TARGET_CHUNK_CHARS:
            flush()
        length = length + 2 + len(body) if group else len(body)
        group.append((body, element_id, pages))
    flush()
    return chunks


@lru_cache(maxsize=2)
def converter(pictures: bool):
    from docling.datamodel.backend_options import MarkdownBackendOptions
    from docling.datamodel.base_models import InputFormat
    from docling.datamodel.pipeline_options import PdfPipelineOptions, TesseractCliOcrOptions
    from docling.document_converter import DocumentConverter, MarkdownFormatOption, PdfFormatOption

    logging.getLogger("docling").setLevel(logging.CRITICAL + 1)
    return DocumentConverter(
        allowed_formats=[InputFormat.PDF, InputFormat.MD],
        format_options={
            InputFormat.PDF: PdfFormatOption(pipeline_options=PdfPipelineOptions(
                artifacts_path=Path(settings().ai_parser_artifacts),
                enable_remote_services=False,
                allow_external_plugins=False,
                do_table_structure=True,
                do_ocr=True,
                ocr_options=TesseractCliOcrOptions(lang=["eng", "vie"]),
                document_timeout=settings().ai_parse_timeout_seconds,
                generate_picture_images=pictures,
            )),
            InputFormat.MD: MarkdownFormatOption(backend_options=MarkdownBackendOptions(
                fetch_images=False,
            )),
        },
    )


def require_assets() -> None:
    """Fail explicitly instead of letting Docling download or skip table models."""
    artifacts = Path(settings().ai_parser_artifacts)
    for folder, names in (LAYOUT_ASSETS, TABLE_ASSETS):
        if not all((artifacts / folder / name).is_file() for name in names):
            raise ValueError("PARSER_ASSETS_UNAVAILABLE")


def parse_document(source: VerifiedSource, *, pictures: bool = False) -> ParsedDocument:
    from docling.datamodel.base_models import ConversionStatus, FailureCategory
    from docling.datamodel.document import DocumentStream
    from docling_core.types.doc import PictureItem, SectionHeaderItem, TableItem, TextItem

    if source.media_type == "application/pdf":
        require_assets()
    extension = "pdf" if source.media_type == "application/pdf" else "md"
    stream = DocumentStream(name=f"source.{extension}", stream=BytesIO(source.data))
    result = converter(pictures).convert(stream, max_num_pages=100, max_file_size=MAX_BYTES)
    if result.status != ConversionStatus.SUCCESS:
        if any(error.category == FailureCategory.TIMEOUT for error in result.errors):
            raise ValueError("PARSER_TIMEOUT")
        raise ValueError("PARSER_INCOMPLETE")

    document = result.document
    sections: list[str] = []
    chunks: list[Chunk] = []
    paragraphs: list[tuple[str, str, tuple[int, ...]]] = []
    paragraph_section: tuple[str, ...] = ()
    figures: list[Figure] = []

    def flush() -> None:
        nonlocal paragraphs
        chunks.extend(merge_paragraphs(paragraphs, paragraph_section))
        paragraphs = []
        _check_cap(chunks)

    for item, _ in document.iterate_items():
        if isinstance(item, SectionHeaderItem):
            sections = sections[:max(0, item.level - 1)] + [item.text[:200]]
        if (
            pictures and len(figures) < MAX_FIGURES
            and isinstance(item, PictureItem)
        ):
            bitmap = item.get_image(document)
            if bitmap is not None:
                bitmap.thumbnail((FIGURE_MAX_DIMENSION, FIGURE_MAX_DIMENSION))
                output = BytesIO()
                bitmap.convert("RGB").save(output, format="PNG")
                image = output.getvalue()
                if len(image) <= MAX_FIGURE_BYTES:
                    pages = tuple(sorted({prov.page_no for prov in item.prov}))
                    figures.append(Figure(
                        item.self_ref, tuple(sections), pages, image,
                    ))
        if isinstance(item, TextItem):
            body, kind = item.text.strip(), "TEXT"
        elif isinstance(item, TableItem):
            body, kind = item.export_to_markdown(doc=document).strip(), "TABLE"
        else:
            continue
        if not body:
            continue
        pages = tuple(sorted({prov.page_no for prov in item.prov}))
        if kind == "TABLE":
            # Table chunks are emitted in place so list order is never reordered.
            flush()
            chunks.extend(
                Chunk(piece, tuple(sections), (item.self_ref,), pages, "TABLE")
                for piece in split_table(body)
            )
            _check_cap(chunks)
            continue
        if tuple(sections) != paragraph_section:
            flush()
            paragraph_section = tuple(sections)
        paragraphs.append((body, item.self_ref, pages))
    flush()
    if not chunks and not figures:
        raise ValueError("PARSER_NO_TEXT")
    return ParsedDocument(chunks, figures)
