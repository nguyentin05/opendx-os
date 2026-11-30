# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 DX-OS Open-Core Contributors

"""Offline parser quality: Vietnamese OCR, TableFormer structure and bounded errors.

The assertions that follow are deliberately tolerant of the Tesseract 5.3-5.5
range the CI image and the pinned image ship: every cell is asserted by value,
but the one header glyph cluster Tesseract renders differently across those
versions is matched with a narrow pattern instead of a pinned build.
"""

import re
import socket
import urllib.request
from functools import cache
from pathlib import Path
from types import SimpleNamespace

import pytest
from pdf_fixtures import FONT_CANDIDATES, scanned_table_pdf

from dxos_ai.config import settings
from dxos_ai.knowledge import parser
from dxos_ai.knowledge.parser import parse_document
from dxos_ai.knowledge.sources import VerifiedSource

EQUIPMENT_HEADER = ["Thiết bị", "Điện áp", "Nhiệt độ"]
EQUIPMENT_ROWS = [
    ["Máy nén khí", "220V", "45 °C"],
    ["Bơm nước", "380 V", "60 °C"],
]
EQUIPMENT_CAPTION = "Bảo trì thiết bị: máy nén khí và bơm nước."
READING_HEADER = ["Thông số\n(đơn vị)", "Giá trị\nđo được"]
READING_ROWS = [["Nhiệt độ dầu", "72 °C"], ["Áp suất khí", "8 bar"]]

# Tesseract 5.3 and 5.5 disagree on the diacritics of this leftmost header cell
# ("Thiết bị" vs "Thiét bi"), so it is matched with this narrow form. Do not
# widen it: the stable accented cells below stay exact.
UNSTABLE_EQUIPMENT_HEADER = r"Thi[ếé]t b[iị]"


def missing_quality_prerequisite() -> str | None:
    """Return an actionable skip reason, or ``None`` when real parsing can run."""
    artifacts = Path(settings().ai_parser_artifacts)
    for folder, names in (parser.LAYOUT_ASSETS, parser.TABLE_ASSETS):
        absent = [name for name in names if not (artifacts / folder / name).is_file()]
        if absent:
            return (
                f"requires the pinned Docling parser assets: {artifacts / folder / absent[0]} "
                "is missing; run scripts/test-ai.sh or point AI_PARSER_ARTIFACTS at the "
                "directory it provisions (layout + TableFormer accurate)"
            )
    if not any(Path(path).is_file() for path in FONT_CANDIDATES):
        return (
            "requires a Vietnamese-capable font to render the scanned fixtures: install "
            "fonts-noto-core (NotoSerif-Regular.ttf) or the equivalent Noto Serif package"
        )
    return None


QUALITY_PREREQUISITE = missing_quality_prerequisite()

# These never reach the rendered-page pipeline: the asset tests point the parser
# at an empty directory and the Markdown cases never load Docling's PDF models.
PREREQUISITE_FREE_TESTS = frozenset({
    "test_missing_layout_assets_are_rejected",
    "test_missing_table_structure_assets_are_rejected",
    "test_incomplete_conversion_is_rejected",
    "test_markdown_does_not_fetch_remote_images",
})


@pytest.fixture(autouse=True)
def quality_environment(request):
    """Module-level guard: skip - never pass - without the pinned assets or font."""
    if QUALITY_PREREQUISITE is None:
        return
    if request.function.__name__ in PREREQUISITE_FREE_TESTS:
        return
    pytest.skip(QUALITY_PREREQUISITE)


@cache
def equipment_pdf() -> bytes:
    return scanned_table_pdf(
        EQUIPMENT_HEADER, EQUIPMENT_ROWS,
        title="BẢO TRÌ THIẾT BỊ", caption=EQUIPMENT_CAPTION, font_size=38,
    )


@cache
def readings_pdf() -> bytes:
    return scanned_table_pdf(
        READING_HEADER, READING_ROWS, title="BẢNG THÔNG SỐ KỸ THUẬT", font_size=42,
    )


def parse_pdf(data: bytes):
    return parse_document(VerifiedSource("handbook.pdf", data, "application/pdf"))


def table_cells(chunks) -> list[list[str]]:
    """Return the first Markdown table as rows of whitespace-collapsed cells."""
    body = next((chunk.text for chunk in chunks if chunk.text.lstrip().startswith("|")), None)
    assert body is not None, [chunk.text[:200] for chunk in chunks]
    cells = [
        [" ".join(cell.split()) for cell in line.strip().strip("|").split("|")]
        for line in body.splitlines()
        if line.strip().startswith("|")
    ]
    return [row for row in cells if not all(re.fullmatch(r":?-{3,}:?", cell) for cell in row)]


def paragraph_chunks(chunks) -> list[str]:
    return [chunk.text for chunk in chunks if not chunk.text.lstrip().startswith("|")]


def compact(value: str) -> str:
    return "".join(value.split())


def test_scanned_vietnamese_table_extracts_diacritics_and_units():
    chunks = parse_pdf(equipment_pdf()).chunks
    rows = table_cells(chunks)

    assert len(rows) == len(EQUIPMENT_ROWS) + 1
    assert {len(row) for row in rows} == {len(EQUIPMENT_HEADER)}
    assert re.fullmatch(UNSTABLE_EQUIPMENT_HEADER, rows[0][0])
    assert rows[0][1] == "Điện áp"
    assert rows[0][2] == "Nhiệt độ"
    assert rows[1][0] == "Máy nén khí"
    assert compact(rows[1][1]) == "220V"
    assert re.fullmatch(r"45[°º]?C", compact(rows[1][2]))
    assert rows[2][0] == "Bơm nước"
    assert compact(rows[2][1]) == "380V"
    assert re.fullmatch(r"60[°º]?C", compact(rows[2][2]))

    # The table body is the table: the caption paragraph stays its own chunk and
    # carries none of the table's numeric cells.
    paragraphs = paragraph_chunks(chunks)
    assert paragraphs
    assert not any(re.search(r"\d", text) for text in paragraphs)
    assert {chunk.pages for chunk in chunks} == {(1,)}


def test_two_column_table_keeps_wrapped_header_units_and_row_association():
    rows = table_cells(parse_pdf(readings_pdf()).chunks)

    assert len(rows) == len(READING_ROWS) + 1
    assert {len(row) for row in rows} == {len(READING_HEADER)}
    assert rows[0][0] == "Thông số (đơn vị)"
    assert rows[0][1] == "Giá trị đo được"
    assert rows[1][0] == "Nhiệt độ dầu"
    assert re.fullmatch(r"72[°º]?C", compact(rows[1][1]))
    assert rows[2][0] == "Áp suất khí"
    assert compact(rows[2][1]) == "8bar"


def test_table_chunks_carry_page_provenance():
    for data in (equipment_pdf(), readings_pdf()):
        chunks = parse_pdf(data).chunks
        assert chunks
        assert any(chunk.text.lstrip().startswith("|") for chunk in chunks)
        assert {chunk.pages for chunk in chunks} == {(1,)}


def test_missing_layout_assets_are_rejected(monkeypatch, tmp_path):
    monkeypatch.setattr(settings(), "ai_parser_artifacts", str(tmp_path))

    with pytest.raises(ValueError, match="PARSER_ASSETS_UNAVAILABLE"):
        parse_pdf(b"%PDF-1.4")


def test_missing_table_structure_assets_are_rejected(monkeypatch, tmp_path):
    layout = tmp_path / "docling-project--docling-layout-heron"
    layout.mkdir()
    for name in ("model.safetensors", "config.json", "preprocessor_config.json"):
        (layout / name).write_text("{}")
    monkeypatch.setattr(settings(), "ai_parser_artifacts", str(tmp_path))

    with pytest.raises(ValueError, match="PARSER_ASSETS_UNAVAILABLE"):
        parse_pdf(b"%PDF-1.4")


def test_incomplete_conversion_is_rejected(monkeypatch):
    from docling.datamodel.base_models import ConversionStatus

    monkeypatch.setattr(parser, "converter", lambda pictures: SimpleNamespace(
        convert=lambda *args, **kwargs: SimpleNamespace(status=ConversionStatus.PARTIAL_SUCCESS),
    ))
    markdown = VerifiedSource("notes.md", b"# Maintenance\n\nInspect the valve.\n", "text/markdown")

    with pytest.raises(ValueError, match="PARSER_INCOMPLETE"):
        parse_document(markdown)


def test_markdown_does_not_fetch_remote_images(monkeypatch):
    def refuse(*args, **kwargs):
        raise AssertionError("markdown parsing must not open a network connection")

    monkeypatch.setattr(socket.socket, "connect", refuse)
    monkeypatch.setattr("socket.create_connection", refuse)
    monkeypatch.setattr(urllib.request, "urlopen", refuse)
    markdown = VerifiedSource(
        "notes.md",
        b"# Maintenance\n\nInspect the safety valve.\n\n"
        b"![diagram](https://example.invalid/diagram.png)\n",
        "text/markdown",
    )

    chunks = parse_document(markdown).chunks

    assert "Inspect the safety valve." in " ".join(chunk.text for chunk in chunks)
