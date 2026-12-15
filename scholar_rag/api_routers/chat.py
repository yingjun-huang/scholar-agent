"""Unified ScholarAgent chat sessions, LangGraph SSE/RAG endpoints, trace telemetry & session memory."""

from __future__ import annotations

import asyncio
import json
import logging
import re
import time
import uuid
from typing import Any, Callable

from fastapi import APIRouter, Query
from fastapi.responses import HTMLResponse, StreamingResponse

from scholar_rag.api_routers.commons import (
    ChatFeedbackPayload,
    ChatSessionCreatePayload,
    FallbackChatPayload,
    HtmlExportPayload,
    TraceableChatPayload,
    _citations_to_evidence_chunks,
    _clean_nfkc,
    _load_all_papers_mapped,
    _stable_chunk_int_id,
    ensure_pa_schema,
)
from scholar_rag.db import ScholarDB, utc_now_iso
from scholar_rag.pipeline import section_role_label
from scholar_rag.providers.llm_cache import (
    estimate_deepseek_cost_cny,
    record_stage_latency,
    track_run_usage,
)
from scholar_rag.report import render_standalone_html_report
from scholar_rag.retrieval import RetrievalHit

logger = logging.getLogger(__name__)


def build_chat_router(get_runtime: Callable[[], Any]) -> APIRouter:
    router = APIRouter(prefix="/api", tags=["chat-v3"])

    def _load_recent_pa_history(db: ScholarDB, session_id: int | None, limit_messages: int = 8) -> list[dict[str, str]]:
        if not session_id:
            return []
        ensure_pa_schema(db)
        with db.connection(write=False) as conn:
            rows = conn.execute(
                "SELECT role, content FROM pa_chat_messages WHERE session_id = ? ORDER BY message_order DESC, id DESC LIMIT ?;",
                (session_id, limit_messages),
            ).fetchall()
        return [{"role": r["role"], "content": r["content"]} for r in reversed(rows)]

    def _save_session_working_state(
        rt: Any,
        session_id: int | None,
        active_paper_ids: list[int],
        active_topic: str,
        *,
        query_text: str = "",
        intent: str = "qa",
        completed: bool = True,
        scope: str = "library",
    ) -> None:
        if not session_id or not completed:
            return
        db = rt.db
        ensure_pa_schema(db)
        uniq = list(dict.fromkeys(int(x) for x in active_paper_ids if int(x) > 0))
        with db.connection(write=True) as conn:
            sess = conn.execute("SELECT id FROM pa_chat_sessions WHERE id = ?;", (session_id,)).fetchone()
            if not sess:
                return
            conn.execute(
                """
                INSERT INTO pa_session_state (session_id, active_paper_ids_json, active_topic, updated_at)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(session_id) DO UPDATE SET
                    active_paper_ids_json = excluded.active_paper_ids_json,
                    active_topic = excluded.active_topic,
                    updated_at = excluded.updated_at;
                """,
                (session_id, json.dumps(uniq), active_topic[:200], utc_now_iso()),
            )
        mem_svc = getattr(rt, "memory_service", None)
        if mem_svc is not None:
            try:
                mem_svc.update(
                    session_id,
                    user_query=query_text or active_topic,
                    intent=intent,
                    active_paper_ids=uniq,
                    active_topic=active_topic,
                    completed=completed,
                    scope=scope,
                )
            except Exception as exc:
                logger.warning("Session memory update skipped for session %s: %s", session_id, exc)

    def _persist_pa_turn(
        db: ScholarDB,
        session_id: int | None,
        user_msg: str,
        assistant_msg: str,
        evidence: list[dict[str, Any]],
        scope: str,
        paper_id: int | None,
        steps: list[dict[str, str]] | None = None,
    ) -> None:
        if not session_id:
            return
        ensure_pa_schema(db)
        now = utc_now_iso()
        with db.connection(write=True) as conn:
            sess = conn.execute("SELECT title FROM pa_chat_sessions WHERE id = ?;", (session_id,)).fetchone()
            if sess is None:
                conn.execute(
                    "INSERT INTO pa_chat_sessions (id, title, scope, paper_id, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?);",
                    (session_id, user_msg[:40], scope, paper_id, now, now),
                )
            max_ord_row = conn.execute(
                "SELECT COALESCE(MAX(message_order), 0) FROM pa_chat_messages WHERE session_id = ?;",
                (session_id,),
            ).fetchone()
            ord_num = int(max_ord_row[0])
            conn.execute(
                "INSERT INTO pa_chat_messages (session_id, role, content, evidence_json, steps_json, message_order, created_at) VALUES (?, ?, ?, ?, ?, ?, ?);",
                (session_id, "user", user_msg, None, None, ord_num + 1, now),
            )
            conn.execute(
                "INSERT INTO pa_chat_messages (session_id, role, content, evidence_json, steps_json, message_order, created_at) VALUES (?, ?, ?, ?, ?, ?, ?);",
                (
                    session_id,
                    "assistant",
                    assistant_msg,
                    json.dumps(evidence, ensure_ascii=False),
                    json.dumps(steps or [], ensure_ascii=False) if steps else None,
                    ord_num + 2,
                    now,
                ),
            )
            if sess and sess["title"] in {"全库科研问答", f"论文 #{paper_id} 对话"}:
                conn.execute(
                    "UPDATE pa_chat_sessions SET title = ?, updated_at = ? WHERE id = ?;",
                    (user_msg[:40], now, session_id),
                )
            else:
                conn.execute("UPDATE pa_chat_sessions SET updated_at = ? WHERE id = ?;", (now, session_id))

    def _resolve_chat_category(explicit_cat: str, message: str) -> str:
        cat = (explicit_cat or "all").strip()
        if cat != "all":
            return cat
        if re.search(r"(?:限制|限定|只看|仅看|仅限|只要)[^\n]{0,12}遥感", message):
            return "01_Core_RemoteSensing_and_Imagery"
        if re.search(r"(?:限制|限定|只看|仅看|仅限|只要)[^\n]{0,12}(?:理论|数值模式|海冰模式)", message):
            return "02_Theoretical_and_Numerical_Models"
        if re.search(r"(?:限制|限定|只看|仅看|仅限|只要)[^\n]{0,12}(?:学位论文|中文论文|硕士|博士)", message):
            return "学位论文"
        return "all"

    def _agent_hits_to_evidence(
        hits: list[RetrievalHit],
        doc_to_int: dict[str, int],
    ) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for idx, h in enumerate(hits):
            pid = doc_to_int.get(h.doc_id, 0)
            sim = max(0.0, min(0.999, float(h.final_score or h.rerank_score or 0.5)))
            title_clean = _clean_nfkc(h.title or h.short_label or "")
            pg = int(h.page_start or h.page_num or 1)
            sec = str(h.section or "Body")
            out.append(
                {
                    "citeIndex": idx + 1,
                    "chunkId": _stable_chunk_int_id(str(h.chunk_id or f"{pid}_{idx}")) + idx,
                    "rawChunkId": str(h.chunk_id or ""),
                    "paperId": pid,
                    "paperTitle": f"{title_clean} · PDF 第 {pg} 页",
                    "chunkIndex": max(0, pg - 1),
                    "pageNum": pg,
                    "section": sec,
                    "sectionRole": section_role_label(sec),
                    "highlightProbe": str(h.highlight_probe or ""),
                    "content": str(h.text or ""),
                    "similarity": round(sim, 4),
                }
            )
        return out

    def _allowed_docs_for_request(
        by_int_id: dict[int, dict[str, Any]],
        payload: TraceableChatPayload,
    ) -> set[str]:
        category = _resolve_chat_category(payload.category, payload.message)
        if payload.scope == "paper" and payload.paperId is not None and payload.paperId in by_int_id:
            allowed_pids = {payload.paperId}
        elif category and category != "all":
            allowed_pids = {pid for pid, r in by_int_id.items() if r.get("category") == category}
        else:
            allowed_pids = set(by_int_id.keys())
        allowed_docs = {by_int_id[pid]["doc_id"] for pid in allowed_pids if pid in by_int_id}
        if payload.scope == "library" and payload.workingPaperIds:
            pinned_docs = {by_int_id[pid]["doc_id"] for pid in payload.workingPaperIds if pid in by_int_id}
            inter = allowed_docs & pinned_docs
            if inter:
                allowed_docs = inter
        return allowed_docs

    def _save_run_trace(
        rt: Any,
        *,
        session_id: int | None,
        query: str,
        intent: str,
        ranking_pressure: str,
        steps: list[dict[str, Any]],
        all_ev: list[dict[str, Any]],
        used_ev: list[dict[str, Any]],
        usage_bucket: dict[str, Any],
        total_ms: float,
        faithfulness_status: str = "skipped",
        active_skill: str | None = None,
        tool_artifacts_count: int = 0,
        recalled_memories_count: int = 0,
    ) -> dict[str, Any]:
        lat = dict(usage_bucket.get("latencies_ms") or {})
        lat["total_ms"] = round(total_ms, 1)
        cost_cny = estimate_deepseek_cost_cny(usage_bucket)
        trace_id = f"tr_{uuid.uuid4().hex[:12]}"
        trace_obj = {
            "trace_id": trace_id,
            "session_id": session_id,
            "query": query[:500],
            "intent": intent,
            "ranking_pressure": ranking_pressure,
            "tool_calls": steps,
            "retrieved_chunk_ids": [e.get("rawChunkId") or str(e.get("chunkId")) for e in all_ev],
            "cited_chunk_ids": [e.get("rawChunkId") or str(e.get("chunkId")) for e in used_ev],
            "latency_ms": lat,
            "prompt_tokens": int(usage_bucket.get("prompt_tokens") or 0),
            "completion_tokens": int(usage_bucket.get("completion_tokens") or 0),
            "cache_hit_tokens": int(usage_bucket.get("cache_hit_tokens") or 0),
            "estimated_cost_cny": cost_cny,
            "faithfulness_status": faithfulness_status,
        }
        try:
            rt.db.save_agent_trace(trace_obj)
        except Exception:
            pass
        return {
            "traceId": trace_id,
            "latencyMs": lat,
            "promptTokens": trace_obj["prompt_tokens"],
            "completionTokens": trace_obj["completion_tokens"],
            "cacheHitTokens": trace_obj["cache_hit_tokens"],
            "estimatedCostCny": cost_cny,
            "cacheHits": int(usage_bucket.get("cache_hits") or 0),
            "faithfulnessStatus": faithfulness_status,
            "activeSkill": active_skill,
            "toolArtifactsCount": tool_artifacts_count,
            "recalledMemoriesCount": recalled_memories_count,
        }

    def _extract_used_evidence(answer_md: str, all_ev: list[dict[str, Any]]) -> list[dict[str, Any]]:
        cited_nums = {int(m) for m in re.findall(r"\[(\d+)\]", answer_md or "")}
        if not cited_nums:
            return []
        return [ev for idx, ev in enumerate(all_ev, start=1) if idx in cited_nums]

    @router.get("/chat/sessions")
    def pa_list_chat_sessions(
        scope: str = Query("library"),
        paperId: int | None = Query(None),
    ) -> list[dict[str, Any]]:
        rt = get_runtime()
        ensure_pa_schema(rt.db)
        sql = "SELECT * FROM pa_chat_sessions WHERE scope = ?"
        params: list[Any] = [scope]
        if scope == "paper" and paperId is not None:
            sql += " AND paper_id = ?"
            params.append(paperId)
        sql += " ORDER BY updated_at DESC, id DESC;"
        with rt.db.connection(write=False) as conn:
            rows = conn.execute(sql, params).fetchall()
        return [
            {
                "id": int(r["id"]),
                "title": r["title"],
                "scope": r["scope"],
                "paperId": r["paper_id"],
                "createdAt": r["created_at"],
                "updatedAt": r["updated_at"],
            }
            for r in rows
        ]

    @router.post("/chat/sessions")
    def pa_create_chat_session(payload: ChatSessionCreatePayload) -> dict[str, Any]:
        rt = get_runtime()
        ensure_pa_schema(rt.db)
        now = utc_now_iso()
        title = (payload.title or "").strip() or (f"论文 #{payload.paperId} 对话" if payload.paperId else "全库科研问答")
        with rt.db.connection(write=True) as conn:
            cur = conn.execute(
                "INSERT INTO pa_chat_sessions (title, scope, paper_id, created_at, updated_at) VALUES (?, ?, ?, ?, ?);",
                (title[:80], payload.scope, payload.paperId if payload.scope == "paper" else None, now, now),
            )
            sid = int(cur.lastrowid)
        return {
            "id": sid,
            "title": title[:80],
            "scope": payload.scope,
            "paperId": payload.paperId if payload.scope == "paper" else None,
            "createdAt": now,
            "updatedAt": now,
        }

    @router.get("/chat/sessions/{session_id:int}/messages")
    def pa_get_chat_messages(session_id: int) -> list[dict[str, Any]]:
        rt = get_runtime()
        ensure_pa_schema(rt.db)
        with rt.db.connection(write=False) as conn:
            rows = conn.execute(
                "SELECT * FROM pa_chat_messages WHERE session_id = ? ORDER BY message_order ASC, id ASC;",
                (session_id,),
            ).fetchall()
        return [
            {
                "id": int(r["id"]),
                "role": r["role"],
                "content": r["content"],
                "evidenceJson": r["evidence_json"],
                "stepsJson": r["steps_json"] if "steps_json" in r.keys() else None,
                "messageOrder": int(r["message_order"]),
                "createdAt": r["created_at"],
            }
            for r in rows
        ]

    @router.delete("/chat/sessions/{session_id:int}")
    def pa_delete_chat_session(session_id: int) -> dict[str, str]:
        rt = get_runtime()
        ensure_pa_schema(rt.db)
        with rt.db.connection(write=True) as conn:
            conn.execute("DELETE FROM pa_chat_sessions WHERE id = ?;", (session_id,))
        return {"status": "deleted"}

    @router.get("/chat/sessions/{session_id:int}/memory")
    def pa_get_session_memory(session_id: int) -> dict[str, Any]:
        rt = get_runtime()
        ensure_pa_schema(rt.db)
        with rt.db.connection(write=False) as conn:
            msgs = conn.execute("SELECT role, content FROM pa_chat_messages WHERE session_id = ? ORDER BY message_order ASC;", (session_id,)).fetchall()
            sess = conn.execute("SELECT scope, paper_id FROM pa_chat_sessions WHERE id = ?;", (session_id,)).fetchone()
        mem_svc = getattr(rt, "memory_service", None)
        mem_data = mem_svc.load(session_id) if mem_svc is not None else {"rolling_summary": "", "state": {}, "long_term": []}
        user_qs = [m["content"] for m in msgs if m["role"] == "user"]
        summary = mem_data.get("rolling_summary") or (" | ".join(q[:60] for q in user_qs[-4:]) if user_qs else "")
        state_obj = mem_data.get("state") or {
            "currentGoal": user_qs[-1] if user_qs else "文献库检索问答",
            "confirmedDecisions": [],
            "openQuestions": user_qs[-2:] if len(user_qs) > 1 else [],
            "userPreferences": ["需附带 PDF 物理页码依据"],
            "activePaperIds": [int(sess["paper_id"])] if (sess and sess["paper_id"]) else [],
        }
        lt_list = mem_data.get("long_term") or []
        return {
            "sessionId": session_id,
            "rollingSummary": summary,
            "stateJson": json.dumps(state_obj, ensure_ascii=False),
            "longTermMemories": [
                {
                    "id": int(m["id"]),
                    "scope": m["scope"],
                    "memoryType": m["memory_type"],
                    "content": m["content"],
                    "reason": m.get("reason", ""),
                    "importance": float(m["importance"]),
                    "confidence": float(m["confidence"]),
                    "updatedAt": m["updated_at"],
                }
                for m in lt_list
            ],
            "recentMessageCount": len(msgs),
        }

    @router.delete("/chat/sessions/{session_id:int}/memory/{memory_id:int}")
    def pa_delete_memory(session_id: int, memory_id: int) -> dict[str, str]:
        rt = get_runtime()
        ensure_pa_schema(rt.db)
        with rt.db.connection(write=True) as conn:
            conn.execute("DELETE FROM pa_memories WHERE id = ? AND session_id = ?;", (memory_id, session_id))
        return {"status": "deleted"}

    @router.post("/chat/feedback")
    def pa_submit_chat_feedback(payload: ChatFeedbackPayload) -> dict[str, Any]:
        rt = get_runtime()
        ensure_pa_schema(rt.db)
        now = utc_now_iso()
        with rt.db.connection(write=True) as conn:
            cur = conn.execute(
                "INSERT INTO pa_chat_feedback (session_id, message_key, rating, reason_tag, comment, created_at) VALUES (?, ?, ?, ?, ?, ?);",
                (payload.sessionId, payload.messageId, payload.rating, payload.reasonTag.strip(), payload.comment.strip(), now),
            )
            fid = int(cur.lastrowid)
        return {"id": fid, "status": "saved"}

    @router.get("/chat/feedback/summary")
    def pa_chat_feedback_summary() -> dict[str, Any]:
        rt = get_runtime()
        ensure_pa_schema(rt.db)
        with rt.db.connection(write=False) as conn:
            rows = conn.execute("SELECT rating, reason_tag FROM pa_chat_feedback;").fetchall()
        by_reason: dict[str, int] = {}
        up_cnt = sum(1 for r in rows if r["rating"] == "up")
        down_cnt = sum(1 for r in rows if r["rating"] == "down")
        for r in rows:
            tag_val = (r["reason_tag"] or "").strip()
            if tag_val:
                by_reason[tag_val] = by_reason.get(tag_val, 0) + 1
        return {"total": len(rows), "up": up_cnt, "down": down_cnt, "byReason": by_reason}

    @router.post("/chat/rag")
    async def pa_traceable_chat(payload: TraceableChatPayload) -> dict[str, Any]:
        rt = get_runtime()
        t0 = time.perf_counter()
        with track_run_usage() as usage_bucket:
            _, by_int_id, doc_to_int = _load_all_papers_mapped(rt)
            history = _load_recent_pa_history(rt.db, payload.sessionId)
            allowed_docs = _allowed_docs_for_request(by_int_id, payload)
            graph_agent = rt.graph_agent

            t_ag = time.perf_counter()
            run_out = await graph_agent.run_full_graph(
                query=payload.message,
                session_id=payload.sessionId,
                scope=payload.scope,
                pinned_paper_id=payload.paperId if payload.scope == "paper" else None,
                allowed_doc_ids=allowed_docs,
                exclude_intro=payload.excludeIntro,
                survey_mode=payload.surveyMode,
                history=history,
                evidence_formatter=lambda hs: _agent_hits_to_evidence(hs, doc_to_int),
            )
            record_stage_latency("agent_loop_ms", (time.perf_counter() - t_ag) * 1000.0)
            steps = run_out["steps"]
            artifacts = run_out.get("tool_artifacts") or []
            active_skill = run_out.get("active_skill")
            intent = run_out["intent"]
            ranking_pressure = run_out["ranking_pressure"]
            answer_md = str(run_out.get("answer_md") or "")
            all_ev = run_out.get("evidence_items") or []
            faith_status = str(run_out.get("faithfulness_status") or "skipped")
            recalled_cnt = len(run_out.get("recalled_memories") or [])

            if run_out["state"] != "ANSWER":
                _persist_pa_turn(rt.db, payload.sessionId, payload.message, answer_md, [], payload.scope, payload.paperId, steps=steps)
                trace_meta = _save_run_trace(
                    rt,
                    session_id=payload.sessionId,
                    query=payload.message,
                    intent=intent,
                    ranking_pressure=ranking_pressure,
                    steps=steps,
                    all_ev=[],
                    used_ev=[],
                    usage_bucket=usage_bucket,
                    total_ms=(time.perf_counter() - t0) * 1000.0,
                    faithfulness_status="skipped",
                    active_skill=active_skill,
                    tool_artifacts_count=0,
                    recalled_memories_count=recalled_cnt,
                )
                return {
                    "answer": answer_md,
                    "evidence": [],
                    "steps": steps,
                    "plan": {"intent": intent, "rankingPressure": ranking_pressure, "activeSkill": active_skill},
                    "trace": trace_meta,
                }

            _persist_pa_turn(rt.db, payload.sessionId, payload.message, answer_md, all_ev, payload.scope, payload.paperId, steps=steps)
            new_active_pids = [int(e["paperId"]) for e in all_ev if int(e.get("paperId") or 0) > 0]
            _save_session_working_state(
                rt,
                payload.sessionId,
                new_active_pids,
                payload.message[:100],
                query_text=payload.message,
                intent=intent,
                completed=True,
                scope=payload.scope,
            )
            used_ev = _extract_used_evidence(answer_md, all_ev)
            trace_meta = _save_run_trace(
                rt,
                session_id=payload.sessionId,
                query=payload.message,
                intent=intent,
                ranking_pressure=ranking_pressure,
                steps=steps,
                all_ev=all_ev,
                used_ev=used_ev,
                usage_bucket=usage_bucket,
                total_ms=(time.perf_counter() - t0) * 1000.0,
                faithfulness_status=faith_status,
                active_skill=active_skill,
                tool_artifacts_count=len(artifacts),
                recalled_memories_count=recalled_cnt,
            )
            return {
                "answer": answer_md,
                "evidence": all_ev,
                "steps": steps,
                "plan": {"intent": intent, "rankingPressure": ranking_pressure, "activeSkill": active_skill},
                "trace": trace_meta,
            }

    @router.post("/chat/rag/stream")
    async def pa_traceable_chat_stream(payload: TraceableChatPayload) -> StreamingResponse:
        rt = get_runtime()
        _, by_int_id, doc_to_int = _load_all_papers_mapped(rt)
        history = _load_recent_pa_history(rt.db, payload.sessionId)
        allowed_docs = _allowed_docs_for_request(by_int_id, payload)
        graph_agent = rt.graph_agent

        async def event_gen():
            t0 = time.perf_counter()
            with track_run_usage() as usage_bucket:
                try:
                    emitted_steps: list[dict[str, str]] = []
                    live_steps_q: asyncio.Queue[dict[str, Any]] = asyncio.Queue()

                    async def _emit_gstep(st_d: dict[str, Any]) -> None:
                        await live_steps_q.put(st_d)

                    t_ag = time.perf_counter()
                    prep_task = asyncio.create_task(
                        graph_agent.prepare_evidence(
                            query=payload.message,
                            session_id=payload.sessionId,
                            scope=payload.scope,
                            pinned_paper_id=payload.paperId if payload.scope == "paper" else None,
                            allowed_doc_ids=allowed_docs,
                            exclude_intro=payload.excludeIntro,
                            survey_mode=payload.surveyMode,
                            history=history,
                            emit_step=_emit_gstep,
                        )
                    )
                    while not prep_task.done() or not live_steps_q.empty():
                        try:
                            st_d = await asyncio.wait_for(live_steps_q.get(), timeout=0.05)
                            emitted_steps.append(st_d)
                            yield f"data: {json.dumps({'type': 'step', 'step': st_d, 'content': '', 'evidence': []}, ensure_ascii=False)}\n\n"
                        except asyncio.TimeoutError:
                            continue

                    prep = await prep_task
                    record_stage_latency("agent_loop_ms", (time.perf_counter() - t_ag) * 1000.0)
                    steps = emitted_steps or prep["steps"]
                    hits = prep["hits"]
                    artifacts = prep.get("tool_artifacts") or []
                    active_skill = prep.get("active_skill")
                    faith_mode = prep.get("faithfulness_mode") or "risk_gated_nli"
                    intent = prep["intent"]
                    ranking_pressure = prep["ranking_pressure"]
                    recalled_mem = prep.get("recalled_memories") or []

                    if prep["state"] != "ANSWER":
                        msg = str(prep["answer_md"] or "")
                        yield f"data: {json.dumps({'type': 'answer', 'content': msg, 'evidence': []}, ensure_ascii=False)}\n\n"
                        _persist_pa_turn(rt.db, payload.sessionId, payload.message, msg, [], payload.scope, payload.paperId, steps=steps)
                        trace_meta = _save_run_trace(
                            rt,
                            session_id=payload.sessionId,
                            query=payload.message,
                            intent=intent,
                            ranking_pressure=ranking_pressure,
                            steps=steps,
                            all_ev=[],
                            used_ev=[],
                            usage_bucket=usage_bucket,
                            total_ms=(time.perf_counter() - t0) * 1000.0,
                            faithfulness_status="skipped",
                            active_skill=active_skill,
                            tool_artifacts_count=0,
                            recalled_memories_count=len(recalled_mem),
                        )
                        yield f"data: {json.dumps({'type': 'done', 'content': '', 'evidence': [], 'trace': trace_meta}, ensure_ascii=False)}\n\n"
                        return

                    all_ev = _agent_hits_to_evidence(hits, doc_to_int)
                    parts_stream: list[str] = []
                    async for item in graph_agent.stream_answer(
                        query=payload.message,
                        hits=hits,
                        ranking_pressure=ranking_pressure,
                        history=history,
                        tool_artifacts=artifacts,
                        active_skill=active_skill,
                        recalled_memories=recalled_mem,
                    ):
                        if item["type"] == "token":
                            tok = str(item["text"])
                            parts_stream.append(tok)
                            yield f"data: {json.dumps({'type': 'answer', 'content': tok, 'evidence': []}, ensure_ascii=False)}\n\n"
                            await asyncio.sleep(0)

                    full_answer = "".join(parts_stream)
                    faith_status, faith_warnings = await graph_agent.run_faithfulness_check(
                        query=payload.message,
                        answer_md=full_answer,
                        evidence_items=all_ev,
                        ranking_pressure=ranking_pressure,
                        tool_artifacts=artifacts,
                        faithfulness_mode=faith_mode,
                    )
                    if faith_warnings and faith_status in {"contradicted", "warning"}:
                        warn_note = "\n\n> ⚠️ " + "；".join(faith_warnings)
                        full_answer += warn_note
                        yield f"data: {json.dumps({'type': 'answer', 'content': warn_note, 'evidence': []}, ensure_ascii=False)}\n\n"

                    if all_ev:
                        yield f"data: {json.dumps({'type': 'evidence', 'content': '', 'evidence': all_ev}, ensure_ascii=False)}\n\n"
                    _persist_pa_turn(rt.db, payload.sessionId, payload.message, full_answer, all_ev, payload.scope, payload.paperId, steps=steps)
                    new_active_pids = [int(e["paperId"]) for e in all_ev if int(e.get("paperId") or 0) > 0]
                    _save_session_working_state(
                        rt,
                        payload.sessionId,
                        new_active_pids,
                        payload.message[:100],
                        query_text=payload.message,
                        intent=intent,
                        completed=True,
                        scope=payload.scope,
                    )
                    used_ev = _extract_used_evidence(full_answer, all_ev)
                    trace_meta = _save_run_trace(
                        rt,
                        session_id=payload.sessionId,
                        query=payload.message,
                        intent=intent,
                        ranking_pressure=ranking_pressure,
                        steps=steps,
                        all_ev=all_ev,
                        used_ev=used_ev,
                        usage_bucket=usage_bucket,
                        total_ms=(time.perf_counter() - t0) * 1000.0,
                        faithfulness_status=faith_status,
                        active_skill=active_skill,
                        tool_artifacts_count=len(artifacts),
                        recalled_memories_count=len(recalled_mem),
                    )
                    yield f"data: {json.dumps({'type': 'done', 'content': '', 'evidence': [], 'trace': trace_meta}, ensure_ascii=False)}\n\n"
                except Exception as exc:
                    logger.exception("SSE stream error in /chat/rag/stream: %s", exc)
                    err_txt = f"\n\n> ⚠️ 生成流中断（{type(exc).__name__}），请重试或检查网络连接。"
                    yield f"data: {json.dumps({'type': 'answer', 'content': err_txt, 'evidence': []}, ensure_ascii=False)}\n\n"
                    yield f"data: {json.dumps({'type': 'done', 'content': '', 'evidence': [], 'error': type(exc).__name__}, ensure_ascii=False)}\n\n"

        return StreamingResponse(
            event_gen(),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )

    @router.post("/chat/stream")
    async def pa_fallback_chat_stream(payload: FallbackChatPayload) -> StreamingResponse:
        rt = get_runtime()
        _, by_int_id, doc_to_int = _load_all_papers_mapped(rt)
        selected_docs: list[str] = []
        scope = "paper" if payload.paperId else "library"
        if payload.paperId is not None and payload.paperId in by_int_id:
            selected_docs = [by_int_id[payload.paperId]["doc_id"]]
        history = _load_recent_pa_history(rt.db, payload.sessionId)

        async def event_gen():
            res = await rt.pipeline.answer(
                session_id=None,
                query=payload.message,
                category="all",
                selected_doc_ids=selected_docs,
                history=history,
                persist_v1=False,
            )
            answer_md = str(res.get("answer_md") or "")
            evidence = _citations_to_evidence_chunks(res.get("citations") or [], doc_to_int)
            _persist_pa_turn(rt.db, payload.sessionId, payload.message, answer_md, evidence, scope, payload.paperId)
            for line in answer_md.splitlines(keepends=True):
                yield f"data: {line}\n\n"
                await asyncio.sleep(0)

        return StreamingResponse(
            event_gen(),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )

    @router.post("/chat/export-html")
    def pa_export_chat_html(payload: HtmlExportPayload) -> HTMLResponse:
        rt = get_runtime()
        _, by_int_id, _ = _load_all_papers_mapped(rt)
        total_papers = len(by_int_id)
        citations: list[dict[str, Any]] = []
        has_table = False
        for idx, ev in enumerate(payload.evidence, start=1):
            pid = int(ev.get("paperId") or 0)
            p_row = by_int_id.get(pid, {})
            sec = str(ev.get("section") or "Body")
            pg = max(1, int(ev.get("pageNum") or 1))
            is_tbl = "table" in str(ev.get("content") or "").lower()[:60] or "|" in str(ev.get("content") or "")
            if is_tbl:
                has_table = True
            citations.append(
                {
                    "index": idx,
                    "short_label": str(p_row.get("short_label") or ev.get("paperTitle") or f"文献 #{pid}"),
                    "title": str(p_row.get("title") or ev.get("paperTitle") or ""),
                    "page_num": pg,
                    "page_label": f"PDF 第 {pg} 页",
                    "section": sec,
                    "section_role": str(ev.get("sectionRole") or section_role_label(sec)),
                    "doi": str(p_row.get("doi") or ""),
                    "category_label": str(p_row.get("category_label") or p_row.get("category") or ""),
                    "is_caption_or_table": is_tbl,
                    "text": str(ev.get("content") or ""),
                    "cited_refs": [],
                }
            )
        report_msg = {
            "exportable": True,
            "query_text": payload.query,
            "state": "ANSWER",
            "created_at": payload.createdAt or utc_now_iso(),
            "latency_ms": payload.latencyMs,
            "scope": {
                "category_label": payload.scopeLabel or "当前文献库",
                "scoped_paper_count": payload.scopedPaperCount or total_papers,
            },
            "answer_md": payload.answer,
            "citations": citations,
            "validation_warnings": payload.warnings,
            "table_warning": has_table,
        }
        html_str = render_standalone_html_report(report_msg)
        return HTMLResponse(content=html_str)

    return router
