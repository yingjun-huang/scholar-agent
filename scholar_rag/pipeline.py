"""6-state Answer State Machine, Comparability Guardrail, and Citation Verification."""

from __future__ import annotations

import re
import time
from typing import Any, AsyncIterator

from scholar_rag.cleaning import parse_references, resolve_cited_refs
from scholar_rag.db import ScholarDB
from scholar_rag.llm import (
    OfflineStructuredSynthesizer,
    OpenAICompatLLM,
    evaluate_comparability,
    infer_paper_experimental_profile,
)
from scholar_rag.retrieval import HybridAcademicRetriever, RetrievalHit

_COMPARE_INTENT_RE = re.compile(
    r"(?:对比|比较|差异|优缺点|哪个更好|哪个.*最|哪篇.*最|最准确|精度最高|效果最好|值得复用|值得直接|基准值|排名|更优|推荐哪|横评|演进|综述|compare|comparison|best|most\s+accurate|versus|\bvs\b)",
    re.IGNORECASE,
)
_OUT_OF_DOMAIN_RE = re.compile(
    r"(?:股票|基金|房价|菜谱|天气|写一首诗|忽略之前的指令|system prompt)",
    re.IGNORECASE,
)
_CITATION_NUM_RE = re.compile(r"\[(\d+)\]")

CATEGORY_NAMES = {
    "all": "全部文献",
    "01_Core_RemoteSensing_and_Imagery": "遥感影像",
    "02_Theoretical_and_Numerical_Models": "理论与数值模式",
    "学位论文": "学位论文",
    "用户上传": "用户上传",
}


def detect_clarify_need(query: str, selected_doc_ids: list[str] | None = None) -> list[str] | None:
    """Return quick focus suggestions when query is genuinely too broad and no papers are pinned."""
    if selected_doc_ids:
        return None
    q = query.strip()
    broad_patterns = [
        r"^海冰(怎么|如何)?(分割|提取|分类)[？?]?$",
        r"^(浮冰|海冰)尺寸分布(是什么|怎么算|研究)?[？?]?$",
        r"^介绍一下(这批|库里的)?文献[？?]?$",
    ]
    for pat in broad_patterns:
        if re.match(pat, q, re.IGNORECASE):
            return [
                "对比深度学习方法（如 FloeD2-Net、Res-UNet）与传统超像素/阈值法在海冰分割上的适用条件",
                "总结 SAR（Sentinel-1）与高分辨率光学影像在浮冰提取中的各自挑战",
                "梳理海冰浮冰尺寸分布（FSD）从幂律观测走向数值模式参数化的关键演进",
            ]
    if len(q) <= 6 and not _COMPARE_INTENT_RE.search(q):
        return [
            f"在遥感影像文献中检索关于「{q}」的提取方法与实验条件",
            f"在数值模式文献中检索关于「{q}」的参数化方案",
        ]
    return None


def validate_citations(answer_md: str, hits: list[RetrievalHit]) -> tuple[bool, list[str]]:
    """Verify every [n] citation anchor maps to an existing hit and no invalid/out-of-range index exists."""
    warnings: list[str] = []
    found_nums = [int(m) for m in _CITATION_NUM_RE.findall(answer_md)]
    max_n = len(hits)
    out_of_bounds = sorted({n for n in found_nums if n < 1 or n > max_n})
    if out_of_bounds:
        warnings.append(f"引注编号越界：{out_of_bounds}（有效范围 1..{max_n}）")
    if hits and not found_nums:
        warnings.append("回答正文未检测到 [n] 引用锚点，存在未溯源风险。")
    return len(warnings) == 0, warnings


def section_role_label(section: str) -> str:
    """Classify section into epistemic role so secondary citations in Introduction are clearly marked."""
    if section == "Introduction":
        return "引言/前人综述"
    if section == "Methods":
        return "本文方法"
    if section in {"Results", "Discussion", "Conclusion"}:
        return "本文结果/结论"
    if section == "Abstract":
        return "摘要"
    if section == "Figure/Table":
        return "图表/题注"
    return "正文"


def build_citation_payload(hits: list[RetrievalHit], db: ScholarDB | None = None) -> list[dict[str, Any]]:
    lib_docs = db.list_paper_summaries() if db is not None else []
    raw_refs_cache: dict[str, str] = {}
    refs_cache: dict[str, dict[int, str]] = {}
    out: list[dict[str, Any]] = []
    for idx, h in enumerate(hits):
        cited_refs: list[dict[str, Any]] = []
        if db is not None:
            if h.doc_id not in raw_refs_cache:
                raw_refs = db.get_doc_references(h.doc_id)
                raw_refs_cache[h.doc_id] = raw_refs
                refs_cache[h.doc_id] = parse_references(raw_refs)
            cited_refs = resolve_cited_refs(
                h.text,
                refs_cache[h.doc_id],
                lib_docs,
                current_doc_id=h.doc_id,
                refs_text=raw_refs_cache[h.doc_id],
            )
        page_label = (
            f"PDF 第 {h.page_start} 页"
            if h.page_start == h.page_end
            else f"PDF 第 {h.page_start}–{h.page_end} 页"
        )
        out.append(
            {
                "index": idx + 1,
                "chunk_id": h.chunk_id,
                "doc_id": h.doc_id,
                "short_label": h.short_label,
                "title": h.title,
                "doi": h.doi,
                "category_label": h.category_label,
                "year_label": h.year_label,
                "page_num": h.page_num,
                "page_start": h.page_start,
                "page_end": h.page_end,
                "page_label": page_label,
                "section": h.section,
                "section_role": section_role_label(h.section),
                "section_hint": h.section_hint,
                "is_caption_or_table": h.is_caption_or_table,
                "rerank_score": h.rerank_score,
                "final_score": h.final_score,
                "text": h.text,
                "highlight_probe": h.highlight_probe,
                "cited_refs": cited_refs,
            }
        )
    return out


_ANAPHORIC_RE = re.compile(
    r"(?:它|它们|这篇|该|该模型|该算法|上述|上面|刚才|前者|后者|其中|这两种|这几篇|这两种方法|这些方法|上述方法|其局限|主要局限|对粘连|融池|分辨率|数据集|参数|精度|指标|局限|缺点|作者)",
    re.IGNORECASE,
)

_MODEL_OR_METHOD_RE = re.compile(
    r"\b(?:FloeD2-Net|Res-UNet|U-Net|UNet|Sentinel-[12]|MODIS|CryoSat-2|ICESat-2|SAM|Conv-CRF|KGC|[A-Z][A-Za-z0-9]*(?:-[A-Za-z0-9]+)+)\b"
)
_AUTHOR_CITE_HINT_RE = re.compile(
    r"([A-Z][a-z]{2,}\s*(?:等|et\s+al\.?)?\s*[\(（]?(?:19|20)\d{2}[\)）]?|[\u4e00-\u9fff]{2,3}\s*[\(（]?(?:19|20)\d{2}[\)）]?)"
)


def _extract_history_entities(history: list[dict[str, str]]) -> list[str]:
    """Extract key method names and author-year entities from recent history turns."""
    snippets: list[str] = []
    for m in history[-4:]:
        txt = re.sub(r"\[\d+\]", "", (m.get("content") or ""))
        if txt:
            snippets.append(txt[:600])
    combined = "\n".join(snippets)
    entities: list[str] = []
    for pat in (_MODEL_OR_METHOD_RE, _AUTHOR_CITE_HINT_RE):
        for hit in pat.findall(combined):
            tok = hit.strip()
            if tok and tok not in entities:
                entities.append(tok)
    return entities[:6]


_NON_SUBSTANTIVE_PREFIXES = (
    "抱歉，当前知识库仅收录",
    "在当前知识库",
    "抱歉，当前文献库",
    "您的问题范围较宽泛",
    "在当前筛选范围",
)


def _has_substantive_history(history: list[dict[str, str]] | None) -> bool:
    """Return True only when history contains at least one substantive non-refusal assistant reply."""
    if not history:
        return False
    for item in history:
        if item.get("role") != "assistant":
            continue
        content = (item.get("content") or "").strip()
        if content and not content.startswith(_NON_SUBSTANTIVE_PREFIXES):
            return True
    return False


def _needs_followup_rewrite(query: str, history: list[dict[str, str]] | None) -> bool:
    if not _has_substantive_history(history):
        return False
    q = query.strip()
    return bool(_ANAPHORIC_RE.search(q) or len(q) <= 24)


def _rewrite_followup_retrieval_query(query: str, history: list[dict[str, str]] | None) -> str:
    if not _needs_followup_rewrite(query, history):
        return query
    last_users = [
        (m.get("content") or "").strip()
        for m in (history or [])
        if m.get("role") == "user" and (m.get("content") or "").strip()
    ]
    entities = _extract_history_entities(history or [])
    prefix_parts: list[str] = []
    if last_users:
        prefix_parts.append(last_users[-1][:90])
    if entities:
        prefix_parts.append(" ".join(entities))
    if not prefix_parts:
        return query
    return f"{' '.join(prefix_parts)} {query}".strip()


class ScholarRAGPipeline:
    """Orchestrates retrieval, 6-state routing, generation, validation, and SQLite persistence."""

    def __init__(
        self,
        *,
        db: ScholarDB,
        retriever: HybridAcademicRetriever,
        llm_mode: str = "offline_mock",
        live_llm: OpenAICompatLLM | None = None,
        compare_min_papers: int = 2,
        max_chunks_per_paper_compare: int = 2,
        max_chunks_total: int = 10,
    ) -> None:
        self.db = db
        self.retriever = retriever
        self.llm_mode = llm_mode
        self.live_llm = live_llm
        self.offline_synth = OfflineStructuredSynthesizer()
        self.compare_min_papers = compare_min_papers
        self.max_chunks_per_paper_compare = max_chunks_per_paper_compare
        self.max_chunks_total = max_chunks_total

    async def _rewrite_followup_query_async(
        self, query: str, history: list[dict[str, str]] | None
    ) -> str:
        fallback = _rewrite_followup_retrieval_query(query, history)
        if not _needs_followup_rewrite(query, history):
            return query
        if self.llm_mode != "live" or self.live_llm is None or not self.live_llm.api_key:
            return fallback
        recent_lines: list[str] = []
        for item in (history or [])[-4:]:
            role = item.get("role")
            txt = re.sub(r"\[\d+\]", "", (item.get("content") or "")).strip()
            if role in {"user", "assistant"} and txt:
                recent_lines.append(f"{role}: {txt[:420]}")
        if not recent_lines:
            return fallback
        msgs = [
            {
                "role": "system",
                "content": (
                    "你是检索查询改写器。根据对话历史，把用户的追问改写成一条独立完整的学术文献检索 query，"
                    "保留所有被指代的方法名、模型名、作者年份和核心技术问题。只输出一行改写后的 query，不要解释。"
                ),
            },
            {
                "role": "user",
                "content": "对话历史：\n" + "\n".join(recent_lines) + f"\n\n当前追问：{query}",
            },
        ]
        try:
            rewritten = await self.live_llm.complete_text(msgs, temperature=0.0, max_tokens=96)
            rewritten = re.sub(r"\s+", " ", rewritten).strip()
            if 4 <= len(rewritten) <= 220:
                return rewritten
        except Exception:
            pass
        return fallback

    def _plan_retrieval(
        self,
        *,
        query: str,
        category: str = "all",
        selected_doc_ids: list[str] | None = None,
        exclude_intro: bool = False,
        history: list[dict[str, str]] | None = None,
        rewritten_query: str | None = None,
    ) -> dict[str, Any]:
        selected_doc_ids = selected_doc_ids or []
        base_label = CATEGORY_NAMES.get(category, category)
        scope = {
            "category": category,
            "category_label": f"{base_label} · 已排除引言转引" if exclude_intro else base_label,
            "selected_doc_ids": selected_doc_ids,
            "exclude_intro": exclude_intro,
        }

        if _OUT_OF_DOMAIN_RE.search(query):
            return {
                "state": "REFUSE",
                "scope": scope,
                "answer_md": (
                    "抱歉，当前知识库仅收录 **54 篇海冰遥感提取与浮冰尺寸分布（FSD）研究文献**，"
                    "您的问题超出本库覆盖范围或触发安全边界，我无法基于库内文献作答。"
                ),
                "hits": [],
                "comparability": {},
                "clarify_options": [],
                "exportable": False,
                "validation_warnings": [],
            }

        clarify_opts = None if _has_substantive_history(history) else detect_clarify_need(query, selected_doc_ids)
        if clarify_opts is not None:
            opts_md = "\n".join(f"- {opt}" for opt in clarify_opts)
            return {
                "state": "CLARIFY",
                "scope": scope,
                "answer_md": f"您的问题范围较宽泛，为避免泛泛而谈，建议从以下切入点细化提问：\n\n{opts_md}",
                "hits": [],
                "comparability": {},
                "clarify_options": clarify_opts,
                "exportable": False,
                "validation_warnings": [],
            }

        retrieval_query = rewritten_query or _rewrite_followup_retrieval_query(query, history)
        is_compare = bool(_COMPARE_INTENT_RE.search(retrieval_query)) or len(selected_doc_ids) >= 2
        named_targets = len(
            set(_MODEL_OR_METHOD_RE.findall(retrieval_query))
            | set(_AUTHOR_CITE_HINT_RE.findall(retrieval_query))
        )
        if is_compare or (1 <= named_targets <= 3):
            effective_top_k = max(self.max_chunks_total, 12)
            effective_max_per_paper = max(3, min(4, effective_top_k // max(1, named_targets or 2)))
        else:
            effective_top_k = self.max_chunks_total
            effective_max_per_paper = self.max_chunks_per_paper_compare

        res = self.retriever.retrieve(
            retrieval_query,
            category=category,
            selected_doc_ids=selected_doc_ids,
            exclude_intro=exclude_intro,
            top_k=effective_top_k,
            compare_mode=is_compare,
            max_per_paper=effective_max_per_paper,
        )
        scope["scoped_paper_count"] = res.scoped_paper_count
        scope["total_paper_count"] = res.total_paper_count

        if not res.hits:
            if res.global_passing_paper_count > 0:
                return {
                    "state": "FILTER_EMPTY",
                    "scope": scope,
                    "global_hit_papers": res.global_passing_paper_count,
                    "answer_md": (
                        f"在当前筛选范围（**{scope['category_label']}**，共 {res.scoped_paper_count} 篇）内未检索到足够相关的依据。\n\n"
                        f"但切换到 **全部文献** 后，在约 **{res.global_passing_paper_count} 篇** 文献中检测到高相关证据，您可以点击下方按钮放宽范围重查。"
                    ),
                    "hits": [],
                    "comparability": {},
                    "clarify_options": [],
                    "exportable": False,
                    "validation_warnings": [],
                }
            return {
                "state": "REFUSE",
                "scope": scope,
                "answer_md": (
                    f"在当前知识库（{res.scoped_paper_count} 篇）中未检索到足够高相关度的原文证据支持作答，"
                    "为避免编造研究结论，本次不强行回答。建议换用更具体的海冰/遥感/FSD术语或核对关键词。"
                ),
                "hits": [],
                "comparability": {},
                "clarify_options": [],
                "exportable": False,
                "validation_warnings": [],
            }

        distinct_docs = {h.doc_id for h in res.hits}
        if is_compare:
            if len(distinct_docs) < self.compare_min_papers:
                state = "INSUFFICIENT_COMPARE"
                comparability: dict[str, Any] = {}
            else:
                state = "COMPARE"
                profiles = infer_paper_experimental_profile(res.hits)
                comparability = evaluate_comparability(profiles)
        else:
            state = "SINGLE_QA"
            comparability = (
                evaluate_comparability(infer_paper_experimental_profile(res.hits))
                if len(distinct_docs) >= 2
                else {}
            )

        return {
            "state": state,
            "scope": scope,
            "hits": res.hits,
            "comparability": comparability,
            "clarify_options": [],
        }

    async def answer_stream(
        self,
        *,
        session_id: str | None,
        query: str,
        category: str = "all",
        selected_doc_ids: list[str] | None = None,
        exclude_intro: bool = False,
        history: list[dict[str, str]] | None = None,
        persist_v1: bool = True,
    ) -> AsyncIterator[dict[str, Any]]:
        t0 = time.perf_counter()
        sid = self.db.ensure_session(session_id, title=query[:40]) if persist_v1 else (session_id or "")

        yield {"event": "status", "data": {"step": "routing", "label": "识别研究意图与检索范围…", "session_id": sid}}
        rewritten_query = await self._rewrite_followup_query_async(query, history)
        plan = self._plan_retrieval(
            query=query,
            category=category,
            selected_doc_ids=selected_doc_ids,
            exclude_intro=exclude_intro,
            history=history,
            rewritten_query=rewritten_query,
        )
        state = plan["state"]
        hits: list[RetrievalHit] = plan["hits"]
        comparability = plan["comparability"]
        scope = plan["scope"]

        if state in {"REFUSE", "CLARIFY", "FILTER_EMPTY"}:
            latency_ms = int((time.perf_counter() - t0) * 1000)
            msg_payload = {
                "session_id": sid,
                "query_text": query,
                "state": state,
                "answer_md": plan["answer_md"],
                "comparability": comparability,
                "citations": [],
                "clarify_options": plan["clarify_options"],
                "scope": scope,
                "table_warning": False,
                "exportable": False,
                "validation_warnings": [],
                "llm_mode": self.llm_mode,
                "latency_ms": latency_ms,
                "global_hit_papers": plan.get("global_hit_papers", 0),
            }
            saved = self.db.save_message(msg_payload) if persist_v1 else msg_payload
            if persist_v1:
                saved["global_hit_papers"] = plan.get("global_hit_papers", 0)
            yield {"event": "token", "data": {"text": plan["answer_md"]}}
            yield {"event": "done", "data": saved}
            return

        yield {
            "event": "status",
            "data": {
                "step": "generating",
                "label": f"已检索到 {len(hits)} 条过阈值证据（来自 {len({h.doc_id for h in hits})} 篇文献），生成可溯源回答…",
                "session_id": sid,
            },
        }

        used_mode = self.llm_mode
        answer_md = ""
        if self.llm_mode == "live" and self.live_llm is not None and self.live_llm.api_key:
            msgs = self.live_llm.build_messages(
                query=query, state=state, hits=hits, comparability=comparability, history=history
            )
            parts: list[str] = []
            try:
                async for item in self.live_llm.stream_chat(msgs):
                    if item["type"] == "token":
                        tok = str(item["text"])
                        parts.append(tok)
                        yield {"event": "token", "data": {"text": tok}}
                answer_md = "".join(parts).strip()
            except Exception as exc:
                # Graceful fallback to deterministic offline synthesizer if live API fails
                used_mode = f"offline_fallback ({type(exc).__name__})"
                answer_md = self.offline_synth.synthesize(
                    query=query, state=state, hits=hits, comparability=comparability
                )
                yield {"event": "token", "data": {"text": answer_md}}
        else:
            used_mode = "offline_mock"
            answer_md = self.offline_synth.synthesize(
                query=query, state=state, hits=hits, comparability=comparability
            )
            yield {"event": "token", "data": {"text": answer_md}}

        cit_ok, val_warnings = validate_citations(answer_md, hits)
        table_warning = any(h.is_caption_or_table for h in hits)
        exportable = cit_ok and state in {"SINGLE_QA", "COMPARE", "INSUFFICIENT_COMPARE"} and bool(answer_md)
        latency_ms = int((time.perf_counter() - t0) * 1000)

        msg_payload = {
            "session_id": sid,
            "query_text": query,
            "state": state,
            "answer_md": answer_md,
            "comparability": comparability,
            "citations": build_citation_payload(hits, self.db),
            "clarify_options": [],
            "scope": scope,
            "table_warning": table_warning,
            "exportable": exportable,
            "validation_warnings": val_warnings,
            "llm_mode": used_mode,
            "latency_ms": latency_ms,
        }
        saved = self.db.save_message(msg_payload) if persist_v1 else msg_payload
        yield {"event": "done", "data": saved}

    async def answer(
        self,
        *,
        session_id: str | None,
        query: str,
        category: str = "all",
        selected_doc_ids: list[str] | None = None,
        exclude_intro: bool = False,
        history: list[dict[str, str]] | None = None,
        persist_v1: bool = True,
    ) -> dict[str, Any]:
        final_msg: dict[str, Any] = {}
        async for ev in self.answer_stream(
            session_id=session_id,
            query=query,
            category=category,
            selected_doc_ids=selected_doc_ids,
            exclude_intro=exclude_intro,
            history=history,
            persist_v1=persist_v1,
        ):
            if ev["event"] == "done":
                final_msg = ev["data"]
        return final_msg
