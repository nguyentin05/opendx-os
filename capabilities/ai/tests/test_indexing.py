# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 DX-OS Open-Core Contributors

"""Structure-aware chunking and the deterministic index representation.

Everything here is offline and pure: no parser assets, no model, no network.
The index representation is search-only; ``Chunk.text`` stays the evidence body.
"""

import socket
import unicodedata
import urllib.request

import pytest

from dxos_ai.knowledge import indexing, parser
from dxos_ai.knowledge.parser import Chunk
from dxos_ai.models.gateway import payload_size
from dxos_ai.models.registry import ModelInput

DEFAULT_INPUT_CHARS = 24000
BATCH_SIZE = 8
# Brackets, the "input" key and seven separators around eight quoted items.
BATCH_FRAMING = 20


def evidence(text: str, *, section=(), pages=(1,), kind="TEXT", element_id="#/texts/1"):
    return Chunk(text, section, (element_id,), pages, kind)


def line_cells(line: str) -> list[str]:
    return [cell.strip() for cell in line.strip().strip("|").split("|")]


def test_index_text_carries_title_and_sections_but_never_leaks_into_evidence():
    chunk = evidence("Inspect the safety valve.", section=("Maintenance", "Safety"), pages=(2,))

    text = indexing.build_index_text("Maintenance Handbook", chunk)

    assert "Maintenance Handbook" in text
    assert "Maintenance > Safety" in text
    assert "Inspect the safety valve." in text
    # The evidence body is what retrieval returns and cites; context is search-only.
    assert "Maintenance Handbook" not in chunk.text
    assert "Maintenance" not in chunk.text
    assert indexing.build_lexical_fields("Maintenance Handbook", chunk) == (
        "Maintenance Handbook", "Maintenance > Safety", "Inspect the safety valve.",
    )


def test_existing_positional_chunk_constructors_still_work():
    chunk = Chunk("Plain body.", ("Safety",), ("#/texts/1",), (1,))

    assert chunk.kind == "TEXT"
    assert (chunk.text, chunk.section_path, chunk.element_ids, chunk.pages) == (
        "Plain body.", ("Safety",), ("#/texts/1",), (1,),
    )


def test_index_text_is_deterministic_and_profile_is_internal():
    chunk = evidence("Pressure holds at 8 bar.", section=("Safety",))

    assert indexing.build_index_text("Handbook", chunk) == indexing.build_index_text(
        "Handbook", chunk,
    )
    assert indexing.INDEX_PROFILE == "contextual-v2-figures"


def test_index_text_labels_the_chunk_kind():
    table = Chunk(
        "| Item | Value |\n|---|---|\n| Pressure | 8 bar |", (), ("#/tables/0",), (1,), "TABLE",
    )

    assert "Table" in indexing.build_index_text("Handbook", table)
    assert "Table" not in indexing.build_index_text("Handbook", evidence("Plain text."))
    assert indexing.build_lexical_fields("Handbook", table)[2] == table.text


def test_normalize_lexical_folds_diacritics_and_is_idempotent():
    source = "Điện áp của máy nén khí: 220V"

    folded = indexing.normalize_lexical(source)

    assert folded == "Dien ap cua may nen khi: 220V"
    assert indexing.normalize_lexical(folded) == folded
    # Decomposed combining accents fold to the same form as the precomposed text.
    decomposed = unicodedata.normalize("NFD", source)
    assert decomposed != source
    assert indexing.normalize_lexical(decomposed) == folded
    assert indexing.normalize_lexical("Đ") == "D"
    assert indexing.normalize_lexical("đ") == "d"
    # Normalization is a search-time transform only; the source is untouched.
    assert source == "Điện áp của máy nén khí: 220V"


def test_short_paragraphs_merge_within_a_section_and_keep_provenance():
    paragraphs = [
        ("First inspection point.", "#/texts/1", (1,)),
        ("Second inspection point.", "#/texts/2", (1,)),
        ("Third inspection point.", "#/texts/3", (2,)),
    ]

    chunks = parser.merge_paragraphs(paragraphs, ("Safety",))

    assert len(chunks) == 1
    merged = chunks[0]
    assert merged.text.index("First") < merged.text.index("Second") < merged.text.index("Third")
    assert merged.section_path == ("Safety",)
    assert merged.element_ids == ("#/texts/1", "#/texts/2", "#/texts/3")
    assert merged.pages == (1, 2)
    assert merged.kind == "TEXT"


def test_paragraphs_of_unrelated_sections_are_never_merged():
    safety = parser.merge_paragraphs([("Valve is dry.", "#/1", (1,))], ("Safety",))
    records = parser.merge_paragraphs([("Log the date.", "#/2", (2,))], ("Records",))

    assert [chunk.text for chunk in safety + records] == ["Valve is dry.", "Log the date."]
    assert [chunk.section_path for chunk in safety + records] == [("Safety",), ("Records",)]
    assert [chunk.pages for chunk in safety + records] == [(1,), (2,)]


def test_long_paragraph_splits_on_sentence_boundaries_without_loss():
    sentences = [f"Inspection step {i} keeps the valve within tolerance." for i in range(120)]
    source = " ".join(sentences)
    assert len(source) > parser.MAX_CHUNK_CHARS

    pieces = parser.split_text(source)

    assert len(pieces) > 1
    assert all(len(piece) <= parser.MAX_CHUNK_CHARS for piece in pieces)
    assert all(parser.count_tokens(piece) <= parser.MAX_TOKENS for piece in pieces)
    assert all(piece.endswith(".") for piece in pieces)
    assert " ".join(" ".join(piece.split()) for piece in pieces) == source


def test_one_unbroken_run_is_split_at_the_character_bound_without_loss():
    source = "x" * (parser.MAX_CHUNK_CHARS * 2 + 7)

    pieces = parser.split_text(source)

    assert all(len(piece) <= parser.MAX_CHUNK_CHARS for piece in pieces)
    assert "".join(pieces) == source


def test_long_table_repeats_the_header_and_keeps_row_cells_together():
    rows = [f"| Equipment {i:03d} | {i * 10} bar | {i} C |" for i in range(200)]
    header = "| Equipment | Pressure | Temperature |"
    rule = "|---|---|---|"

    pieces = parser.split_table("\n".join([header, rule, *rows]))

    assert len(pieces) > 1
    for piece in pieces:
        lines = piece.splitlines()
        assert lines[0] == header and lines[1] == rule
        assert all(len(line_cells(line)) == 3 for line in lines[2:])
        assert len(piece) <= parser.MAX_CHUNK_CHARS
    assert [line for piece in pieces for line in piece.splitlines()[2:]] == rows


def test_table_row_cell_association_survives_every_piece():
    rows = [f"| Asset {i:03d} | {i} bar |" for i in range(1, 151)]
    table = "\n".join(["| Asset | Pressure |", "|---|---|", *rows])

    pieces = parser.split_table(table)

    seen = {}
    for piece in pieces:
        for line in piece.splitlines()[2:]:
            asset, pressure = line_cells(line)
            seen[asset] = pressure
    assert seen == {f"Asset {i:03d}": f"{i} bar" for i in range(1, 151)}


def test_chunk_cap_is_enforced_explicitly():
    assert parser.MAX_CHUNKS == 512
    # Each paragraph is larger than the merge target and smaller than the hard cap,
    # so every one of them becomes exactly one chunk.
    paragraph = ("Step. " * 200)[:parser.MAX_CHUNK_CHARS - 100]

    def paragraphs(count: int) -> list[tuple[str, str, tuple[int, ...]]]:
        return [(f"{i} {paragraph}", f"#/texts/{i}", (1,)) for i in range(count)]

    assert len(parser.merge_paragraphs(paragraphs(parser.MAX_CHUNKS), ("Safety",))) == 512
    with pytest.raises(ValueError, match="PARSER_CHUNK_LIMIT"):
        parser.merge_paragraphs(paragraphs(parser.MAX_CHUNKS + 1), ("Safety",))


def test_eight_fully_escaped_items_fit_the_default_embedding_binding():
    assert ModelInput.model_fields["input_chars"].default == DEFAULT_INPUT_CHARS
    assert BATCH_SIZE * indexing.MAX_INDEX_ITEM_CHARS + BATCH_FRAMING <= DEFAULT_INPUT_CHARS
    # Worst realistic index body: every second character needs JSON escaping.
    body = '"' * (parser.MAX_CHUNK_CHARS // 2) + "a" * (parser.MAX_CHUNK_CHARS // 2)
    chunk = Chunk(body, ("S" * 200, "T" * 200), ("#/texts/1",), (1,))

    item = indexing.build_index_text("T" * 400, chunk)

    assert chunk.text in item
    assert indexing.serialized_size(item) <= indexing.MAX_INDEX_ITEM_CHARS
    assert payload_size({"input": [item] * BATCH_SIZE}) <= DEFAULT_INPUT_CHARS


def test_an_unrepresentable_body_fails_loudly_instead_of_truncating():
    # Defence in depth: this is a caller-supplied body, not parser output. The parser
    # bounds every piece by its escaped length, so it never reaches this guard.
    chunk = Chunk('"' * parser.MAX_CHUNK_CHARS, (), (), ())

    with pytest.raises(ValueError, match="INDEX_ITEM_TOO_LARGE"):
        indexing.build_index_text("Handbook", chunk)


def test_escape_heavy_paragraphs_are_split_not_truncated_and_stay_representable():
    # 1800 quotes serialize to ~3600 characters, twice the raw chunk cap.
    paragraph = '"' * parser.MAX_CHUNK_CHARS
    paragraphs = [(paragraph, f"#/texts/{i}", (1,)) for i in range(9)]

    chunks = parser.merge_paragraphs(paragraphs, ("Safety",))

    assert len(chunks) > len(paragraphs)
    assert "".join(chunk.text for chunk in chunks) == paragraph * len(paragraphs)
    assert all(
        indexing.escaped_size(chunk.text) <= parser.MAX_CHUNK_ESCAPED_CHARS for chunk in chunks
    )
    items = [indexing.build_index_text("Handbook", chunk) for chunk in chunks]
    assert all(indexing.serialized_size(item) <= indexing.MAX_INDEX_ITEM_CHARS for item in items)
    for start in range(len(items)):
        assert payload_size({"input": items[start:start + BATCH_SIZE]}) <= DEFAULT_INPUT_CHARS
    assert all(chunk.section_path == ("Safety",) for chunk in chunks)
    assert {chunk.element_ids for chunk in chunks} == {
        (f"#/texts/{i}",) for i in range(len(paragraphs))
    }


def test_escape_heavy_table_row_is_split_rather_than_refused_by_the_builder():
    row = '| ' + '"' * parser.MAX_CHUNK_CHARS + ' |'
    table = "\n".join(["| Asset | Note |", "|---|---|", row])

    pieces = parser.split_table(table)

    assert sum(piece.count('"') for piece in pieces) == parser.MAX_CHUNK_CHARS
    assert all(
        indexing.escaped_size(piece) <= parser.MAX_CHUNK_ESCAPED_CHARS for piece in pieces
    )
    for piece in pieces:
        chunk = Chunk(piece, ("Safety",), ("#/tables/0",), (1,), "TABLE")
        item = indexing.build_index_text("Handbook", chunk)
        assert indexing.serialized_size(item) <= indexing.MAX_INDEX_ITEM_CHARS


def test_chunking_is_offline_and_never_downloads_a_tokenizer(monkeypatch):
    def refuse(*args, **kwargs):
        raise AssertionError("chunking must not open a network connection")

    monkeypatch.setattr(socket.socket, "connect", refuse)
    monkeypatch.setattr("socket.create_connection", refuse)
    monkeypatch.setattr(urllib.request, "urlopen", refuse)
    source = " ".join(f"Step {i} checks the pressure reading." for i in range(200))

    pieces = parser.split_text(source)

    assert len(pieces) > 1
    # The estimate is conservative: never fewer tokens than one per four characters.
    assert parser.count_tokens("abcd" * 300) >= 300
    assert all(parser.count_tokens(piece) <= parser.MAX_TOKENS for piece in pieces)
