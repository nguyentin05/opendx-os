# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 DX-OS Open-Core Contributors

import json
from types import SimpleNamespace
from uuid import uuid4

import pytest

from dxos_ai.agent.conversations import _citation_payload
from dxos_ai.agent.graph import _final_answer
from dxos_ai.agent.prompts import assistant_prompt, query_only_prompt
from dxos_ai.knowledge.retrieval import Evidence
from dxos_ai.models.gateway import ChatResult


def markdown(text):
    return ChatResult(text, [], None, None)


def legacy(text, ids=None):
    payload = {"answer": text}
    if ids is not None:
        payload["citation_ids"] = ids
    return ChatResult(json.dumps(payload), [], None, None)


def evidence(text="Passage body", *, title="Safety", section=("Safety",), window=None):
    provenance = {
        "pages": [1], "element_ids": ["e1"],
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


def test_pure_markdown_answer_is_returned_unchanged():
    text = "# Inspection\n\n- Step **one**\n\n| A | B |\n| - | - |\n| 1 | 2 |\n\n```text\nOK\n```"
    turn = _final_answer(markdown(text))
    assert (turn.status, turn.answer, turn.citations) == ("ANSWERED", text, ())


def test_inline_link_supplies_a_citation_without_citation_ids():
    item = evidence()
    text = f"Inspect the valve ([Safety](#cite-{item.citation_id}))."
    turn = _final_answer(markdown(text), {str(item.citation_id): item})
    assert (turn.status, turn.answer, turn.citations) == ("ANSWERED", text, (item,))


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
    assert turn.citations == (listed, linked)
    assert turn.answer == text


def test_unknown_inline_ids_are_dropped_and_the_answer_is_untouched():
    known = evidence()
    unknown = uuid4()
    text = f"See [A](#cite-{known.citation_id}) and [B](#cite-{unknown})."
    turn = _final_answer(markdown(text), {str(known.citation_id): known})
    assert (turn.status, turn.answer, turn.citations) == ("ANSWERED", text, (known,))


def test_only_unknown_inline_ids_still_answer_without_citations():
    unknown = uuid4()
    text = f"See [B](#cite-{unknown})."
    turn = _final_answer(markdown(text), {})
    assert (turn.status, turn.answer, turn.citations) == ("ANSWERED", text, ())


def test_inline_links_without_evidence_are_harmless():
    text = f"See [B](#cite-{uuid4()})."
    turn = _final_answer(markdown(text))
    assert (turn.status, turn.answer, turn.citations) == ("ANSWERED", text, ())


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
    assert (turn.status, turn.answer, turn.citations) == ("ANSWERED", text, (item,))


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


def test_citation_payload_includes_the_provenance_section_path():
    item = evidence(section=("Safety", "Valves"))
    conversation = uuid4()
    assert _citation_payload(conversation, 2, (item,)) == [{
        "id": str(item.citation_id),
        "title": "Safety",
        "snippet": "Passage body",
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


def test_knowledge_routing_prompt_requests_inline_markdown_citations():
    catalog = SimpleNamespace(
        valid_scopes=("personal",), render=lambda: "- personal (1 docs): payroll",
    )
    prompt = assistant_prompt("question", frozenset({"search_knowledge"}), catalog)
    assert "[short label](#cite-<citation_id>)" in prompt
    assert "outer JSON wrapper" in prompt
    assert "citation_ids" not in prompt
    assert "Nguồn tham khảo" in prompt and "References" in prompt
    assert "Citations:" in prompt


def test_agent_prompt_without_knowledge_omits_the_catalog():
    prompt = assistant_prompt("question", frozenset({"search_knowledge"}))
    assert "[short label](#cite-<citation_id>)" in prompt
    assert "Knowledge routing" not in prompt
    assert "personal (1 docs)" not in prompt


def test_query_only_prompt_forbids_citation_links():
    prompt = query_only_prompt()
    assert "Do not emit citation links." in prompt
    assert "citation_ids" not in prompt
