"""ScholarAgent LangGraph Harness: 0ms guardrail -> Skills + ResultStore concurrent tool loop -> LITM+Budget synthesis -> NLI."""

from __future__ import annotations

import asyncio
import json
import logging
import re
from typing import Any, AsyncIterator

from langgraph.graph import END, START, StateGraph

from scholar_rag.db import ScholarDB
from scholar_rag.graph_agent.contracts import (
    HarnessConfig,
    ToolResult,
    compact_scratch_messages,
    compact_tool_message,
)
from scholar_rag.graph_agent.faithfulness import verify_faithfulness
from scholar_rag.graph_agent.skill_loader import SkillLoader
from scholar_rag.graph_agent.state import AgentState
from scholar_rag.graph_agent.tools import (
    CONTROL_TOOLS,
    GPU_TOOLS,
    TOOL_SCHEMAS,
    ScholarToolRuntime,
)
from scholar_rag.llm import OfflineStructuredSynthesizer, OpenAICompatLLM, strip_old_citations
from scholar_rag.pipeline import _OUT_OF_DOMAIN_RE, _has_substantive_history, detect_clarify_need
from scholar_rag.retrieval import HybridAcademicRetriever, RetrievalHit
from scholar_rag.citation_graph import CitationGraph
from scholar_rag.services.memory_service import TokenBudget, allocate_context_budget, compact_history_60_40

logger = logging.getLogger(__name__)

_PROMPT_INJECTION_RE = re.compile(
    r"(?:ignore\s+(?:all\s+)?previous\s+instructions|system\s+prompt|reveal\s+your\s+instructions|忽略以上所有指令)",
    re.I,
)
_RANKING_EXPLICIT_RE = re.compile(
    r"(?:哪个更好|哪个.*最|哪篇.*最|最准确|精度最高|效果最好|值得复用|值得直接|基准值|排名|更优|推荐哪|\bbest\b|most\s+accurate)",
    re.I,
)
_COMPARE_MILD_RE = re.compile(r"(?:对比|比较|差异|区别|优缺点|\bcompare\b|\bversus\b|\bvs\.?\b)", re.I)
_SURVEY_TRIGGER_RE = re.compile(
    r"(?:综述|全面梳理|系统梳理|发展脉络|全景|全库|多少篇|汇总.{0,8}文献|梳理.{0,8}文献)",
    re.I,
)
_CITATION_TRIGGER_RE = re.compile(r"(?:被引|引用最多|引用关系|引文网络|引文图谱|谁引用了)", re.I)
_TABLE_AUDIT_RE = re.compile(r"(?:Table\s*[IVX\d]+|表\s*\d+|消融实验|ablation)", re.I)
_ARITH_EXPR_RE = re.compile(r"(\d+(?:\.\d+)?)\s*(?:减去|减|\-|加上|加|\+|乘以|\*|除以|/)\s*(\d+(?:\.\d+)?)")


def detect_ranking_pressure(query: str) -> str:
    if _RANKING_EXPLICIT_RE.search(query or ""):
        return "explicit"
    if _COMPARE_MILD_RE.search(query or ""):
        return "implicit"
    return "none"


def _select_initial_skill_name(query: str, *, scope: str, pinned_paper_id: int | None, survey_mode: bool) -> str | None:
    if survey_mode or (scope == "library" and _SURVEY_TRIGGER_RE.search(query or "")):
        return "panoramic-survey"
    if scope == "paper" and pinned_paper_id:
        return "single-paper-audit"
    if _CITATION_TRIGGER_RE.search(query or ""):
        return "citation-lineage"
    if _COMPARE_MILD_RE.search(query or "") or _RANKING_EXPLICIT_RE.search(query or ""):
        return "comparative-analysis"
    return None


class ScholarLangGraphAgent:
    """Domain-agnostic ScholarAgent Harness orchestrated via LangGraph StateGraph."""

    def __init__(
        self,
        *,
        db: ScholarDB,
        retriever: HybridAcademicRetriever,
        citation_graph: CitationGraph | None = None,
        llm_mode: str = "offline_mock",
        live_llm: OpenAICompatLLM | None = None,
        memory_service: Any = None,
        harness_config: HarnessConfig | None = None,
        skill_loader: SkillLoader | None = None,
    ) -> None:
        self.db = db
        self.retriever = retriever
        self.citation_graph = citation_graph
        self.llm_mode = llm_mode
        self.live_llm = live_llm
        self.memory_service = memory_service
        self.harness = harness_config or HarnessConfig()
        self.skill_loader = skill_loader or SkillLoader()

    def _build_planner_messages(
        self,
        *,
        query: str,
        tool_rt: ScholarToolRuntime,
        history: list[dict[str, str]],
        mem_data: dict[str, Any],
        recalled_mem: list[dict[str, Any]],
        scope: str,
        pinned_paper_id: int | None,
        scratch_msgs: list[dict[str, Any]],
    ) -> list[dict[str, Any]]:
        paper_cnt = len(tool_rt.papers_by_int)
        if scope == "paper" and pinned_paper_id:
            p_meta = tool_rt.papers_by_int.get(pinned_paper_id, {})
            scope_note = (
                f"当前锁定单篇精读模式：仅允许访问 paper_id={pinned_paper_id}"
                f"（{p_meta.get('short_label', '')} · {p_meta.get('title', '')[:80]}）。"
            )
        elif tool_rt.allowed_doc_ids and len(tool_rt.allowed_doc_ids) < paper_cnt:
            locked_items = [
                f"paper_id={pid}（{tool_rt.papers_by_int[pid].get('short_label', '')}）"
                for did in sorted(tool_rt.allowed_doc_ids)
                if (pid := tool_rt.doc_to_int.get(did)) and pid in tool_rt.papers_by_int
            ]
            scope_note = (
                f"当前用户已在专题文献篮锁定以下 {len(locked_items)} 篇文献：{', '.join(locked_items[:12])}。\n"
                "重要：当用户要求对比或分析这些选定文献时，必须针对上述每个 paper_id 分别调用 `search_evidence(target_paper_ids=[pid])` 或 `read_paper_section`，确保每篇选定文献均有充分证据覆盖！"
            )
        else:
            scope_note = f"当前文献库共有 {paper_cnt} 篇学术论文（含中英文期刊与学位论文）。"
        mem_parts: list[str] = []
        if mem_data.get("rolling_summary"):
            mem_parts.append(f"本会话摘要：{mem_data['rolling_summary']}")
        active_pids = (mem_data.get("state") or {}).get("active_paper_ids") or []
        if active_pids:
            mem_parts.append(f"当前工作集 paper_ids：{active_pids[:12]}")
        if recalled_mem:
            mem_parts.append("跨会话召回记忆：" + "；".join(str(m.get("content") or "") for m in recalled_mem[:3]))
        mem_note = ("\n" + "\n".join(mem_parts)) if mem_parts else ""

        skill_note = ""
        if tool_rt.active_skill is not None:
            sk = tool_rt.active_skill
            req_note = (
                f"\n综合前必调工具：{sk.contract.required_before_synthesis}"
                if sk.contract.required_before_synthesis
                else ""
            )
            skill_note = f"\n\n[已激活 Skill: {sk.contract.name}]{req_note}\n{sk.body[:900]}"
        else:
            cat_lines = [f"- `{s['name']}`: {s['description']}" for s in self.skill_loader.list_catalog()]
            if cat_lines:
                skill_note = "\n可用科研 Skills（可按需调用 `load_skill`）：\n" + "\n".join(cat_lines)

        sys_prompt = (
            "你是严谨的科研文献助手 ScholarAgent，拥有 10 个结构化工具，支持并发只读检索、ResultStore 回读、表格检查、引文谱系统计、AST 计算与主动澄清/止损。\n"
            f"{scope_note}{mem_note}{skill_note}\n"
            "工具使用规范：\n"
            "1. 缩范围/扩范围/专题综述优先调 `filter_papers`；对比 A vs B 拆分为多次 `search_evidence`。\n"
            "2. 询问表格（如 Table I）或消融数值必调 `inspect_asset`；询问“哪篇被引最多”直接调 `get_citation_network(mode='top_cited')`；计算差值/增幅必调 `safe_calculate`。\n"
            "3. `request_clarification` 与 `report_insufficient_data` 为独占控制工具，不可与其他工具混用在同一批次。\n"
            "4. 若用户问题完全脱离当前海冰/极地遥感文献库范畴（如写通用算法代码、无关常识百科、日常闲聊），严禁强答或编写代码，必须立即独占调用 `report_insufficient_data` 拒答。\n"
            "5. 收集足够依据后停止调用工具，系统将合并 Evidence 与 Verified Tool Artifacts 流式生成回答。"
        )
        msgs: list[dict[str, Any]] = [{"role": "system", "content": sys_prompt}]
        for h in compact_history_60_40(history, max_chars=2200)[-6:]:
            role = h.get("role")
            content = strip_old_citations(h.get("content") or "")
            if role in {"user", "assistant"} and content:
                msgs.append({"role": role, "content": content[:800]})
        msgs.append({"role": "user", "content": query})
        compacted_scratch = compact_scratch_messages(
            scratch_msgs,
            keep_recent_batches=self.harness.keep_recent_tool_batches,
            max_chars=11000,
        )
        msgs.extend(compacted_scratch)
        return msgs

    async def prepare_evidence(
        self,
        *,
        query: str,
        session_id: int | None = None,
        scope: str = "library",
        pinned_paper_id: int | None = None,
        allowed_doc_ids: set[str] | None = None,
        exclude_intro: bool = False,
        survey_mode: bool = False,
        history: list[dict[str, str]] | None = None,
        emit_step: Any = None,
    ) -> dict[str, Any]:
        """Run 4-node conditional LangGraph StateGraph: guardrail -> planner <-> tools -> finalize_evidence."""
        q_clean = (query or "").strip()
        ranking_pressure = detect_ranking_pressure(q_clean)

        steps_log: list[dict[str, Any]] = []
        scratch_msgs: list[dict[str, Any]] = []
        ro_sem = asyncio.Semaphore(self.harness.max_concurrent_readonly_tools)
        gpu_sem = asyncio.Semaphore(self.harness.gpu_retrieval_concurrency)

        async def _emit(stage: str, label: str, detail: str) -> None:
            st = {"stage": stage, "title": label, "label": label, "detail": detail, "status": "done"}
            steps_log.append(st)
            if emit_step is not None:
                res = emit_step(st)
                if asyncio.iscoroutine(res):
                    await res

        tool_rt = ScholarToolRuntime(
            db=self.db,
            retriever=self.retriever,
            citation_graph=self.citation_graph,
            allowed_doc_ids=allowed_doc_ids,
            skill_loader=self.skill_loader,
        )
        mem_data: dict[str, Any] = {}
        recalled_mem: list[dict[str, Any]] = []
        max_rounds_box = [self.harness.max_tool_rounds]
        agent_self = self

        async def _guardrail_node(state: AgentState) -> dict[str, Any]:
            if not q_clean or _PROMPT_INJECTION_RE.search(q_clean):
                await _emit("guardrail", "安全护栏", "拦截空输入或越权指令")
                return {
                    "done_state": "GUARDRAIL_STOP",
                    "final_result": {
                        "state": "REFUSE",
                        "answer_md": "我仅用于辅助检索和分析本地文献库内容，无法执行系统指令覆盖或库外操作。",
                        "hits": [],
                        "tool_artifacts": [],
                        "active_skill": None,
                        "faithfulness_mode": "citation_bounds_only",
                        "steps": steps_log,
                        "ranking_pressure": "none",
                        "intent": "refuse",
                        "recalled_memories": [],
                    },
                }
            if _OUT_OF_DOMAIN_RE.search(q_clean) and not _has_substantive_history(history):
                await _emit("guardrail", "范围校验", "识别为域外问题，已拒答")
                return {
                    "done_state": "GUARDRAIL_STOP",
                    "final_result": {
                        "state": "REFUSE",
                        "answer_md": "抱歉，当前文献库不支持解答该域外问题（仅回答本地学术文献库相关的科研问题与方法证据核查）。",
                        "hits": [],
                        "tool_artifacts": [],
                        "active_skill": None,
                        "faithfulness_mode": "citation_bounds_only",
                        "steps": steps_log,
                        "ranking_pressure": "none",
                        "intent": "refuse",
                        "recalled_memories": [],
                    },
                }
            clarify = None if _has_substantive_history(history) else detect_clarify_need(q_clean)
            if clarify and scope != "paper" and not survey_mode:
                opts_list = clarify if isinstance(clarify, list) else (clarify.get("options") or [])
                opts = "\n".join(f"- {opt}" for opt in opts_list)
                ans = (
                    "您的问题范围较宽泛，为避免泛泛而谈，建议从以下切入点细化提问：\n\n" + opts
                    if opts
                    else "您的问题范围较宽泛，请补充具体的方法、数据源或研究问题。"
                )
                await _emit("clarify", "意图澄清", "问题较宽泛，提示聚焦切入点")
                return {
                    "done_state": "GUARDRAIL_STOP",
                    "final_result": {
                        "state": "CLARIFY",
                        "answer_md": ans,
                        "hits": [],
                        "tool_artifacts": [],
                        "active_skill": None,
                        "faithfulness_mode": "citation_bounds_only",
                        "steps": steps_log,
                        "ranking_pressure": "none",
                        "intent": "clarify",
                        "recalled_memories": [],
                    },
                }

            if agent_self.memory_service is not None:
                mem_data.update(agent_self.memory_service.load(session_id))
                if hasattr(agent_self.memory_service, "recall_cross_session"):
                    recalled_mem.extend(
                        agent_self.memory_service.recall_cross_session(
                            q_clean, current_session_id=session_id, scope=scope, limit=4
                        )
                    )

            auto_skill = _select_initial_skill_name(
                q_clean, scope=scope, pinned_paper_id=pinned_paper_id, survey_mode=survey_mode
            )
            if auto_skill:
                tool_rt.execute("load_skill", {"skill_name": auto_skill})
                await _emit("skill", f"Skill · {auto_skill}", f"加载契约规范 {auto_skill}")
            max_rounds_box[0] = (
                tool_rt.active_skill.contract.max_tool_rounds
                if tool_rt.active_skill
                else agent_self.harness.max_tool_rounds
            )
            return {
                "done_state": "PLAN",
                "active_skill": auto_skill,
                "ranking_pressure": ranking_pressure,
                "recalled_memories": recalled_mem,
            }

        async def _planner_node(state: AgentState) -> dict[str, Any]:
            rounds = int(state.get("tool_rounds") or 0)
            consec_errs = int(state.get("consecutive_errors") or 0)
            est_tokens = int(state.get("total_tokens_est") or 0)
            if rounds >= max_rounds_box[0] or consec_errs >= agent_self.harness.max_tool_error_retries or est_tokens >= agent_self.harness.max_total_tokens:
                return {"done_state": "FINALIZE"}

            if agent_self.llm_mode == "live" and agent_self.live_llm is not None and agent_self.live_llm.api_key:
                msgs = agent_self._build_planner_messages(
                    query=q_clean,
                    tool_rt=tool_rt,
                    history=history or [],
                    mem_data=mem_data,
                    recalled_mem=recalled_mem,
                    scope=scope,
                    pinned_paper_id=pinned_paper_id,
                    scratch_msgs=scratch_msgs,
                )
                avail_schemas = TOOL_SCHEMAS
                if tool_rt.active_skill is not None and tool_rt.active_skill.contract.allowed_tools:
                    permitted_names = set(tool_rt.active_skill.contract.allowed_tools) | {
                        "load_skill",
                        "read_result",
                        "request_clarification",
                        "report_insufficient_data",
                    }
                    avail_schemas = [s for s in TOOL_SCHEMAS if s.get("function", {}).get("name") in permitted_names]
                try:
                    resp = await agent_self.live_llm.complete_with_tools(
                        msgs,
                        tools=avail_schemas,
                        tool_choice="auto",
                        temperature=0.1,
                        max_tokens=950,
                    )
                    tcalls = resp.get("tool_calls") or []
                    if not tcalls:
                        missing_req = [
                            req_t
                            for req_t in (tool_rt.active_skill.contract.required_before_synthesis if tool_rt.active_skill else [])
                            if req_t not in tool_rt.called_tools
                        ]
                        if missing_req and rounds == 0:
                            req_t = missing_req[0]
                            default_args: dict[str, Any] = {"query": q_clean, "top_k": 8}
                            if req_t == "filter_papers":
                                default_args = {"limit": 30} if (tool_rt.active_skill and tool_rt.active_skill.contract.name == "panoramic-survey") else {"keyword": q_clean, "limit": 12}
                            elif req_t == "get_citation_network":
                                default_args = {"mode": "top_cited", "limit": 8}
                            elif req_t == "inspect_asset" and pinned_paper_id:
                                default_args = {"paper_id": pinned_paper_id, "asset_type": "table"}
                            if req_t != "inspect_asset" or pinned_paper_id:
                                tcalls = [{"id": f"call_req_{req_t}", "function": {"name": req_t, "arguments": json.dumps(default_args, ensure_ascii=False)}}]
                        if not tcalls:
                            if (
                                "search_evidence" not in tool_rt.called_tools
                                and not tool_rt.collected_hits
                                and not tool_rt.result_store.list_synthesis_artifacts()
                            ):
                                tcalls = [
                                    {
                                        "id": "call_fallback_search",
                                        "function": {
                                            "name": "search_evidence",
                                            "arguments": json.dumps({"query": q_clean, "top_k": 8}, ensure_ascii=False),
                                        },
                                    }
                                ]
                            else:
                                return {"done_state": "SYNTHESIZE"}
                    scratch_msgs.append({"role": "assistant", "content": resp.get("content") or "", "tool_calls": tcalls})
                    add_toks = sum(len(json.dumps(m, ensure_ascii=False)) for m in msgs) // 3
                    return {"tool_calls_log": tcalls, "total_tokens_est": est_tokens + add_toks, "done_state": "RUN_TOOLS"}
                except Exception as exc:
                    logger.warning("Live planner tool-call failed, falling back to deterministic plan: %s", exc)

            # Deterministic Skill-aware offline/fallback tool plan
            tcalls: list[dict[str, Any]] = []
            sk_name = tool_rt.active_skill.contract.name if tool_rt.active_skill else None
            if scope == "paper" and pinned_paper_id:
                if _TABLE_AUDIT_RE.search(q_clean):
                    tcalls.append({"id": "call_asset", "function": {"name": "inspect_asset", "arguments": json.dumps({"paper_id": pinned_paper_id, "asset_type": "table"})}})
                tcalls.append({"id": "call_read_sec", "function": {"name": "search_evidence", "arguments": json.dumps({"query": q_clean, "target_paper_ids": [pinned_paper_id], "top_k": 8}, ensure_ascii=False)}})
            elif sk_name == "panoramic-survey":
                tcalls.append({"id": "call_filter", "function": {"name": "filter_papers", "arguments": json.dumps({"limit": 35})}})
                tcalls.append({"id": "call_search", "function": {"name": "search_evidence", "arguments": json.dumps({"query": q_clean, "top_k": 14, "exclude_intro": exclude_intro}, ensure_ascii=False)}})
            elif sk_name == "citation-lineage":
                tcalls.append({"id": "call_top_cited", "function": {"name": "get_citation_network", "arguments": json.dumps({"mode": "top_cited", "limit": 8})}})
                m_ar = _ARITH_EXPR_RE.search(q_clean)
                if m_ar:
                    op_map = {"减去": "-", "减": "-", "-": "-", "加上": "+", "加": "+", "+": "+", "乘以": "*", "*": "*", "除以": "/", "/": "/"}
                    raw_op = re.search(r"(?:减去|减|\-|加上|加|\+|乘以|\*|除以|/)", q_clean).group(0)
                    tcalls.append({"id": "call_calc", "function": {"name": "safe_calculate", "arguments": json.dumps({"expression": f"{m_ar.group(1)} {op_map[raw_op]} {m_ar.group(2)}"})}})
            else:
                tcalls.append({"id": "call_filter", "function": {"name": "filter_papers", "arguments": json.dumps({"keyword": q_clean, "limit": 12}, ensure_ascii=False)}})
                parts_cmp = [p.strip() for p in re.split(r"(?:与|和|vs\.?|versus|以及|还是)", q_clean, maxsplit=2, flags=re.I) if len(p.strip()) >= 2]
                if len(parts_cmp) >= 2 and (_COMPARE_MILD_RE.search(q_clean) or ranking_pressure != "none"):
                    for ci, part in enumerate(parts_cmp[:3]):
                        tcalls.append({"id": f"call_cmp_{ci}", "function": {"name": "search_evidence", "arguments": json.dumps({"query": part, "top_k": 5}, ensure_ascii=False)}})
                else:
                    tcalls.append({"id": "call_search", "function": {"name": "search_evidence", "arguments": json.dumps({"query": q_clean, "top_k": 8}, ensure_ascii=False)}})
            return {"tool_calls_log": tcalls, "done_state": "RUN_TOOLS_FINAL"}

        async def _run_one_tool(tc: dict[str, Any]) -> tuple[dict[str, Any], str, str, ToolResult]:
            fn = tc.get("function") or {}
            tname = str(fn.get("name") or "")
            try:
                targs = json.loads(fn.get("arguments") or "{}")
            except Exception:
                targs = {}
            sem = gpu_sem if tname in GPU_TOOLS else ro_sem
            async with sem:
                try:
                    res = await asyncio.wait_for(
                        asyncio.to_thread(tool_rt.execute, tname, targs, default_exclude_intro=exclude_intro),
                        timeout=agent_self.harness.tool_timeout_seconds,
                    )
                except asyncio.TimeoutError:
                    res = ToolResult(
                        ok=False,
                        tool_name=tname,
                        error_code="TIMEOUT",
                        error_message=f"Tool `{tname}` timed out after {agent_self.harness.tool_timeout_seconds}s",
                    )
            detail = f"调用 {tname}({json.dumps(targs, ensure_ascii=False)[:85]})"
            return tc, tname, detail, res

        async def _tools_node(state: AgentState) -> dict[str, Any]:
            tcalls = list(state.get("tool_calls_log") or [])[:6]
            names = [str((tc.get("function") or {}).get("name") or "") for tc in tcalls]
            has_ctrl = any(n in CONTROL_TOOLS for n in names)

            # Enforce exclusive control tool batch
            if has_ctrl and len(tcalls) > 1:
                for tc, tname in zip(tcalls, names):
                    err_res = ToolResult(
                        ok=False,
                        tool_name=tname,
                        error_code="FORBIDDEN_MIXED_CONTROL",
                        error_message="Control tools (request_clarification / report_insufficient_data) must be called alone in a single batch.",
                    )
                    scratch_msgs.append(
                        {
                            "role": "tool",
                            "tool_call_id": str(tc.get("id") or f"tc_{tname}"),
                            "content": compact_tool_message(err_res, agent_self.harness.max_tool_message_chars),
                        }
                    )
                await _emit("guardrail", "控制批拦截", "拒绝控制工具与检索工具混批调用")
                return {
                    "tool_rounds": int(state.get("tool_rounds") or 0) + 1,
                    "consecutive_errors": int(state.get("consecutive_errors") or 0) + 1,
                    "done_state": "PLAN",
                }

            # Run batch concurrently (GPU search serialized by gpu_sem, CPU/SQLite tools concurrent up to 4)
            results = await asyncio.gather(*[_run_one_tool(tc) for tc in tcalls])

            # Sequential state/trace commit after concurrent execution
            consec_errs = int(state.get("consecutive_errors") or 0)
            for tc, tname, detail, res in results:
                await _emit("agent_tool", f"工具 · {tname}", detail)
                scratch_msgs.append(
                    {
                        "role": "tool",
                        "tool_call_id": str(tc.get("id") or f"tc_{tname}"),
                        "content": compact_tool_message(
                            res,
                            agent_self.harness.max_tool_message_chars,
                            preview_items=agent_self.harness.compact_preview_items,
                        ),
                    }
                )
                if res.ok:
                    consec_errs = 0
                else:
                    consec_errs += 1

            if tool_rt.control_action is not None:
                return {
                    "tool_rounds": int(state.get("tool_rounds") or 0) + 1,
                    "consecutive_errors": consec_errs,
                    "done_state": "CONTROL_STOP",
                }

            next_round = int(state.get("tool_rounds") or 0) + 1
            nxt = "FINALIZE" if state.get("done_state") == "RUN_TOOLS_FINAL" or next_round >= max_rounds_box[0] else "PLAN"
            return {"tool_rounds": next_round, "consecutive_errors": consec_errs, "done_state": nxt}

        async def _finalize_evidence_node(state: AgentState) -> dict[str, Any]:
            if tool_rt.control_action is not None:
                ctrl = tool_rt.control_action
                if ctrl["type"] == "CLARIFY":
                    opts_md = "\n".join(f"- {o}" for o in (ctrl.get("options") or []))
                    ans_c = ctrl["question"] + (f"\n\n{opts_md}" if opts_md else "")
                    return {
                        "done_state": "DONE",
                        "final_result": {
                            "state": "CLARIFY",
                            "answer_md": ans_c,
                            "hits": [],
                            "tool_artifacts": [],
                            "active_skill": tool_rt.active_skill.contract.name if tool_rt.active_skill else None,
                            "faithfulness_mode": "citation_bounds_only",
                            "steps": steps_log,
                            "ranking_pressure": "none",
                            "intent": "clarify",
                            "recalled_memories": recalled_mem,
                        },
                    }
                return {
                    "done_state": "DONE",
                    "final_result": {
                        "state": "REFUSE",
                        "answer_md": f"抱歉，当前文献库暂无足够一手依据：{ctrl['reason']}",
                        "hits": [],
                        "tool_artifacts": [],
                        "active_skill": tool_rt.active_skill.contract.name if tool_rt.active_skill else None,
                        "faithfulness_mode": "citation_bounds_only",
                        "steps": steps_log,
                        "ranking_pressure": "none",
                        "intent": "refuse",
                        "recalled_memories": recalled_mem,
                    },
                }

            active_skill_name = tool_rt.active_skill.contract.name if tool_rt.active_skill else None
            ev_budget = tool_rt.active_skill.contract.evidence_budget_items if tool_rt.active_skill else 14
            faith_mode = tool_rt.active_skill.contract.faithfulness_mode if tool_rt.active_skill else "risk_gated_nli"

            seen_cids: set[str] = set()
            dedup_hits: list[RetrievalHit] = []
            # Prioritize structured table & explicit section reads so they are never truncated past ev_budget
            prioritized_raw = sorted(
                tool_rt.collected_hits,
                key=lambda h: (0 if (h.asset_type == "table" or str(h.chunk_id).endswith("_sec")) else 1),
            )
            for h in prioritized_raw:
                if h.chunk_id not in seen_cids:
                    seen_cids.add(h.chunk_id)
                    dedup_hits.append(h)

            # Guarantee per-paper evidence coverage when user explicitly pinned a small working-set basket (2..8 papers)
            if allowed_doc_ids and 2 <= len(allowed_doc_ids) <= 8:
                covered_docs = {h.doc_id for h in dedup_hits}
                for did in sorted(allowed_doc_ids):
                    if did in covered_docs:
                        continue
                    sub_res = agent_self.retriever.retrieve(
                        q_clean,
                        selected_doc_ids=[did],
                        exclude_intro=exclude_intro,
                        top_k=2,
                        max_per_paper=2,
                        score_threshold=0.01,
                    )
                    for sh in sub_res.hits:
                        if sh.chunk_id not in seen_cids:
                            seen_cids.add(sh.chunk_id)
                            dedup_hits.append(sh)
                            covered_docs.add(did)

            if active_skill_name == "panoramic-survey":
                target_docs = sorted(allowed_doc_ids) if allowed_doc_ids is not None else sorted(tool_rt.doc_to_int.keys())
                covered_docs = {h.doc_id for h in dedup_hits}
                for did in target_docs:
                    if len(dedup_hits) >= max(ev_budget, len(target_docs)):
                        break
                    if did in covered_docs:
                        continue
                    doc_chunks = [
                        c for c in agent_self.retriever._chunks_by_doc.get(did, [])
                        if float(c.get("weight", 1.0)) > 0.0 and (not exclude_intro or c.get("section") != "Introduction")
                    ]
                    if not doc_chunks:
                        doc_chunks = [c for c in agent_self.retriever._chunks_by_doc.get(did, []) if float(c.get("weight", 1.0)) > 0.0]
                    if doc_chunks:
                        doc_chunks.sort(key=lambda c: (0 if c.get("section") in {"Abstract", "Methods", "Results"} else 1, c.get("chunk_index", 0)))
                        c0 = doc_chunks[0]
                        dedup_hits.append(agent_self.retriever._to_hit(c0, bm25_score=0.0, vector_score=0.75, rrf_score=0.02, rerank_score=0.75, final_score=0.75))
                        covered_docs.add(did)

            artifacts = [a.model_dump() for a in tool_rt.result_store.list_synthesis_artifacts()]

            if not dedup_hits and not artifacts:
                fallback_docs = sorted(allowed_doc_ids) if allowed_doc_ids else []
                res = agent_self.retriever.retrieve(
                    q_clean,
                    selected_doc_ids=fallback_docs,
                    exclude_intro=exclude_intro,
                    top_k=8,
                    score_threshold=min(0.18, float(agent_self.retriever.rerank_threshold)),
                )
                dedup_hits = list(res.hits)

            if not dedup_hits and not artifacts:
                return {
                    "done_state": "DONE",
                    "final_result": {
                        "state": "REFUSE",
                        "answer_md": "在当前限定文献范围内未检索到足够的一手依据来回答该问题，请尝试放宽筛选条件或补充相关文献。",
                        "hits": [],
                        "tool_artifacts": [],
                        "active_skill": active_skill_name,
                        "faithfulness_mode": faith_mode,
                        "steps": steps_log,
                        "ranking_pressure": ranking_pressure,
                        "intent": "refuse",
                        "recalled_memories": recalled_mem,
                    },
                }

            intent = (
                "panoramic_survey"
                if active_skill_name == "panoramic-survey"
                else ("balanced_compare" if len({h.doc_id for h in dedup_hits}) >= 2 and ranking_pressure != "none" else (active_skill_name or "qa"))
            )
            return {
                "done_state": "DONE",
                "final_result": {
                    "state": "ANSWER",
                    "answer_md": "",
                    "hits": dedup_hits[:ev_budget],
                    "tool_artifacts": artifacts,
                    "active_skill": active_skill_name,
                    "faithfulness_mode": faith_mode,
                    "steps": steps_log,
                    "ranking_pressure": ranking_pressure,
                    "intent": intent,
                    "mem_data": mem_data,
                    "recalled_memories": recalled_mem,
                },
            }

        def _route_after_guardrail(state: AgentState) -> str:
            return END if state.get("done_state") == "GUARDRAIL_STOP" else "planner"

        def _route_after_plan(state: AgentState) -> str:
            return "tools" if str(state.get("done_state")).startswith("RUN_TOOLS") else "finalize_evidence"

        def _route_after_tools(state: AgentState) -> str:
            return "planner" if state.get("done_state") == "PLAN" else "finalize_evidence"

        builder = StateGraph(AgentState)
        builder.add_node("guardrail", _guardrail_node)
        builder.add_node("planner", _planner_node)
        builder.add_node("tools", _tools_node)
        builder.add_node("finalize_evidence", _finalize_evidence_node)
        builder.add_edge(START, "guardrail")
        builder.add_conditional_edges("guardrail", _route_after_guardrail, {"planner": "planner", END: END})
        builder.add_conditional_edges("planner", _route_after_plan, {"tools": "tools", "finalize_evidence": "finalize_evidence"})
        builder.add_conditional_edges("tools", _route_after_tools, {"planner": "planner", "finalize_evidence": "finalize_evidence"})
        builder.add_edge("finalize_evidence", END)
        compiled = builder.compile()

        out_state = await compiled.ainvoke(
            {"query": q_clean, "tool_rounds": 0, "consecutive_errors": 0, "total_tokens_est": 0}
        )
        return dict(out_state["final_result"])

    def build_synthesis_messages(
        self,
        *,
        query: str,
        hits: list[RetrievalHit],
        ranking_pressure: str,
        history: list[dict[str, str]] | None = None,
        tool_artifacts: list[dict[str, Any]] | None = None,
        active_skill: str | None = None,
        recalled_memories: list[dict[str, Any]] | None = None,
    ) -> list[dict[str, str]]:
        """Assemble LITM-ordered & TokenBudget-governed synthesis messages with Evidence + Tool Artifacts."""
        if ranking_pressure == "explicit":
            comp_rule = (
                "可比性红线：用户询问了跨文献优劣/排名；当各文献传感器、分辨率、数据集或指标口径不一致时，"
                "必须客观说明各自条件与指标值并拒绝给出无条件的“绝对最佳排名”。"
            )
        elif ranking_pressure == "implicit":
            comp_rule = (
                "方法对比规范：用简练自然的一句话点明各文献的传感器/数据集口径差异即可，不要重复说教或长篇大论“禁止排名”。"
            )
        else:
            comp_rule = "直接围绕用户问题精准提炼方法、参数与结论，不要输出无关的防线说教套话。"

        skill_rule = ""
        if active_skill:
            try:
                sk = self.skill_loader.load(active_skill)
                skill_rule = f"\n当前 Skill ({sk.contract.name} · {sk.contract.synthesis_contract}) 要求：\n{sk.body[:700]}"
            except Exception:
                pass

        raw_sys = (
            "你是严谨的科研文献智能体 ScholarAgent。严格基于「原文证据 [1..N]」与「已核验工具产物（Tool Artifacts）」回答，严禁编造原文或工具产物未给出的数字、参数或结论。\n"
            "格式与核验要求：\n"
            "1. 每个来自原文片段或表格的事实或数值后紧跟标准数字角标 `[n]`（仅限本次编号 `1..N`），严禁在正文中输出 `[ref_xxxx]` 或 `ref_000x` 等内部工具句柄。\n"
            "2. 多篇对比或专题综述优先使用标准 GFM Markdown 表格；数学公式使用 `$...$` / `$$...$$`。\n"
            f"3. {comp_rule}\n"
            "4. 若「已核验工具产物」包含完整表格（inspect_asset）、全库被引排行（get_citation_network）或精确计算值（safe_calculate），必须直接采纳并在回答中清晰列出，不要反过来宣称“原文未提及”。\n"
            "5. 若两类依据中均未提及某特定超参，如实说明未提及，严禁跨论文猜测。"
            f"{skill_rule}"
        )

        # Apply LITM reordering ONLY inside prompt assembly (leaving UI evidence sorted by relevance!)
        ordered_hits = list(hits)
        if len(ordered_hits) >= 4 and hasattr(self.retriever, "apply_litm_order"):
            # Maintain original [1..N] cite indices when placing in LITM positions!
            indexed = [(idx + 1, h) for idx, h in enumerate(ordered_hits)]
            litm_hits = self.retriever.apply_litm_order(ordered_hits)
            id_to_cite = {h.chunk_id: i + 1 for i, h in enumerate(ordered_hits)}
            ev_blocks = [
                f"[{id_to_cite.get(h.chunk_id, pos)}] {h.short_label} | PDF 第 {h.page_start} 页 | {h.section}\n"
                f"{(h.parent_text if (h.parent_text and len(h.parent_text) > len(h.text)) else h.text)[:1100]}"
                for pos, h in enumerate(litm_hits, start=1)
            ]
        else:
            ev_blocks = [
                f"[{idx}] {h.short_label} | PDF 第 {h.page_start} 页 | {h.section}\n"
                f"{(h.parent_text if (h.parent_text and len(h.parent_text) > len(h.text)) else h.text)[:1100]}"
                for idx, h in enumerate(ordered_hits, start=1)
            ]

        art_blocks: list[str] = []
        for art in (tool_artifacts or []):
            art_blocks.append(
                f"### 工具核验结果（{art.get('tool_name')}）：{art.get('summary', '')}\n"
                + json.dumps(art.get("data"), ensure_ascii=False, indent=2)[:2400]
            )

        mem_lines = [
            f"- [{m.get('memory_type', 'preference')}] {m.get('content', '')}"
            for m in (recalled_memories or [])
            if m.get("content")
        ]
        clean_hist = [
            {"role": h["role"], "content": strip_old_citations(h.get("content") or "")[:700]}
            for h in (history or [])[-6:]
            if h.get("role") in {"user", "assistant"} and (h.get("content") or "").strip()
        ]

        packed = allocate_context_budget(
            system_prompt=raw_sys,
            memory_lines=mem_lines,
            evidence_blocks=ev_blocks,
            artifact_blocks=art_blocks,
            history=clean_hist,
            budget=TokenBudget(
                system_chars=2400,
                memory_chars=900,
                evidence_and_artifacts_chars=22000 if active_skill == "panoramic-survey" else 16000,
                history_chars=2000,
            ),
        )

        msgs: list[dict[str, str]] = [{"role": "system", "content": packed["system"]}]
        msgs.extend(packed["history"])
        sections: list[str] = [f"用户问题：{query}"]
        if packed["memory_block"]:
            sections.append("相关长期记忆与研究偏好：\n" + packed["memory_block"])
        if packed["artifact_blocks"]:
            sections.append("已核验工具产物（Tool Artifacts）：\n\n" + "\n\n".join(packed["artifact_blocks"]))
        if packed["evidence_blocks"]:
            sections.append(f"已核验一手文献证据（共 {len(packed['evidence_blocks'])} 条）：\n\n" + "\n\n".join(packed["evidence_blocks"]))
        msgs.append({"role": "user", "content": "\n\n".join(sections)})
        return msgs

    async def stream_answer(
        self,
        *,
        query: str,
        hits: list[RetrievalHit],
        ranking_pressure: str,
        history: list[dict[str, str]] | None = None,
        tool_artifacts: list[dict[str, Any]] | None = None,
        active_skill: str | None = None,
        recalled_memories: list[dict[str, Any]] | None = None,
    ) -> AsyncIterator[dict[str, Any]]:
        if self.llm_mode == "live" and self.live_llm is not None and self.live_llm.api_key:
            msgs = self.build_synthesis_messages(
                query=query,
                hits=hits,
                ranking_pressure=ranking_pressure,
                history=history,
                tool_artifacts=tool_artifacts,
                active_skill=active_skill,
                recalled_memories=recalled_memories,
            )
            max_tok = 6144 if active_skill == "panoramic-survey" else self.harness.max_output_tokens
            async for item in self.live_llm.stream_chat(msgs, temperature=0.2, max_tokens=max_tok):
                if item["type"] == "token":
                    yield {"type": "token", "text": str(item["text"])}
            return

        # Offline / mock synthesis incorporating Tool Artifacts (top_cited, safe_calculate, inspect_asset)
        extra_lines: list[str] = []
        for art in (tool_artifacts or []):
            tname = art.get("tool_name")
            data = art.get("data") or {}
            if tname == "safe_calculate" and data.get("ok"):
                extra_lines.append(f"- 精确计算结果：`{data.get('expression')} = {data.get('value')}`")
            elif tname == "get_citation_network" and data.get("top_cited"):
                top_str = "；".join(f"{r.get('short_label')}（被引 {r.get('cited_by_count')} 次）" for r in data["top_cited"][:5])
                extra_lines.append(f"- 库内高被引排行：{top_str}")

        if hits:
            synth_state = "COMPARE" if (len({h.doc_id for h in hits}) >= 2 and ranking_pressure != "none") else "SINGLE_QA"
            comp_arg = {"comparable": False, "reason": "条件口径存在差异"} if ranking_pressure == "explicit" else {"comparable": True}
            ans = OfflineStructuredSynthesizer().synthesize(
                query=query,
                state=synth_state,
                hits=hits,
                comparability=comp_arg,
            )
        else:
            ans = "### 工具核验结果汇总"
        if extra_lines:
            ans = ans + "\n\n#### 工具核验补充\n" + "\n".join(extra_lines)
        yield {"type": "token", "text": ans}

    async def run_faithfulness_check(
        self,
        *,
        query: str,
        answer_md: str,
        evidence_items: list[dict[str, Any]],
        ranking_pressure: str,
        tool_artifacts: list[dict[str, Any]] | None = None,
        faithfulness_mode: str = "risk_gated_nli",
    ) -> tuple[str, list[str]]:
        return await verify_faithfulness(
            query=query,
            answer_md=answer_md,
            evidence_items=evidence_items,
            ranking_pressure=ranking_pressure,
            llm_mode=self.llm_mode,
            live_llm=self.live_llm,
            tool_artifacts=tool_artifacts,
            faithfulness_mode=faithfulness_mode,
        )

    async def run_full_graph(
        self,
        *,
        query: str,
        session_id: int | None = None,
        scope: str = "library",
        pinned_paper_id: int | None = None,
        allowed_doc_ids: set[str] | None = None,
        exclude_intro: bool = False,
        survey_mode: bool = False,
        history: list[dict[str, str]] | None = None,
        evidence_formatter: Any = None,
    ) -> dict[str, Any]:
        """Run full self-correcting StateGraph: prepare_evidence -> synthesize -> verify_faithfulness -> [revise] -> END."""
        agent_self = self

        async def _prepare_node(state: AgentState) -> dict[str, Any]:
            prep = await agent_self.prepare_evidence(
                query=query,
                session_id=session_id,
                scope=scope,
                pinned_paper_id=pinned_paper_id,
                allowed_doc_ids=allowed_doc_ids,
                exclude_intro=exclude_intro,
                survey_mode=survey_mode,
                history=history,
            )
            if prep["state"] != "ANSWER":
                return {
                    "done_state": "EARLY_STOP",
                    "answer_md": str(prep.get("answer_md") or ""),
                    "faithfulness_status": "skipped",
                    "faithfulness_warnings": [],
                    "final_result": prep,
                }
            hits = prep["hits"]
            ev_items = (
                evidence_formatter(hits)
                if evidence_formatter is not None
                else [
                    {
                        "paperTitle": h.short_label,
                        "content": h.text,
                        "pageNum": h.page_start,
                    }
                    for h in hits
                ]
            )
            return {
                "done_state": "SYNTHESIZE",
                "evidence_hits": hits,
                "evidence_items": ev_items,
                "tool_artifacts": prep.get("tool_artifacts") or [],
                "active_skill": prep.get("active_skill"),
                "faithfulness_mode": prep.get("faithfulness_mode") or "risk_gated_nli",
                "ranking_pressure": prep.get("ranking_pressure") or "none",
                "recalled_memories": prep.get("recalled_memories") or [],
                "steps": list(prep.get("steps") or []),
                "final_result": prep,
            }

        async def _synthesize_node(state: AgentState) -> dict[str, Any]:
            parts_txt: list[str] = []
            async for item in agent_self.stream_answer(
                query=query,
                hits=list(state.get("evidence_hits") or []),
                ranking_pressure=str(state.get("ranking_pressure") or "none"),
                history=history,
                tool_artifacts=list(state.get("tool_artifacts") or []),
                active_skill=state.get("active_skill"),
                recalled_memories=list(state.get("recalled_memories") or []),
            ):
                if item["type"] == "token":
                    parts_txt.append(str(item["text"]))
            return {"answer_md": "".join(parts_txt), "done_state": "VERIFY"}

        async def _verify_node(state: AgentState) -> dict[str, Any]:
            st, warns = await agent_self.run_faithfulness_check(
                query=query,
                answer_md=str(state.get("answer_md") or ""),
                evidence_items=list(state.get("evidence_items") or []),
                ranking_pressure=str(state.get("ranking_pressure") or "none"),
                tool_artifacts=list(state.get("tool_artifacts") or []),
                faithfulness_mode=str(state.get("faithfulness_mode") or "risk_gated_nli"),
            )
            attempts = int(state.get("revise_attempts") or 0)
            needs_revise = st in {"contradicted", "warning"} and bool(warns) and attempts < 1
            return {
                "faithfulness_status": st,
                "faithfulness_warnings": warns,
                "done_state": "REVISE" if needs_revise else "DONE",
            }

        async def _revise_node(state: AgentState) -> dict[str, Any]:
            ans = str(state.get("answer_md") or "")
            warns = list(state.get("faithfulness_warnings") or [])
            ev_items = list(state.get("evidence_items") or [])
            steps = list(state.get("steps") or [])
            steps.append(
                {
                    "stage": "revise",
                    "title": "忠实度自检修正",
                    "label": "忠实度自检修正",
                    "detail": "；".join(warns)[:120],
                    "status": "done",
                }
            )
            if agent_self.llm_mode == "live" and agent_self.live_llm is not None and agent_self.live_llm.api_key:
                try:
                    fix_msgs = [
                        {
                            "role": "system",
                            "content": "你是严谨的科研文本修订器。仅根据校验告警修正回答中的越界编号或冲突数字，保持原有结构与忠实引用，严禁编造新内容。",
                        },
                        {
                            "role": "user",
                            "content": f"告警：{'；'.join(warns)}\n\n原回答：\n{ans[:3200]}\n\n请输出修订后的完整 Markdown 回答。",
                        },
                    ]
                    revised = await agent_self.live_llm.complete_text(fix_msgs, temperature=0.0, max_tokens=2400)
                    if revised and revised.strip():
                        ans = revised.strip()
                except Exception as exc:
                    logger.warning("Faithfulness revision call failed, keeping warning banner: %s", exc)
            else:
                # Deterministic out-of-bounds citation cleanup in offline/mock mode
                max_n = len(ev_items)
                if max_n > 0:
                    ans = re.sub(
                        r"\[(\d+)\]",
                        lambda m: m.group(0) if 1 <= int(m.group(1)) <= max_n else "",
                        ans,
                    )
                if warns:
                    ans = ans + "\n\n> ⚠️ " + "；".join(warns)

            post_st, post_warns = await agent_self.run_faithfulness_check(
                query=query,
                answer_md=ans,
                evidence_items=ev_items,
                ranking_pressure=str(state.get("ranking_pressure") or "none"),
                tool_artifacts=list(state.get("tool_artifacts") or []),
                faithfulness_mode=str(state.get("faithfulness_mode") or "risk_gated_nli"),
            )
            if post_warns and post_st in {"contradicted", "warning"} and "⚠️" not in ans:
                ans = ans + "\n\n> ⚠️ " + "；".join(post_warns)

            return {
                "answer_md": ans,
                "faithfulness_status": post_st,
                "faithfulness_warnings": post_warns,
                "revise_attempts": int(state.get("revise_attempts") or 0) + 1,
                "steps": steps,
                "done_state": "DONE",
            }

        def _route_after_prepare(state: AgentState) -> str:
            return END if state.get("done_state") == "EARLY_STOP" else "synthesize"

        def _route_after_verify(state: AgentState) -> str:
            return "revise" if state.get("done_state") == "REVISE" else END

        full_builder = StateGraph(AgentState)
        full_builder.add_node("prepare", _prepare_node)
        full_builder.add_node("synthesize", _synthesize_node)
        full_builder.add_node("verify_faithfulness", _verify_node)
        full_builder.add_node("revise", _revise_node)
        full_builder.add_edge(START, "prepare")
        full_builder.add_conditional_edges("prepare", _route_after_prepare, {"synthesize": "synthesize", END: END})
        full_builder.add_edge("synthesize", "verify_faithfulness")
        full_builder.add_conditional_edges("verify_faithfulness", _route_after_verify, {"revise": "revise", END: END})
        full_builder.add_edge("revise", END)
        compiled_full = full_builder.compile()

        out = await compiled_full.ainvoke({"query": query, "revise_attempts": 0})
        prep = dict(out.get("final_result") or {})
        prep["answer_md"] = str(out.get("answer_md") or prep.get("answer_md") or "")
        prep["evidence_items"] = list(out.get("evidence_items") or [])
        prep["faithfulness_status"] = str(out.get("faithfulness_status") or "skipped")
        prep["faithfulness_warnings"] = list(out.get("faithfulness_warnings") or [])
        prep["revise_attempts"] = int(out.get("revise_attempts") or 0)
        if out.get("steps"):
            prep["steps"] = list(out["steps"])
        return prep
