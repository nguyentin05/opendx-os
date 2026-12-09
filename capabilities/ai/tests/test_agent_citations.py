# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 DX-OS Open-Core Contributors

import json
from types import SimpleNamespace
from uuid import uuid4

import pytest

from dxos_ai.agent.context import Budget, RuntimeCapabilities
from dxos_ai.agent.conversations import _citation_payload
from dxos_ai.agent.graph import _final_answer, pack_for_generation
from dxos_ai.agent.memory import Context
from dxos_ai.agent.prompts import assistant_prompt, query_only_prompt
from dxos_ai.agent.tools import ToolItem, ToolObservation
from dxos_ai.knowledge.retrieval import Evidence
from dxos_ai.models.gateway import ChatResult


def markdown(text):
    return ChatResult(text, [], None, None)


def legacy(text, ids=None):
    payload = {"answer": text}
    if ids is not None:
        payload["citation_ids"] = ids
    return ChatResult(json.dumps(payload), [], None, None)


def evidence(text="Passage body", *, title="Safety", section=("Safety",), window=None, pages=(1,)):
    provenance = {
        "pages": pages, "element_ids": ["e1"],
        "section_path": section if window is None else window,
    }
    return Evidence(
        citation_id=uuid4(),
        document_id=uuid4(),
        version_id=uuid4(),
        title=title,
        text=text,
        provenance=provenance,
    )


def packed(*items):
    """Build the evidence map the packer returns: S-key plus legacy UUID key."""
    resolved = {}
    for index, item in enumerate(items, 1):
        resolved[f"S{index}"] = item
        resolved[str(item.citation_id)] = item
    return resolved


def canonical(number, item):
    return f"[{number}](#cite-{item.citation_id})"


def test_pure_markdown_answer_is_returned_unchanged():
    text = "# Inspection\n\n- Step **one**\n\n| A | B |\n| - | - |\n| 1 | 2 |\n\n```text\nOK\n```"
    turn = _final_answer(markdown(text))
    assert (turn.status, turn.answer, turn.citations) == ("ANSWERED", text, ())


def test_inline_link_supplies_a_citation_without_citation_ids():
    item = evidence()
    text = f"Inspect the valve ([Safety](#cite-{item.citation_id}))."
    turn = _final_answer(markdown(text), {str(item.citation_id): item})
    assert (turn.status, turn.answer, turn.citations) == (
        "ANSWERED", f"Inspect the valve ( {canonical(1, item)}).", (item,),
    )


def test_short_ref_is_rewritten_to_a_canonical_citation():
    item = evidence()
    turn = _final_answer(markdown("Inspect the valve [S1]."), packed(item))
    assert turn.answer == f"Inspect the valve {canonical(1, item)}."
    assert turn.citations == (item,)


@pytest.mark.parametrize("marker", [
    "[#cite-{id}]",
    "#cite-{id}",
    "[Safety](#cite-{id})",
    "(#cite-{id})",
])
def test_legacy_citation_forms_become_canonical(marker):
    item = evidence()
    text = f"Claim {marker.format(id=item.citation_id)}."
    turn = _final_answer(markdown(text), {str(item.citation_id): item})
    assert turn.answer == f"Claim {canonical(1, item)}."
    assert turn.citations == (item,)


def test_bracket_list_numbers_by_first_appearance():
    first, second = evidence(title="One"), evidence(title="Two")
    turn = _final_answer(markdown("List [S1, S2]."), packed(first, second))
    assert turn.answer == f"List {canonical(1, first)}{canonical(2, second)}."
    assert turn.citations == (first, second)


def test_adjacent_refs_number_by_first_appearance():
    first, second = evidence(title="One"), evidence(title="Two")
    turn = _final_answer(markdown("Claim [S2][S1]."), packed(first, second))
    assert turn.answer == f"Claim {canonical(1, second)}{canonical(2, first)}."
    assert turn.citations == (second, first)


def test_duplicate_refs_in_one_group_are_collapsed():
    item = evidence()
    turn = _final_answer(markdown("Claim [S1, S1]."), packed(item))
    assert turn.answer == f"Claim {canonical(1, item)}."
    assert turn.citations == (item,)


@pytest.mark.parametrize("marker", ["[**S1**]", "[*S1*]", "[__S1__]", "[_S1_]", "[**s1**]"])
def test_styled_short_ref_is_rewritten_to_a_canonical_citation(marker):
    item = evidence()
    turn = _final_answer(markdown(f"Inspect the valve {marker}."), packed(item))
    assert turn.answer == f"Inspect the valve {canonical(1, item)}."
    assert turn.citations == (item,)


def test_styled_bracket_list_is_rewritten():
    first, second = evidence(title="One"), evidence(title="Two")
    turn = _final_answer(markdown("List [**S1**, **S2**]."), packed(first, second))
    assert turn.answer == f"List {canonical(1, first)}{canonical(2, second)}."
    assert turn.citations == (first, second)


def test_styled_ref_in_a_table_cell_is_rewritten():
    item = evidence()
    text = (
        "| Thành phần | Vai trò |\n| --- | --- |\n"
        "| **Microservices** | Docker để dễ mở rộng[**S1**]. |"
    )
    turn = _final_answer(markdown(text), packed(item))
    assert turn.answer.endswith(f"Docker để dễ mở rộng {canonical(1, item)}. |")
    assert "S1" not in turn.answer
    assert turn.citations == (item,)


def test_unknown_styled_short_ref_is_removed():
    turn = _final_answer(markdown("Claim [**S9**]."), {})
    assert (turn.answer, turn.citations) == ("Claim.", ())


def test_unknown_short_ref_is_removed_with_its_space():
    turn = _final_answer(markdown("Claim [S9]."), {})
    assert (turn.answer, turn.citations) == ("Claim.", ())


def test_markers_inside_code_are_copied_verbatim_and_not_counted():
    first, second = evidence(title="One"), evidence(title="Two")
    text = "Inline `[S1]`.\n\n```text\n[S1]\n```\n\nClaim [S2]."
    turn = _final_answer(markdown(text), packed(first, second))
    assert "`[S1]`" in turn.answer
    assert "```text\n[S1]\n```" in turn.answer
    assert turn.answer.endswith(f"Claim {canonical(1, second)}.")
    assert turn.citations == (second,)


def test_heading_markers_are_removed_and_appended_last():
    body, heading = evidence(title="Body"), evidence(title="Heading")
    text = "# Section [S2]\n\nBody claim [S1]."
    turn = _final_answer(markdown(text), packed(body, heading))
    assert turn.answer == f"# Section\n\nBody claim {canonical(1, body)}."
    assert turn.citations == (body, heading)


def test_heading_evidence_also_cited_in_prose_is_not_repeated():
    item = evidence(title="Safety")
    text = "# Section [S1]\n\nBody claim [S1]."
    turn = _final_answer(markdown(text), packed(item))
    assert turn.answer == f"# Section\n\nBody claim {canonical(1, item)}."
    assert turn.citations == (item,)


@pytest.mark.parametrize("punct", [".", "!", "?"])
def test_trailing_citation_moves_before_the_sentence_punctuation(punct):
    item = evidence()
    turn = _final_answer(markdown(f"Close the valve{punct} [S1]"), packed(item))
    assert turn.answer == f"Close the valve {canonical(1, item)}{punct}"
    assert turn.citations == (item,)


def test_citation_after_punctuation_mid_line_is_not_moved():
    item = evidence()
    turn = _final_answer(markdown("Wait. [S1] Then continue."), packed(item))
    assert turn.answer == f"Wait. {canonical(1, item)} Then continue."
    assert turn.citations == (item,)


def test_legacy_envelope_ids_are_appended_after_numbered_citations():
    linked, listed = evidence(title="Linked"), evidence(title="Listed")
    turn = _final_answer(
        legacy("Claim [S1].", [str(listed.citation_id), str(linked.citation_id)]),
        packed(linked, listed),
    )
    assert turn.answer == f"Claim {canonical(1, linked)}."
    assert turn.citations == (linked, listed)


def test_legacy_json_envelope_is_unwrapped():
    item = evidence()
    turn = _final_answer(
        legacy("Legacy answer.", [str(item.citation_id)]),
        {str(item.citation_id): item},
    )
    assert (turn.status, turn.answer, turn.citations) == (
        "ANSWERED", "Legacy answer.", (item,),
    )


def test_legacy_citation_ids_and_inline_links_union_without_duplicates():
    listed, linked = evidence(title="Handbook"), evidence(title="Safety")
    text = f"Both ([Safety](#cite-{linked.citation_id}), #cite-{linked.citation_id})."
    turn = _final_answer(
        legacy(text, [str(listed.citation_id)]),
        {str(listed.citation_id): listed, str(linked.citation_id): linked},
    )
    assert turn.citations == (linked, listed)
    assert turn.answer == f"Both ( {canonical(1, linked)})."


def test_unknown_inline_ids_are_removed_with_their_spacing():
    known = evidence()
    unknown = uuid4()
    text = f"See [A](#cite-{known.citation_id}) and [B](#cite-{unknown})."
    turn = _final_answer(markdown(text), {str(known.citation_id): known})
    assert (turn.status, turn.citations) == ("ANSWERED", (known,))
    assert turn.answer == f"See {canonical(1, known)} and."


def test_only_unknown_inline_ids_still_answer_without_citations():
    unknown = uuid4()
    text = f"See [B](#cite-{unknown})."
    turn = _final_answer(markdown(text), {})
    assert (turn.status, turn.answer, turn.citations) == ("ANSWERED", "See.", ())


def test_inline_links_without_evidence_are_harmless():
    text = f"See [B](#cite-{uuid4()})."
    turn = _final_answer(markdown(text))
    assert (turn.status, turn.answer, turn.citations) == ("ANSWERED", "See.", ())


def test_malformed_inline_links_are_plain_text():
    text = "Use #cite-not-a-uuid and [x](#cite-nope) as written."
    turn = _final_answer(markdown(text), {})
    assert (turn.status, turn.answer, turn.citations) == ("ANSWERED", text, ())


def test_inline_ids_inside_fenced_and_inline_code_are_ignored():
    item = evidence()
    text = (
        f"Write `#cite-{item.citation_id}` literally.\n\n"
        f"```text\n#cite-{item.citation_id}\n```\n\n"
        f"~~~\n[Safety](#cite-{item.citation_id})\n~~~"
    )
    turn = _final_answer(markdown(text), {str(item.citation_id): item})
    assert (turn.status, turn.answer, turn.citations) == ("ANSWERED", text, ())


@pytest.mark.parametrize("template", [
    "Use ``#cite-{id}`` as an example.",
    "`start\n#cite-{id}\nend`",
    "```text\n#cite-{id}\nno closing fence",
    "````text\n```\n#cite-{id}\n````",
])
def test_markdown_code_forms_do_not_supply_citations(template):
    item = evidence()
    text = template.format(id=item.citation_id)
    turn = _final_answer(markdown(text), {str(item.citation_id): item})
    assert (turn.status, turn.answer, turn.citations) == ("ANSWERED", text, ())


def test_a_prose_fence_marker_does_not_hide_a_later_citation():
    item = evidence()
    text = f"Use ``` to open a code block, then see [Safety](#cite-{item.citation_id})."
    turn = _final_answer(markdown(text), {str(item.citation_id): item})
    assert (turn.status, turn.answer, turn.citations) == (
        "ANSWERED", f"Use ``` to open a code block, then see {canonical(1, item)}.", (item,),
    )


def test_content_that_only_looks_like_json_is_still_markdown():
    text = '{"key": "value"}'
    turn = _final_answer(markdown(text))
    assert (turn.status, turn.answer, turn.citations) == ("ANSWERED", text, ())


@pytest.mark.parametrize("text", [
    '{"answer": 9}',
    '{"answer": "Unknown", "citation_ids": "bad"}',
    '{"citation_ids": []}',
])
def test_malformed_legacy_envelope_is_invalid_output(text):
    turn = _final_answer(ChatResult(text, [], None, None))
    assert (turn.status, turn.answer, turn.reason) == (
        "UNAVAILABLE", None, "INVALID_MODEL_OUTPUT",
    )


@pytest.mark.parametrize("text", ["", "  ", "unsafe\x00answer", "\ud800"])
def test_invalid_pure_markdown_answer_is_rejected(text):
    turn = _final_answer(markdown(text))
    assert (turn.status, turn.answer, turn.reason) == (
        "UNAVAILABLE", None, "INVALID_MODEL_OUTPUT",
    )


def test_pack_for_generation_shows_a_short_ref_and_resolves_both_keys():
    item = evidence()
    call = {
        "id": "tool-1", "type": "function",
        "function": {"name": "search_knowledge", "arguments": "{}"},
    }
    observation = ToolObservation(call, (ToolItem(
        {
            "scope": "personal", "title": "Safety",
            "citation_id": str(item.citation_id), "text": "Passage body",
        },
        (item.source,), item,
    ),))
    capabilities = RuntimeCapabilities(
        Budget(
            input_tokens=100_000, input_chars=1_000_000,
            model_revision=uuid4(), model_name="test-model",
        ),
        tools=(), memory_allowed=False, requires_knowledge=False,
    )

    messages, resolved, sources, packed_count = pack_for_generation(
        {"observations": [observation], "sources": ()}, Context(), "question",
        capabilities, None,
    )

    assert messages[-1]["role"] == "tool"
    assert json.loads(messages[-1]["content"]) == [{
        "scope": "personal", "title": "Safety",
        "text": "Passage body", "ref": "S1",
    }]
    assert resolved["S1"] is item
    assert resolved[str(item.citation_id)] is item
    assert sources == (item.source,)
    assert packed_count == 1


def test_citation_payload_includes_document_id_and_pages():
    item = evidence(section=("Safety", "Valves"), pages=[1, 2])
    conversation = uuid4()
    assert _citation_payload(conversation, 2, (item,)) == [{
        "id": str(item.citation_id),
        "document_id": str(item.document_id),
        "title": "Safety",
        "snippet": "Passage body",
        "pages": [1, 2],
        "url": (
            f"/api/cap/ai/conversations/{conversation}/citations/{item.citation_id}"
            f"?document_id={item.document_id}&message_seq=2&version_id={item.version_id}"
        ),
        "section_path": "Safety > Valves",
    }]


def test_citation_payload_omits_a_missing_section_path():
    item = evidence(section=())
    [row] = _citation_payload(uuid4(), 2, (item,))
    assert row["section_path"] is None


@pytest.mark.parametrize("section", ["Safety > Valves", ["Safety", None], ["Safety", 7]])
def test_citation_payload_never_fails_on_malformed_section_path(section):
    item = evidence(window=section)
    [row] = _citation_payload(uuid4(), 2, (item,))
    assert row["section_path"] in (None, "Safety")


def test_citation_payload_does_not_split_a_string_section_path():
    item = evidence(window="Safety > Valves")
    [row] = _citation_payload(uuid4(), 2, (item,))
    assert row["section_path"] is None


@pytest.mark.parametrize("pages", ["1", None, {"page": 1}, 7])
def test_citation_payload_returns_no_pages_for_malformed_provenance(pages):
    [row] = _citation_payload(uuid4(), 2, (evidence(pages=pages),))
    assert row["pages"] == []


def test_citation_payload_keeps_only_positive_integer_pages():
    item = evidence(pages=[1, 0, -2, "3", True, 2])
    [row] = _citation_payload(uuid4(), 2, (item,))
    assert row["pages"] == [1, 2]


def test_knowledge_routing_prompt_requests_short_refs():
    catalog = SimpleNamespace(
        valid_scopes=("personal",), render=lambda: "- personal (1 docs): payroll",
    )
    prompt = assistant_prompt("question", frozenset({"search_knowledge"}), catalog)
    assert "[S1]" in prompt
    assert "[S1][S3]" in prompt
    assert "never bold" in prompt
    assert "outer JSON wrapper" in prompt
    assert "citation_ids" not in prompt
    assert "Nguồn tham khảo" in prompt and "References" in prompt
    assert "Citations:" in prompt


def test_agent_prompt_without_knowledge_omits_the_catalog():
    prompt = assistant_prompt("question", frozenset({"search_knowledge"}))
    assert "[S1]" in prompt
    assert "Knowledge routing" not in prompt
    assert "personal (1 docs)" not in prompt


def test_query_only_prompt_forbids_citation_links():
    prompt = query_only_prompt()
    assert "Do not emit citation links." in prompt
    assert "citation_ids" not in prompt
