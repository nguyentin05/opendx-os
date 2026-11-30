# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 DX-OS Open-Core Contributors

"""Offline parser quality: Vietnamese OCR, TableFormer structure and bounded errors."""

import re
import socket
import urllib.request
from functools import cache
from types import SimpleNamespace

import pytest
from pdf_fixtures import scanned_table_pdf

from dxos_ai.config import settings
from dxos_ai.knowledge import parser
from dxos_ai.knowledge.parser import parse_document
from dxos_ai.knowledge.sources import VerifiedSource

EQUIPMENT_HEADER = ["Máy móc", "Điện áp", "Nhiệt độ"]
EQUIPMENT_ROWS = [
    ["Máy nén khí", "220V", "45 °C"],
    ["Bơm nước", "380 V", "60 °C"],
]
EQUIPMENT_CAPTION = "Bảo trì thiết bị: máy nén khí và bơm nước."
READING_HEADER = ["Thông số\n(đơn vị)", "Giá trị\nđo được"]
READING_ROWS = [["Nhiệt độ dầu", "72 °C"], ["Áp suất khí", "8 bar"]]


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


def compact(value: str) -> str:
    return "".join(value.split())


def test_scanned_vietnamese_table_extracts_diacritics_and_units():
    chunks = parse_pdf(equipment_pdf()).chunks
    rows = table_cells(chunks)

    assert rows[0] == EQUIPMENT_HEADER
    assert [row[0] for row in rows[1:]] == ["Máy nén khí", "Bơm nước"]
    assert re.fullmatch(r"220[°º]?V", compact(rows[1][1]))
    assert re.fullmatch(r"45[°º]?C", compact(rows[1][2]))
    assert re.fullmatch(r"380[°º]?V", compact(rows[2][1]))
    assert re.fullmatch(r"60[°º]?C", compact(rows[2][2]))
    assert EQUIPMENT_CAPTION in " ".join(chunk.text for chunk in chunks)


def test_two_column_table_keeps_wrapped_header_units_and_row_association():
    rows = table_cells(parse_pdf(readings_pdf()).chunks)

    assert rows[0] == ["Thông số (đơn vị)", "Giá trị đo được"]
    assert [row[0] for row in rows[1:]] == ["Nhiệt độ dầu", "Áp suất khí"]
    assert re.fullmatch(r"72[°º]?C", compact(rows[1][1]))
    assert compact(rows[2][1]) == "8bar"


def test_table_chunks_carry_page_provenance():
    for data in (equipment_pdf(), readings_pdf()):
        chunks = parse_pdf(data).chunks
        assert chunks
        assert {chunk.pages for chunk in chunks} == {(1,)}


def test_missing_layout_assets_are_rejected(monkeypatch, tmp_path):
    monkeypatch.setattr(settings(), "ai_parser_artifacts", str(tmp_path))

    with pytest.raises(ValueError, match="PARSER_ASSETS_UNAVAILABLE"):
        parse_pdf(equipment_pdf())


def test_missing_table_structure_assets_are_rejected(monkeypatch, tmp_path):
    layout = tmp_path / "docling-project--docling-layout-heron"
    layout.mkdir()
    for name in ("model.safetensors", "config.json", "preprocessor_config.json"):
        (layout / name).write_text("{}")
    monkeypatch.setattr(settings(), "ai_parser_artifacts", str(tmp_path))

    with pytest.raises(ValueError, match="PARSER_ASSETS_UNAVAILABLE"):
        parse_pdf(equipment_pdf())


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
