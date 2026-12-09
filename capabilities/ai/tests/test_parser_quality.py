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
    "test_parser_timeout_has_its_own_code",
    "test_markdown_does_not_fetch_remote_images",
    "test_parser_collects_bounded_independent_figures",
    "test_short_paragraphs_merge_only_within_their_section",
    "test_list_items_keep_their_source_order",
    "test_long_markdown_paragraph_is_split_on_sentence_boundaries",
    "test_long_markdown_table_repeats_header_and_preserves_rows",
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


def test_parser_collects_bounded_independent_figures(monkeypatch):
    from docling.datamodel.base_models import ConversionStatus
    from docling_core.types import doc as docling_doc
    from PIL import Image

    class Header:
        def __init__(self, text, level):
            self.text, self.level = text, level

    class Paragraph:
        def __init__(self, text, ref, page):
            self.text, self.self_ref = text, ref
            self.prov = [SimpleNamespace(page_no=page)]

    class Picture:
        def __init__(self, ref, page, color):
            self.self_ref, self.color = ref, color
            self.prov = [SimpleNamespace(page_no=page)]

        def get_image(self, document):
            return Image.new("RGB", (1200, 900), self.color)

    class Table:
        pass

    monkeypatch.setattr(docling_doc, "SectionHeaderItem", Header)
    monkeypatch.setattr(docling_doc, "TextItem", Paragraph)
    monkeypatch.setattr(docling_doc, "PictureItem", Picture)
    monkeypatch.setattr(docling_doc, "TableItem", Table)
    items = [
        (Header("Safety", 1), 0),
        (Paragraph("Inspect the valve.", "#/texts/1", 1), 0),
        *[(Picture(f"#/pictures/{index}", index + 1, (index * 10, 20, 30)), 0)
          for index in range(6)],
    ]
    document = SimpleNamespace(iterate_items=lambda: iter(items))
    monkeypatch.setattr(parser, "converter", lambda pictures: SimpleNamespace(
        convert=lambda *args, **kwargs: SimpleNamespace(
            status=ConversionStatus.SUCCESS, document=document,
        ),
    ))

    parsed = parse_document(
        VerifiedSource("notes.md", b"opaque", "text/markdown"), pictures=True,
    )

    assert len(parsed.figures) == parser.MAX_FIGURES == 4
    assert [figure.element_id for figure in parsed.figures] == [
        f"#/pictures/{index}" for index in range(4)
    ]
    assert [figure.pages for figure in parsed.figures] == [(1,), (2,), (3,), (4,)]
    assert {figure.section_path for figure in parsed.figures} == {("Safety",)}
    assert all(len(figure.image) <= parser.MAX_FIGURE_BYTES for figure in parsed.figures)
    assert [chunk.text for chunk in parsed.chunks] == ["Inspect the valve."]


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
        convert=lambda *args, **kwargs: SimpleNamespace(
            status=ConversionStatus.PARTIAL_SUCCESS, errors=[],
        ),
    ))
    markdown = VerifiedSource("notes.md", b"# Maintenance\n\nInspect the valve.\n", "text/markdown")

    with pytest.raises(ValueError, match="PARSER_INCOMPLETE"):
        parse_document(markdown)


def test_parser_timeout_has_its_own_code(monkeypatch):
    from docling.datamodel.base_models import ConversionStatus, FailureCategory

    monkeypatch.setattr(parser, "converter", lambda pictures: SimpleNamespace(
        convert=lambda *args, **kwargs: SimpleNamespace(
            status=ConversionStatus.PARTIAL_SUCCESS,
            errors=[SimpleNamespace(category=FailureCategory.TIMEOUT)],
        ),
    ))
    markdown = VerifiedSource("notes.md", b"# Maintenance\n\nInspect the valve.\n", "text/markdown")

    with pytest.raises(ValueError, match="PARSER_TIMEOUT"):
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


# Structure-aware chunking is exercised through Markdown sources: they run the real
# Docling document model without the PDF models, so these tests never need assets.
STRUCTURE_MARKDOWN = (
    b"# Maintenance Handbook\n\n"
    b"Intro paragraph one.\n\n"
    b"Short paragraph two.\n\n"
    b"## Safety\n\n"
    b"Inspect the valve before each shift.\n\n"
    b"The valve must be dry.\n\n"
    b"## Records\n\n"
    b"- Log the inspection date.\n"
    b"- Store the valve certificate.\n"
)


def markdown_chunks(data: bytes):
    return parse_document(VerifiedSource("notes.md", data, "text/markdown")).chunks


def test_short_paragraphs_merge_only_within_their_section():
    chunks = markdown_chunks(STRUCTURE_MARKDOWN)

    assert [chunk.section_path for chunk in chunks] == [(), ("Safety",), ("Records",)]
    safety = chunks[1]
    assert safety.text.index("Inspect the valve") < safety.text.index("The valve must be dry.")
    assert safety.kind == "TEXT"
    # Paragraphs of one section never merge into a neighbouring section's chunk.
    assert "Log the inspection date." not in safety.text
    assert "Inspect the valve" not in chunks[2].text


def test_list_items_keep_their_source_order():
    records = [
        chunk for chunk in markdown_chunks(STRUCTURE_MARKDOWN) if chunk.section_path == ("Records",)
    ]

    assert records
    text = "\n".join(chunk.text for chunk in records)
    assert text.index("Log the inspection date.") < text.index("Store the valve certificate.")


def test_long_markdown_paragraph_is_split_on_sentence_boundaries():
    sentences = [f"Check {i} keeps the valve seated on its seat." for i in range(200)]
    source = f"## Checks\n\n{' '.join(sentences)}\n".encode()

    chunks = [chunk for chunk in markdown_chunks(source) if chunk.section_path == ("Checks",)]

    assert len(chunks) > 1
    assert all(len(chunk.text) <= parser.MAX_CHUNK_CHARS for chunk in chunks)
    joined = " ".join(" ".join(chunk.text.split()) for chunk in chunks)
    cursor = 0
    for index in range(0, 200, 37):
        found = joined.find(f"Check {index} keeps the valve seated on its seat.", cursor)
        assert found >= cursor, f"sentence {index} was lost or reordered"
        cursor = found


def test_long_markdown_table_repeats_header_and_preserves_rows():
    rows = [f"| Asset {i:03d} | {i} bar |" for i in range(1, 121)]
    source = (
        "# Readings\n\n| Asset | Pressure |\n|---|---|\n" + "\n".join(rows) + "\n"
    ).encode()

    tables = [chunk for chunk in markdown_chunks(source) if chunk.kind == "TABLE"]

    assert len(tables) > 1
    for chunk in tables:
        assert chunk.text.lstrip().startswith("|")
        assert len(chunk.text) <= parser.MAX_CHUNK_CHARS
        lines = [line for line in chunk.text.splitlines() if line.strip()]
        assert [cell.strip() for cell in lines[0].strip("|").split("|")] == ["Asset", "Pressure"]
        assert all(len(line.strip().strip("|").split("|")) == 2 for line in lines[2:])
    pairs = {}
    for chunk in tables:
        for line in [line for line in chunk.text.splitlines() if line.strip()][2:]:
            asset, pressure = (cell.strip() for cell in line.strip("|").split("|"))
            pairs[asset] = pressure
    assert pairs == {f"Asset {i:03d}": f"{i} bar" for i in range(1, 121)}
