# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 DX-OS Open-Core Contributors

import json
import time
from uuid import uuid4

import pytest
from langchain_core.tools import ToolException, tool
from langgraph.prebuilt import ToolRuntime

from dxos_ai.agent.context import Budget, RuntimeCapabilities
from dxos_ai.agent.graph import Turn, _collected_exchanges, run_agent
from dxos_ai.agent.memory import Context, MemoryPair
from dxos_ai.agent.tools import AgentToolContext, ToolItem, ToolObservation
from dxos_ai.models.gateway import ChatResult, ModelError, ModelGateway
from dxos_ai.security.identity import Actor
from dxos_ai.security.processing import SourceRef


def call(value="badge", *, name="format_label", call_id="label-1", **extra):
    return {
        "type": "function",
        "id": call_id,
        "function": {
            "name": name,
            "arguments": json.dumps({"value": value, **extra}),
        },
    }


def tool_reply(*calls):
    return ChatResult(None, list(calls), None, None)


def answer(text):
    return ChatResult(json.dumps({"answer": text}), [], None, None)


@pytest.fixture
def harness(monkeypatch):
    actor = Actor(uuid4(), None, time.time() + 60)
    revision = uuid4()
    source = SourceRef(uuid4(), uuid4())
    sends, executions, deadlines = [], [], []

    @tool(response_format="content_and_artifact")
    def format_label(value: str, runtime: ToolRuntime[AgentToolContext]):
        """Format a short label for display."""
        executions.append((value, runtime.context, runtime.tool_call_id))
        runtime.context.require_time()
        items = (
            (ToolItem({"label": value.upper()}, sources=(source,)),)
            if value else ()
        )
        return "raw tool content omitted from model input", items

    def run(*replies, tools=(format_label,), expect_consumed=True, **limits):
        responses = iter(replies)

        def generate(self, messages, context, *, tools=None):
            sends.append((messages, context, tools))
            response = next(responses)
            if isinstance(response, Exception):
                raise response
            return response

        def require_time():
            deadlines.append("checked")

        monkeypatch.setattr(ModelGateway, "generate", generate)
        prior = Context(pairs=(MemoryPair(2, "prior question", "prior response", ()),))
        capability_limits = {
            "max_tool_calls_per_turn": 2,
            "recursion_limit": 12,
            "tool_retrieval_limit": 5,
        }
        capability_limits.update(limits)
        result = run_agent(
            actor, "test-key", "Format my label", prior,
            capabilities=RuntimeCapabilities(
                Budget(16_000, 16_000, revision, "test"),
                tools=tools, memory_allowed=False, requires_knowledge=False,
                **capability_limits,
            ),
            require_time=require_time,
        )
        if expect_consumed:
            assert next(responses, None) is None, "all scripted model responses should be consumed"
        return result

    return run, sends, executions, deadlines, actor, revision, source


@pytest.mark.parametrize("rounds", [0, 1, 2])
def test_generic_tool_dispatch_and_synthesis_without_knowledge_or_memory(harness, rounds):
    run, sends, executions, deadlines, actor, revision, source = harness
    replies = [
        tool_reply(call(f"badge {i}", call_id=f"label-{i}", runtime={"actor": "spoofed"}))
        for i in range(rounds)
    ]
    result = run(*replies, answer("Your label is ready."))
    assert (result.status, result.answer) == ("ANSWERED", "Your label is ready.")
    assert result.sources == ((source,) if rounds else ())
    assert len(result.tool_exchanges) == rounds
    for i, exchange in enumerate(result.tool_exchanges):
        assert exchange.tool_call_id == f"label-{i}"
        assert exchange.tool_name == "format_label"
        assert exchange.args == {"value": f"badge {i}", "runtime": {"actor": "spoofed"}}
        assert exchange.sources == (source,)
        assert exchange.mode == "inline"
        assert json.loads(exchange.content) == [{"label": f"BADGE {i}"}]
    assert len(sends) == rounds + 1
    assert len(executions) == rounds
    assert len(deadlines) == 3 * rounds + 1
    for i, (value, context, call_id) in enumerate(executions):
        assert (value, call_id) == (f"badge {i}", f"label-{i}")
        assert (context.actor, context.key, context.revision) == (actor, "test-key", revision)
    for i, (messages, context, schemas) in enumerate(sends):
        assert context.actor == actor and context.expected_model_revision == revision
        assert context.operation_key == f"test-key:generate:{i}"
        assert context.requires_knowledge is False
        assert context.sources == ((source,) if i else ())
        assert "prior response" not in str(messages)
        assert "raw tool content" not in str(messages)
        assert str(source.document_id) not in str(messages)
        assert str(source.version_id) not in str(messages)
        if i < 2:
            [function] = [schema["function"] for schema in schemas]
            assert function["name"] == "format_label"
            assert set(function["parameters"]["properties"]) == {"value"}
        else:
            assert schemas is None
        assert [
            (message["tool_call_id"], json.loads(message["content"]))
            for message in messages if message["role"] == "tool"
        ] == [(f"label-{j}", [{"label": f"BADGE {j}"}]) for j in range(i)]


@pytest.mark.parametrize("calls", [
    (call(name="unknown"),),
    (call(name="search_knowledge"),),
    (call(call_id=""),),
    ({"type": "other", "id": "label-1", "function": {}},),
    ({"type": "function", "id": "label-1", "function": {
        "name": "format_label", "arguments": "{",
    }},),
])
def test_rejects_invalid_calls_before_tool_execution(harness, calls):
    run, sends, executions, _, _, _, _ = harness
    result = run(tool_reply(*calls))
    assert result == Turn("UNAVAILABLE", reason="INVALID_TOOL_CALL")
    assert len(sends) == 1
    assert executions == []


def test_multiple_calls_execute_in_one_step(harness):
    run, sends, executions, _, _, _, _ = harness
    result = run(
        tool_reply(call("first", call_id="label-1"), call("second", call_id="label-2")),
        answer("Done."),
    )
    assert (result.status, result.answer) == ("ANSWERED", "Done.")
    assert [row[2] for row in executions] == ["label-1", "label-2"]
    assert [exchange.tool_call_id for exchange in result.tool_exchanges] == [
        "label-1", "label-2",
    ]
    assert len(sends) == 2
    next_messages = sends[1][0]
    assistant_calls = [m for m in next_messages if m.get("tool_calls")]
    tool_results = [m for m in next_messages if m["role"] == "tool"]
    assert [m["tool_calls"][0]["id"] for m in assistant_calls] == ["label-1", "label-2"]
    assert [m["tool_call_id"] for m in tool_results] == ["label-1", "label-2"]
    assert json.loads(tool_results[0]["content"]) == [{"label": "FIRST"}]
    assert json.loads(tool_results[1]["content"]) == [{"label": "SECOND"}]


def test_duplicate_tool_call_ids_fail_closed(harness):
    run, sends, executions, _, _, _, _ = harness
    result = run(
        tool_reply(call("first", call_id="label-1"), call("second", call_id="label-1")),
    )
    assert result == Turn("UNAVAILABLE", reason="INVALID_TOOL_CALL")
    assert len(sends) == 1
    assert executions == []


def test_each_batch_call_checks_the_turn_lease(harness):
    run, sends, executions, deadlines, _, _, _ = harness
    result = run(
        tool_reply(call("first", call_id="label-1"), call("second", call_id="label-2")),
        answer("Done."),
    )
    assert (result.status, result.answer) == ("ANSWERED", "Done.")
    assert [row[2] for row in executions] == ["label-1", "label-2"]
    # Two model calls, one lease check before each of the two batch calls, and the
    # tool's own check on each execution.
    assert len(deadlines) == 2 + 2 + 2


def test_dependent_calls_span_model_steps(harness):
    run, sends, executions, _, _, _, _ = harness
    result = run(
        tool_reply(call("first", call_id="label-1")),
        tool_reply(call("second", call_id="label-2")),
        answer("Done."),
    )
    assert (result.status, result.answer) == ("ANSWERED", "Done.")
    assert [row[2] for row in executions] == ["label-1", "label-2"]
    assert [exchange.tool_call_id for exchange in result.tool_exchanges] == [
        "label-1", "label-2",
    ]
    assert len(sends) == 3


def test_excess_calls_are_truncated(harness):
    run, sends, executions, _, _, _, _ = harness
    result = run(
        tool_reply(
            call("first", call_id="label-1"),
            call("second", call_id="label-2"),
            call("third", call_id="label-3"),
        ),
        answer("Done."),
        max_tool_calls_per_turn=2,
    )
    assert (result.status, result.answer) == ("ANSWERED", "Done.")
    assert [row[2] for row in executions] == ["label-1", "label-2"]
    assert [exchange.tool_call_id for exchange in result.tool_exchanges] == [
        "label-1", "label-2",
    ]
    assert len(sends) == 2 and sends[1][2] is None
    assert "label-3" not in json.dumps(sends[1][0])


def test_batch_isolates_recoverable_errors(harness):
    run, sends, executions, _, _, _, _ = harness
    result = run(
        tool_reply(
            call("first", call_id="label-1"),
            call(value={"bad": "argument"}, call_id="label-2"),
            call("third", call_id="label-3"),
        ),
        answer("Done."),
        max_tool_calls_per_turn=3,
    )
    assert (result.status, result.answer) == ("ANSWERED", "Done.")
    assert [row[2] for row in executions] == ["label-1", "label-3"]
    first, error, third = result.tool_exchanges
    assert (first.tool_call_id, first.is_error) == ("label-1", False)
    assert (error.tool_call_id, error.is_error) == ("label-2", True)
    assert (third.tool_call_id, third.is_error) == ("label-3", False)
    assert len(sends) == 2


def test_recoverable_argument_error_is_fed_back_to_the_model(harness):
    run, sends, executions, _, _, _, _ = harness
    result = run(
        tool_reply(call(value={"bad": "argument"}, call_id="label-1")),
        answer("What label should I format?"),
    )
    assert (result.status, result.answer) == ("ANSWERED", "What label should I format?")
    assert executions == []
    [exchange] = result.tool_exchanges
    assert exchange.is_error is True
    assert exchange.tool_call_id == "label-1"
    payload = json.loads(exchange.content)
    assert payload["error"] == "TOOL_EXECUTION_ERROR"
    assert payload["tool"] == "format_label"
    [tool_message] = [m for m in sends[1][0] if m["role"] == "tool"]
    assert json.loads(tool_message["content"])["error"] == "TOOL_EXECUTION_ERROR"


def test_tool_exception_is_recoverable(harness):
    run, sends, executions, _, _, _, _ = harness

    @tool(response_format="content_and_artifact")
    def failing(value: str):
        """Fail with a domain error."""
        raise ToolException("domain failure")

    result = run(
        tool_reply(call("x", name="failing", call_id="fail-1")),
        answer("The tool failed; I can still help."),
        tools=(failing,),
    )
    assert result.status == "ANSWERED"
    [exchange] = result.tool_exchanges
    assert exchange.is_error is True
    assert exchange.tool_call_id == "fail-1"
    assert "domain failure" in exchange.content
    assert executions == []


def test_handled_tool_error_message_is_recoverable(harness):
    run, sends, executions, _, _, _, _ = harness

    @tool(response_format="content_and_artifact")
    def handled(value: str):
        """Fail with a handled error."""
        raise ToolException("handled failure")

    handled.handle_tool_error = True

    result = run(
        tool_reply(call("x", name="handled", call_id="handled-1")),
        answer("The handled tool failed; I can still help."),
        tools=(handled,),
    )
    assert result.status == "ANSWERED"
    [exchange] = result.tool_exchanges
    assert exchange.is_error is True
    assert exchange.tool_call_id == "handled-1"
    assert "handled failure" in exchange.content
    assert executions == []


def test_tool_errors_count_toward_the_call_limit(harness):
    run, sends, executions, _, _, _, _ = harness
    result = run(
        tool_reply(call(value={"bad": "argument"}, call_id="label-1")),
        tool_reply(call("second", call_id="label-2")),
        max_tool_calls_per_turn=1,
    )
    assert (result.status, result.reason) == ("UNAVAILABLE", "INVALID_TOOL_CALL")
    assert len(sends) == 2 and sends[-1][2] is None
    assert executions == []
    [exchange] = result.tool_exchanges
    assert exchange.is_error is True


def test_failed_synthesis_keeps_executed_tool_exchanges(harness):
    run, sends, executions, _, _, _, _ = harness
    result = run(
        tool_reply(call("badge", call_id="label-1")),
        ModelError("MODEL_UNAVAILABLE"),
    )
    assert (result.status, result.reason) == ("UNAVAILABLE", "MODEL_UNAVAILABLE")
    [exchange] = result.tool_exchanges
    assert exchange.tool_call_id == "label-1"
    assert len(executions) == 1


def test_recursion_limit_keeps_executed_tool_exchanges(harness):
    run, sends, _, _, _, _, _ = harness
    result = run(
        tool_reply(call("badge", call_id="label-1")),
        tool_reply(call("second", call_id="label-2")),
        recursion_limit=3, expect_consumed=False,
    )
    assert (result.status, result.reason) == ("UNAVAILABLE", "TOOL_CALL_LIMIT")
    assert [exchange.tool_call_id for exchange in result.tool_exchanges] == ["label-1"]


def test_malformed_observation_is_logged(caplog):
    capabilities = RuntimeCapabilities(
        Budget(100, 100, uuid4(), "test"), tools=(),
        memory_allowed=False, requires_knowledge=False,
    )
    observation = ToolObservation(
        {"id": "tool-1", "type": "function",
         "function": {"name": "bad", "arguments": "{"}},
        (),
    )
    with caplog.at_level("WARNING"):
        exchanges = _collected_exchanges({"observations": [observation]}, capabilities)
    assert exchanges == ()
    assert "tool_exchange_skipped" in caplog.text


def test_rejects_tool_after_call_limit(harness):
    run, sends, executions, _, _, _, _ = harness
    result = run(*(tool_reply(call(call_id=f"label-{i}")) for i in range(3)))
    assert (result.status, result.reason) == ("UNAVAILABLE", "INVALID_TOOL_CALL")
    assert len(sends) == 3 and sends[-1][2] is None
    assert [row[2] for row in executions] == ["label-0", "label-1"]


def test_configured_tool_call_limit_is_enforced(harness):
    run, sends, executions, _, _, _, _ = harness
    result = run(
        tool_reply(call("first", call_id="label-1")),
        tool_reply(call("second", call_id="label-2")),
        max_tool_calls_per_turn=1,
    )
    assert (result.status, result.reason) == ("UNAVAILABLE", "INVALID_TOOL_CALL")
    assert len(sends) == 2 and sends[-1][2] is None
    assert [row[2] for row in executions] == ["label-1"]


def test_configured_recursion_limit_stops_the_loop(harness):
    run, sends, _, _, _, _, _ = harness
    result = run(
        tool_reply(call("first", call_id="label-1")),
        tool_reply(call("second", call_id="label-2")),
        recursion_limit=4, expect_consumed=False,
    )
    assert (result.status, result.reason) == ("UNAVAILABLE", "TOOL_CALL_LIMIT")
    assert 1 <= len(sends) <= 2


def test_query_only_path_rejects_unoffered_tool(harness):
    run, sends, executions, _, _, _, _ = harness
    assert run(tool_reply(call()), tools=()) == Turn("UNAVAILABLE", reason="INVALID_TOOL_CALL")
    [(messages, context, schemas)] = sends
    assert schemas is None and not context.sources and not context.requires_knowledge
    assert [message["role"] for message in messages] == ["system", "user"]
    assert executions == []


def test_empty_tool_result_can_return_a_clarifying_question(harness):
    run, sends, executions, _, _, _, _ = harness
    result = run(tool_reply(call("")), answer("What label should I format?"))
    assert (result.status, result.answer) == ("ANSWERED", "What label should I format?")
    [exchange] = result.tool_exchanges
    assert (exchange.tool_call_id, exchange.content) == ("label-1", "[]")
    assert len(executions) == 1 and len(sends) == 2
    assert sends[-1][0][-1]["content"] == "[]"


def test_invalid_tool_artifact_never_reaches_final_generation(harness):
    run, sends, _, _, _, _, _ = harness

    @tool(response_format="content_and_artifact")
    def format_label(value: str):
        """Format a label."""
        return value, ({"label": value},)

    with pytest.raises(RuntimeError, match="INVALID_TOOL_RESULT") as error:
        run(tool_reply(call()), tools=(format_label,))
    assert error.value.args == ("INVALID_TOOL_RESULT",)
    assert len(sends) == 1
