# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 DX-OS Open-Core Contributors

import json
from dataclasses import dataclass
from uuid import UUID

from dxos_ai.agent.tools import ToolObservation
from dxos_ai.security.processing import SourceRef

INLINE = "inline"
COMPACT_STUB = "compact_stub"
MAX_RESULT_REFS = 8
MAX_SUMMARY_TITLES = 5


@dataclass(frozen=True)
class ToolExchange:
    """One persisted tool call and its model-visible result or compact stub."""

    tool_call_id: str
    tool_name: str
    args: dict
    sources: tuple[SourceRef, ...]
    result_refs: tuple[str, ...]
    mode: str
    content: str | None = None
    summary: dict | None = None
    is_error: bool = False
    ledger_id: UUID | None = None

    @property
    def rendered(self) -> str:
        if self.mode == INLINE:
            return self.content or "[]"
        summary = self.summary or {}
        return json.dumps({
            "tool": self.tool_name,
            "omitted": "result_too_large",
            "item_count": summary.get("item_count", 0),
            "documents": summary.get("titles", []),
            "result_refs": list(self.result_refs),
        }, ensure_ascii=False)

    @property
    def size(self) -> int:
        return len(self.rendered.encode("utf-8"))


def _call_parts(call: object) -> tuple[str, str, dict]:
    if not isinstance(call, dict):
        raise ValueError
    call_id = call.get("id")
    function = call.get("function")
    if not isinstance(call_id, str) or not isinstance(function, dict):
        raise ValueError
    name = function.get("name")
    arguments = function.get("arguments")
    if not isinstance(name, str) or not isinstance(arguments, str):
        raise ValueError
    args = json.loads(arguments)
    if not isinstance(args, dict):
        raise ValueError
    return call_id, name, args


def _item_refs(observation: ToolObservation) -> tuple[str, ...]:
    return tuple(dict.fromkeys(
        str(item.citation.citation_id)
        for item in observation.items if item.citation is not None
    ))[:MAX_RESULT_REFS]


def _item_titles(observation: ToolObservation) -> list[str]:
    titles = [
        title for item in observation.items
        if isinstance(item.content, dict)
        and isinstance(title := item.content.get("title"), str) and title
    ]
    return list(dict.fromkeys(titles))[:MAX_SUMMARY_TITLES]


def exchange_from_observation(
    observation: ToolObservation, max_inline_bytes: int, *, is_error: bool = False,
) -> ToolExchange:
    """Classify one completed observation as an inline result or a compact stub."""
    call_id, tool_name, args = _call_parts(observation.call)
    if observation.error is not None:
        return ToolExchange(
            call_id, tool_name, args, (), (), INLINE,
            content=json.dumps(observation.error, ensure_ascii=False),
            is_error=True, ledger_id=observation.ledger_id,
        )
    sources = tuple(dict.fromkeys(
        source for item in observation.items for source in item.sources
    ))
    refs = _item_refs(observation)
    content = (
        observation.content if observation.content is not None and not observation.items
        else json.dumps([item.content for item in observation.items], ensure_ascii=False)
    )
    if is_error or len(content.encode("utf-8")) <= max_inline_bytes:
        return ToolExchange(
            call_id, tool_name, args, sources, refs, INLINE, content=content,
            is_error=is_error, ledger_id=observation.ledger_id,
        )
    return ToolExchange(
        call_id, tool_name, args, sources, refs, COMPACT_STUB,
        summary={"item_count": len(observation.items), "titles": _item_titles(observation)},
        ledger_id=observation.ledger_id,
    )


def provider_messages(exchanges: tuple[ToolExchange, ...]) -> list[dict]:
    """Reconstruct the assistant tool call and tool response pair for each exchange."""
    messages: list[dict] = []
    for exchange in exchanges:
        messages.extend([
            {
                "role": "assistant", "content": None,
                "tool_calls": [{
                    "id": exchange.tool_call_id, "type": "function",
                    "function": {
                        "name": exchange.tool_name,
                        "arguments": json.dumps(exchange.args, ensure_ascii=False),
                    },
                }],
            },
            {
                "role": "tool", "tool_call_id": exchange.tool_call_id,
                "content": exchange.rendered,
            },
        ])
    return messages


def _pack_exchange(exchange: ToolExchange) -> dict:
    return {
        "tool_call_id": exchange.tool_call_id,
        "tool_name": exchange.tool_name,
        "args": exchange.args,
        "mode": exchange.mode,
        "content": exchange.content,
        "summary": exchange.summary,
        "result_refs": list(exchange.result_refs),
        "source_ids": [
            {"document_id": str(source.document_id), "version_id": str(source.version_id)}
            for source in exchange.sources
        ],
        "is_error": exchange.is_error,
        "ledger_id": str(exchange.ledger_id) if exchange.ledger_id else None,
    }


def pack_exchanges(exchanges: tuple[ToolExchange, ...]) -> str:
    return json.dumps([_pack_exchange(exchange) for exchange in exchanges], ensure_ascii=False)


def _unpack_source_ids(value: object) -> tuple[SourceRef, ...]:
    if not isinstance(value, list):
        raise ValueError
    sources = []
    for row in value:
        if not isinstance(row, dict):
            raise ValueError
        sources.append(SourceRef(UUID(row["document_id"]), UUID(row["version_id"])))
    return tuple(dict.fromkeys(sources))


def _unpack_exchange(row: object) -> ToolExchange:
    if not isinstance(row, dict):
        raise ValueError
    call_id = row["tool_call_id"]
    tool_name = row["tool_name"]
    args = row["args"]
    mode = row["mode"]
    content = row.get("content")
    summary = row.get("summary")
    refs = row.get("result_refs", [])
    if (
        not isinstance(call_id, str) or not call_id.strip()
        or not isinstance(tool_name, str) or not tool_name.strip()
        or not isinstance(args, dict)
        or mode not in (INLINE, COMPACT_STUB)
        or (content is not None and not isinstance(content, str))
        or (summary is not None and not isinstance(summary, dict))
        or not isinstance(refs, list) or not all(isinstance(ref, str) for ref in refs)
        or (mode == INLINE and content is None)
        or (mode == COMPACT_STUB and summary is None)
    ):
        raise ValueError
    ledger = row.get("ledger_id")
    return ToolExchange(
        tool_call_id=call_id,
        tool_name=tool_name,
        args=args,
        sources=_unpack_source_ids(row.get("source_ids", [])),
        result_refs=tuple(refs),
        mode=mode,
        content=content,
        summary=summary,
        is_error=row.get("is_error") is True,
        ledger_id=UUID(ledger) if ledger is not None else None,
    )


def unpack_exchanges(value: object) -> tuple[ToolExchange, ...] | None:
    """Return persisted exchanges, or None when the stored value is malformed."""
    if not isinstance(value, list):
        return None
    try:
        return tuple(_unpack_exchange(row) for row in value)
    except (ValueError, TypeError, KeyError, AttributeError):
        return None
