# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 DX-OS Open-Core Contributors

import json
import subprocess
import sys
from dataclasses import replace
from uuid import uuid4

import pytest

from dxos_ai.agent import context
from dxos_ai.agent.context import (
    Budget,
    RuntimeCapabilities,
    budget_for,
    compaction_target,
    fits,
    measure_payload,
    needs_compaction,
)
from dxos_ai.agent.memory import Context, MemoryPair, fit_memory, memory_messages
from dxos_ai.agent.skill_registry import (
    SkillConfigurationError,
    active_skills,
    build_skills,
    parse_skill,
)
from dxos_ai.agent.tool_history import INLINE, ToolExchange
from dxos_ai.agent.tools.knowledge import knowledge_tool
from dxos_ai.models.registry import ModelBinding, ModelPurpose
from dxos_ai.security.processing import SourceRef


@pytest.fixture
def model():
    return ModelBinding(
        revision=uuid4(), purpose=ModelPurpose.LLM, dimension=None, name="gpt-4",
        input_chars=24000, output_tokens=1024, endpoint="https://api.openai.com/v1",
        execution="HOSTED", protocol="openai", api_key_ciphertext=None,
    )


def test_counts_tools_and_arguments(monkeypatch, model):
    monkeypatch.setattr(context, "_model_catalog", lambda: {
        "gpt-4": {"mode": "chat", "litellm_provider": "openai", "max_input_tokens": 8192},
    })
    monkeypatch.setattr(context, "_count_tokens", lambda text, encoding: len(text))
    budget = budget_for(model, 16384)
    messages = [{"role": "system", "content": "Use evidence."}]
    tools = [{"type": "function", "function": {
        "name": "search_knowledge", "parameters": {"type": "object"},
    }}]
    arguments = json.dumps({"query": 'Giá "mới"'})
    with_call = [*messages, {"role": "assistant", "tool_calls": [{"function": {
        "name": "search_knowledge", "arguments": arguments,
    }}]}]
    plain_tokens, plain_chars = measure_payload(messages, None, budget)
    tool_tokens, tool_chars = measure_payload(messages, tools, budget)
    call_tokens, call_chars = measure_payload(with_call, tools, budget)

    assert measure_payload(messages, [], budget) == (plain_tokens, plain_chars)
    assert plain_chars < tool_chars < call_chars
    assert tool_tokens - plain_tokens == tool_chars - plain_chars
    assert call_tokens - tool_tokens == call_chars - tool_chars + 16


def test_exact_character_limit():
    messages = [{"role": "user", "content": 'Tiếng Việt 😀 "quoted"\n'}]
    tools = [{"type": "function", "function": {"name": "search"}}]
    exact = len(json.dumps({"messages": messages, "tools": tools}, ensure_ascii=False))
    budget = Budget(2000, exact, uuid4(), "unknown")

    assert measure_payload(messages, tools, budget)[1] == exact
    assert fits(messages, tools, budget)
    assert not fits(messages, tools, replace(budget, input_chars=exact - 1))


def test_multilingual_fallback(monkeypatch, model):
    monkeypatch.setattr(context, "_model_catalog", lambda: {
        "gpt-4": {"mode": "chat", "litellm_provider": "openai", "max_input_tokens": 8192},
    })
    messages = [
        {"role": "system", "content": "Use evidence"},
        {"role": "user", "content": 'Tiếng Việt 漢字 😀 "quoted"\n'},
    ]
    encoded = json.dumps({"messages": messages}, ensure_ascii=False)
    budget = budget_for(model, 16384)

    def failed_count(text, encoding):
        raise RuntimeError("tokenizer unavailable")

    monkeypatch.setattr(context, "_count_tokens", failed_count)
    expected = (len(encoded.encode("utf-8")) + 128 + 16 * len(messages), len(encoded))
    assert measure_payload(messages, None, budget) == expected
    assert measure_payload(messages, None, Budget(1000, 1000, uuid4(), "unknown")) == expected


def test_thresholds(monkeypatch):
    messages = [{"role": "user", "content": "hello"}]
    budget = Budget(100, 200, uuid4(), "unknown")
    for tokens, chars, compact, allowed in [
        (79, 159, False, True),
        (80, 159, True, True),
        (79, 160, True, True),
        (100, 200, True, True),
        (101, 200, True, False),
        (100, 201, True, False),
    ]:
        monkeypatch.setattr(context, "measure_payload", lambda messages, tools, budget: (
            tokens, chars,
        ))
        assert needs_compaction(messages, None, budget) == compact
        assert fits(messages, None, budget) == allowed

    target = compaction_target(replace(budget, input_tokens=101, input_chars=201))
    assert target == Budget(50, 100, budget.model_revision, budget.model_name)


@pytest.mark.parametrize("endpoint", [
    "https://api.openai.com/v1",
    "https://api.openai.com:443/v1",
    "https://API.OPENAI.COM/v1",
])
def test_metadata_clamps_input(monkeypatch, model, endpoint):
    monkeypatch.setattr(context, "_model_catalog", lambda: {
        "gpt-4": {
            "mode": "chat", "litellm_provider": "openai",
            "max_input_tokens": 8192, "max_tokens": 4096,
        },
    })
    model = model.model_copy(update={"endpoint": endpoint})
    budget = budget_for(model, 16384)
    assert 4096 - 1024 < budget.input_tokens < 8192 - 1024
    assert budget.input_chars == model.input_chars
    assert budget.model_revision == model.revision
    assert budget.model_name == model.name
    assert budget_for(model, 4096).input_tokens == 4096

    exhausted = budget_for(model.model_copy(update={"output_tokens": 8192}), 16384)
    assert exhausted.input_tokens <= 0
    assert not fits([], None, exhausted)
    assert needs_compaction([], None, exhausted)


@pytest.mark.parametrize("changes", [
    {"name": "gpt-4-unlisted-suffix"},
    {"endpoint": "https://relay.test/v1"},
    {"endpoint": "https://api.openai.com:444/v1"},
    {"endpoint": "https://api.openai.com/relay/v1"},
    {"execution": "LOCAL"},
])
def test_unknown_metadata_uses_global(monkeypatch, model, changes):
    monkeypatch.setattr(context, "_model_catalog", lambda: {
        "gpt-4": {"mode": "chat", "litellm_provider": "openai", "max_input_tokens": 8192},
    })
    binding = model.model_copy(update=changes)
    budget = budget_for(binding, 16384)
    assert budget.input_tokens == 16384
    assert budget.model_name == binding.name
    serialized = json.dumps({"messages": []})
    assert measure_payload([], None, budget) == (len(serialized) + 128, len(serialized))


@pytest.mark.parametrize("name, expected_limit", [("gpt-4", 6912), ("gpt-4o", 16384)])
def test_bundled_tokenizer_cold_start(monkeypatch, tmp_path, name, expected_limit):
    monkeypatch.setenv("LITELLM_LOCAL_MODEL_COST_MAP", "False")
    monkeypatch.setenv("CUSTOM_TIKTOKEN_CACHE_DIR", str(tmp_path))
    result = subprocess.run([sys.executable, "-c", """
import sys
from uuid import uuid4

from dxos_ai.agent.context import budget_for, measure_payload
from dxos_ai.models.registry import ModelBinding

assert "litellm" not in sys.modules
blocked = []

def audit(event, args):
    if event in {"socket.connect", "socket.getaddrinfo"}:
        blocked.append(event)
        raise RuntimeError("unexpected network access")

sys.addaudithook(audit)
model = ModelBinding(
    revision=uuid4(), purpose="LLM", dimension=None, name=sys.argv[1],
    input_chars=24000, output_tokens=1024, endpoint="https://api.openai.com/v1",
    execution="HOSTED", protocol="openai", api_key_ciphertext=None,
)
budget = budget_for(model, 16384)
assert budget.input_tokens == int(sys.argv[2])
short, chars = measure_payload([{"role": "user", "content": "hello world " * 6000}], None, budget)
long, _ = measure_payload([{
    "role": "user", "content": "hello world " * 6000 + "漢😀" * 2000,
}], None, budget)
assert short < chars
assert long > short + 2000
assert not blocked, blocked
""", name, str(expected_limit)], check=False, capture_output=True, text=True)
    assert result.returncode == 0, result.stderr


def test_personal_skill_requires_current_command_and_tool():
    capabilities = RuntimeCapabilities(
        Budget(16384, 24000, uuid4(), "fake"), tools=(knowledge_tool,),
        memory_allowed=True, requires_knowledge=True,
        max_tool_calls_per_turn=2, recursion_limit=12, tool_retrieval_limit=5,
    )
    base = context.generation_messages(capabilities, "Docker")[0]["content"]
    query = '/personal "Docker"'
    messages = context.generation_messages(
        capabilities, query, observations=[{"role": "tool", "content": "[]"}],
    )
    assert messages[0]["content"].startswith(base + "\n\n")
    assert '`scopes` to `["personal"]`' in messages[0]["content"]
    assert query not in messages[0]["content"]
    assert messages[1] == {"role": "user", "content": query}
    for other in ("Docker", "/personalized Docker", "explain /personal"):
        assert context.generation_messages(
            capabilities, other, memory=messages[1:],
        )[0]["content"] == base
    without_tools = replace(capabilities, tools=())
    assert context.generation_messages(without_tools, query)[0]["content"] == base


def test_fit_memory_truncates_whole_turns_with_tool_exchanges():
    source = SourceRef(uuid4(), uuid4())
    small = MemoryPair(2, "first question", "first answer", ())
    huge = MemoryPair(
        4, "second question", "second answer", (source,),
        (ToolExchange(
            "tool-1", "search_knowledge", {"query": "valve"}, (source,), (),
            INLINE, content=json.dumps([{"text": "x" * 5000}]),
        ),),
    )
    roomy = RuntimeCapabilities(
        Budget(100_000, 100_000, uuid4(), "unknown"), tools=(),
        memory_allowed=True, requires_knowledge=False,
        max_tool_calls_per_turn=2, recursion_limit=12, tool_retrieval_limit=5,
    )

    fitted = fit_memory(Context(pairs=(small, huge)), roomy, "next", (), None)
    assert fitted.pairs == (small, huge)
    messages = fitted.messages
    for index, message in enumerate(messages):
        if message.get("tool_calls"):
            assert messages[index + 1]["role"] == "tool"
            assert messages[index + 1]["tool_call_id"] == message["tool_calls"][0]["id"]

    small_only = measure_payload(
        context.generation_messages(roomy, "next", memory_messages("", (small,))),
        None, roomy.budget,
    )[1]
    tight = replace(roomy, budget=Budget(100_000, small_only, uuid4(), "unknown"))
    fitted = fit_memory(Context(pairs=(small, huge)), tight, "next", (), None)
    assert fitted.pairs == (small,)
    assert not any(
        message.get("tool_calls") or message["role"] == "tool"
        for message in fitted.messages
    )


SKILL_TEXT = """---
name: demo
trigger:
  command: /demo
requires_tools:
  - search_knowledge
---
Use the demo tool.
"""


def test_skill_frontmatter_is_validated():
    skill = parse_skill(SKILL_TEXT)
    assert skill.spec.name == "demo"
    assert skill.spec.trigger.command == "/demo"
    assert skill.spec.requires_tools == ("search_knowledge",)
    assert skill.body == "Use the demo tool."
    for text in (
        "No frontmatter.",
        "---\nname: demo\n---\nBody.",
        "---\nname: Bad Name\ntrigger:\n  command: /x\n---\nBody.",
        "---\nname: demo\ntrigger:\n  command: no-slash\n---\nBody.",
        "---\nname: demo\ntrigger:\n  command: /x\nrequires_tools: [a, a]\n---\nBody.",
        "---\nname: demo\ntrigger:\n  command: /x\nunknown: true\n---\nBody.",
    ):
        with pytest.raises(SkillConfigurationError):
            parse_skill(text)


def test_skill_registry_rejects_duplicate_names_and_triggers():
    with pytest.raises(SkillConfigurationError):
        build_skills([SKILL_TEXT, SKILL_TEXT])
    duplicate_command = SKILL_TEXT.replace("name: demo", "name: other")
    with pytest.raises(SkillConfigurationError):
        build_skills([SKILL_TEXT, duplicate_command])
    other = SKILL_TEXT.replace("name: demo", "name: other").replace("/demo", "/other")
    assert [skill.spec.name for skill in build_skills([SKILL_TEXT, other])] == [
        "demo", "other",
    ]


def test_skills_activate_only_for_matching_command_and_available_tools():
    other = SKILL_TEXT.replace("name: demo", "name: other").replace("/demo", "/other")
    skills = build_skills([SKILL_TEXT, other])
    assert [skill.spec.name for skill in active_skills(
        skills, "/demo go", {"search_knowledge"},
    )] == ["demo"]
    assert [skill.spec.name for skill in active_skills(
        skills, "/other", {"search_knowledge"},
    )] == ["other"]
    assert active_skills(skills, "/demo go", set()) == ()
    assert active_skills(skills, "demo", {"search_knowledge"}) == ()
    assert active_skills(skills, "/personalized demo", {"search_knowledge"}) == ()


def test_configured_compaction_ratios_drive_thresholds(monkeypatch):
    budget = Budget(
        100, 200, uuid4(), "unknown",
        compaction_trigger_ratio=0.6, compaction_target_ratio=0.3,
    )
    for tokens, chars, compact in [
        (59, 119, False),
        (60, 119, True),
        (59, 120, True),
    ]:
        monkeypatch.setattr(context, "measure_payload", lambda *args: (tokens, chars))
        assert needs_compaction([], None, budget) == compact
    target = compaction_target(budget)
    assert (target.input_tokens, target.input_chars) == (30, 60)
    assert target.compaction_trigger_ratio == 0.6
    assert target.compaction_target_ratio == 0.3


def test_budget_for_carries_configured_compaction_ratios(monkeypatch, model):
    monkeypatch.setattr(context, "_model_catalog", lambda: {})
    budget = budget_for(
        model, 16384, compaction_trigger_ratio=0.7, compaction_target_ratio=0.4,
    )
    assert budget.compaction_trigger_ratio == 0.7
    assert budget.compaction_target_ratio == 0.4
