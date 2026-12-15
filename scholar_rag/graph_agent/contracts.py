"""Harness contracts, execution guardrails, and lossless multi-batch message compaction."""

from __future__ import annotations

import json
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class HarnessConfig(BaseModel):
    """Execution guardrails governing rounds, budgets, timeouts, retries, concurrency, and compaction."""

    model_config = ConfigDict(extra="forbid")

    max_tool_rounds: int = Field(default=3, ge=1, le=6)
    max_total_tokens: int = Field(default=32000, ge=1000)
    max_output_tokens: int = Field(default=4096, ge=256)
    tool_timeout_seconds: float = Field(default=15.0, gt=0.0)
    max_tool_error_retries: int = Field(default=2, ge=0)
    max_tool_message_chars: int = Field(default=6000, ge=200)
    compact_preview_items: int = Field(default=5, ge=1)
    max_concurrent_readonly_tools: int = Field(default=4, ge=1)
    gpu_retrieval_concurrency: int = Field(default=1, ge=1)
    keep_recent_tool_batches: int = Field(default=2, ge=0)


class ToolResult(BaseModel):
    """Structured tool return contract linking tool preview payloads with full ResultStore artifacts."""

    model_config = ConfigDict(extra="forbid")

    ok: bool = True
    tool_name: str
    result_ref: str | None = None
    preview: str = ""
    data: Any = None
    source_refs: list[dict[str, Any]] = Field(default_factory=list)
    quality_flags: list[str] = Field(default_factory=list)
    error_code: Literal[
        "INVALID_INPUT",
        "OUT_OF_SCOPE",
        "NOT_FOUND",
        "TIMEOUT",
        "TOOL_ERROR",
        "FORBIDDEN_MIXED_CONTROL",
        "FORBIDDEN_BY_SKILL",
    ] | None = None
    error_message: str | None = None
    truncated: bool = False


def compact_tool_message(tool_res: ToolResult, max_chars: int = 3600, *, preview_items: int = 3) -> str:
    """Serialize `ToolResult` within `max_chars`, keeping `result_ref` and small item previews."""
    raw = tool_res.model_dump_json()
    if len(raw) <= max_chars:
        return raw

    data = tool_res.data
    comp_data: dict[str, Any] = {
        "compacted": True,
        "original_chars": len(raw),
        "note": (
            f"Use read_result(result_ref='{tool_res.result_ref}', offset=0, limit=10) to inspect full payload"
            if tool_res.result_ref
            else "Payload truncated to fit context budget"
        ),
    }
    if isinstance(data, dict):
        for list_key in ("hits", "papers", "sections", "assets", "rows", "cites", "cited_by", "co_cited", "top_cited"):
            val = data.get(list_key)
            if isinstance(val, list):
                comp_data[f"{list_key}_total"] = len(val)
                comp_data[f"{list_key}_preview"] = val[:preview_items]
        for scalar_key in ("count", "paper_id", "short_label", "mode", "ok", "expression", "value", "skill_name"):
            if scalar_key in data:
                comp_data[scalar_key] = data[scalar_key]
    elif isinstance(data, list):
        comp_data["total"] = len(data)
        comp_data["preview_items"] = data[:preview_items]

    stub = ToolResult(
        ok=tool_res.ok,
        tool_name=tool_res.tool_name,
        result_ref=tool_res.result_ref,
        preview=tool_res.preview[:240],
        data=comp_data,
        source_refs=tool_res.source_refs[:preview_items],
        quality_flags=list(tool_res.quality_flags),
        error_code=tool_res.error_code,
        error_message=tool_res.error_message,
        truncated=True,
    )
    out = stub.model_dump_json()
    if len(out) <= max_chars:
        return out

    minimal = ToolResult(
        ok=tool_res.ok,
        tool_name=tool_res.tool_name,
        result_ref=tool_res.result_ref,
        preview=tool_res.preview[:180],
        data={"compacted": True, "note": comp_data["note"]},
        source_refs=[],
        quality_flags=list(tool_res.quality_flags),
        error_code=tool_res.error_code,
        error_message=tool_res.error_message[:200] if tool_res.error_message else None,
        truncated=True,
    )
    return minimal.model_dump_json()


def compact_scratch_messages(
    scratch_msgs: list[dict[str, Any]],
    *,
    keep_recent_batches: int = 2,
    max_chars: int = 12000,
) -> list[dict[str, Any]]:
    """4-layer compaction of in-loop assistant/tool batches preserving valid `tool_call_id` pairing."""
    total = sum(len(json.dumps(m, ensure_ascii=False)) for m in scratch_msgs)
    if total <= max_chars or len(scratch_msgs) <= 2:
        return list(scratch_msgs)

    # Group into batches starting at each role=='assistant' with tool_calls
    batches: list[list[dict[str, Any]]] = []
    cur: list[dict[str, Any]] = []
    for m in scratch_msgs:
        if m.get("role") == "assistant" and cur:
            batches.append(cur)
            cur = []
        cur.append(m)
    if cur:
        batches.append(cur)

    if len(batches) <= keep_recent_batches:
        return list(scratch_msgs)

    cutoff = len(batches) - max(1, keep_recent_batches)
    compacted: list[dict[str, Any]] = []
    for bi, batch in enumerate(batches):
        if bi >= cutoff:
            compacted.extend(batch)
            continue
        for msg in batch:
            if msg.get("role") != "tool":
                compacted.append(msg)
                continue
            raw_content = str(msg.get("content") or "")
            try:
                parsed = json.loads(raw_content)
            except Exception:
                parsed = None
            if isinstance(parsed, dict) and parsed.get("ok") is False:
                # Never drop unresolved tool errors
                compacted.append(msg)
            elif isinstance(parsed, dict):
                stub = {
                    "ok": parsed.get("ok", True),
                    "tool_name": parsed.get("tool_name", ""),
                    "result_ref": parsed.get("result_ref"),
                    "preview": str(parsed.get("preview") or raw_content[:140])[:160],
                    "compacted": True,
                }
                compacted.append({**msg, "content": json.dumps(stub, ensure_ascii=False)})
            else:
                compacted.append({**msg, "content": raw_content[:180]})
    return compacted
