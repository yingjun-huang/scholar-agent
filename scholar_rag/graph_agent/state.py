"""LangGraph StateGraph typed state definition for ScholarAgent."""

from __future__ import annotations

from typing import Annotated, Any, TypedDict

from langgraph.graph.message import add_messages


class AgentState(TypedDict, total=False):
    messages: Annotated[list[Any], add_messages]
    query: str
    session_id: int | None
    scope: str
    pinned_paper_id: int | None
    category: str
    exclude_intro: bool
    working_paper_ids: list[int]
    allowed_doc_ids: list[str]
    intent: str
    ranking_pressure: str
    active_skill: str | None
    topic_query: str
    memory_context: dict[str, Any]
    tool_rounds: int
    consecutive_errors: int
    total_tokens_est: int
    tool_calls_log: list[dict[str, Any]]
    evidence_items: list[dict[str, Any]]
    evidence_hits: list[Any]
    tool_artifacts: list[dict[str, Any]]
    answer_md: str
    faithfulness_mode: str
    faithfulness_status: str
    faithfulness_warnings: list[str]
    revise_attempts: int
    steps: list[dict[str, Any]]
    recalled_memories: list[dict[str, Any]]
    final_result: dict[str, Any]
    done_state: str
