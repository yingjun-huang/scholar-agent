"""ScholarAgent Harness tools backed by ResultStore, SkillLoader, CitationGraph & HybridRetriever."""

from __future__ import annotations

import re
from typing import Any

from scholar_rag.db import ScholarDB
from scholar_rag.graph_agent.calc import CalculationError, evaluate_safe_arithmetic
from scholar_rag.graph_agent.contracts import ToolResult
from scholar_rag.graph_agent.result_store import ResultStore
from scholar_rag.graph_agent.skill_loader import SkillLoader
from scholar_rag.pipeline import section_role_label
from scholar_rag.retrieval import HybridAcademicRetriever, RetrievalHit
from scholar_rag.citation_graph import CitationGraph

CONTROL_TOOLS: frozenset[str] = frozenset({"request_clarification", "report_insufficient_data"})
GPU_TOOLS: frozenset[str] = frozenset({"search_evidence"})
READONLY_CONCURRENT_TOOLS: frozenset[str] = frozenset(
    {"filter_papers", "read_paper_section", "inspect_asset", "get_citation_network", "safe_calculate", "load_skill", "read_result"}
)


def trim_items(items: list[dict[str, Any]], *, max_items: int = 12, max_chars_per_text: int = 750) -> list[dict[str, Any]]:
    """Bound tool output cardinality and text length so LLM context stays lean."""
    out: list[dict[str, Any]] = []
    for item in items[:max_items]:
        cp = dict(item)
        for key in ("text", "parent_text", "markdown_content", "caption"):
            if isinstance(cp.get(key), str) and len(cp[key]) > max_chars_per_text:
                cp[key] = cp[key][:max_chars_per_text].rstrip() + "…"
        out.append(cp)
    return out


TOOL_SCHEMAS: list[dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "load_skill",
            "description": "按需加载科研任务专属方法论 Skill 与运行时契约（可选：panoramic-survey, comparative-analysis, single-paper-audit, citation-lineage）。",
            "parameters": {
                "type": "object",
                "properties": {
                    "skill_name": {"type": "string", "description": "白名单内的 Skill 名称"},
                },
                "required": ["skill_name"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "filter_papers",
            "description": "按关键词、方法/数据源标签、年份区间或论文类型筛选当前文献库内的相关论文（领域无关，全库目录筛选）。",
            "parameters": {
                "type": "object",
                "properties": {
                    "keyword": {"type": "string", "description": "方法、传感器、任务或主题关键词（中英文皆可）"},
                    "year_min": {"type": "integer", "description": "起始年份（含）"},
                    "year_max": {"type": "integer", "description": "结束年份（含）"},
                    "paper_type": {"type": "string", "description": "论文类型：method | empirical | modeling | survey"},
                    "limit": {"type": "integer", "description": "返回论文数上限，默认15"},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "search_evidence",
            "description": "使用 Qdrant 语义向量 + FTS5 全文检索 + Cross-Encoder 重排检索原文段落与表格切片，可指定 target_paper_ids 子集进行分侧对比检索。",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "检索查询语句（建议中英文关键术语结合）"},
                    "target_paper_ids": {
                        "type": "array",
                        "items": {"type": "integer"},
                        "description": "限定检索的整数 paper_id 列表；为空时在允许范围全库检索",
                    },
                    "exclude_intro": {"type": "boolean", "description": "是否排除引言综述转引，只查方法/结果正文"},
                    "top_k": {"type": "integer", "description": "返回切片数，默认 6（对比场景建议 4-8）"},
                },
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "read_paper_section",
            "description": "深入精读指定单篇论文的某章节或指定页码附近的高完整性 Parent 上下文，并自动加入终答溯源证据。",
            "parameters": {
                "type": "object",
                "properties": {
                    "paper_id": {"type": "integer", "description": "目标文献整数 paper_id"},
                    "section": {"type": "string", "description": "章节名（如 Methods / Results / Conclusion / Abstract）"},
                    "page_num": {"type": "integer", "description": "目标页码（可选）"},
                },
                "required": ["paper_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "inspect_asset",
            "description": "查看指定论文提取出的结构化表格（完整 Markdown）与插图题注资产，并同步送入终答与 NLI 核查账本。",
            "parameters": {
                "type": "object",
                "properties": {
                    "paper_id": {"type": "integer", "description": "目标文献整数 paper_id"},
                    "asset_type": {"type": "string", "description": "figure 或 table，留空返回全部"},
                },
                "required": ["paper_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_citation_network",
            "description": "查询本地文献库引文图谱：当 mode='top_cited' 或未传 paper_id 时返回全库被引最多 Top-N 排行；传入 paper_id 时返回该论文的引用/被引/共被引关系。",
            "parameters": {
                "type": "object",
                "properties": {
                    "paper_id": {"type": "integer", "description": "可选：目标文献整数 paper_id"},
                    "mode": {"type": "string", "description": "paper（单篇谱系）或 top_cited（全库高被引排行）"},
                    "limit": {"type": "integer", "description": "返回数量上限，默认 10"},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "safe_calculate",
            "description": "执行精确十进制算术计算（仅支持 + - * / min max abs round），结果直接写入已核验产物账本，严禁自行心算。",
            "parameters": {
                "type": "object",
                "properties": {
                    "expression": {"type": "string", "description": "算术表达式，例如 '(98.90 - 96.32)'"},
                },
                "required": ["expression"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "read_result",
            "description": "当某条工具结果被摘要折叠时，按 result_ref 分页回读完整结构化数据。",
            "parameters": {
                "type": "object",
                "properties": {
                    "result_ref": {"type": "string", "description": "如 ref_0001"},
                    "offset": {"type": "integer"},
                    "limit": {"type": "integer"},
                },
                "required": ["result_ref"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "request_clarification",
            "description": "仅当研究问题存在明显歧义且不检索难以推进时调用，必须独占本轮工具批次。",
            "parameters": {
                "type": "object",
                "properties": {
                    "question": {"type": "string", "description": "向用户提出的聚焦澄清问题"},
                    "options": {"type": "array", "items": {"type": "string"}, "description": "2-4 个可选切入点"},
                },
                "required": ["question"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "report_insufficient_data",
            "description": "当检索完相关论文后确认库内缺少解答所需一手依据或具体参数时体面拒答，必须独占本轮工具批次。",
            "parameters": {
                "type": "object",
                "properties": {
                    "reason": {"type": "string", "description": "缺少依据的具体说明"},
                    "missing_aspects": {"type": "array", "items": {"type": "string"}},
                },
                "required": ["reason"],
            },
        },
    },
]


class ScholarToolRuntime:
    """Executes domain-agnostic tools backed by ResultStore, SkillLoader, CitationGraph & HybridRetriever."""

    def __init__(
        self,
        *,
        db: ScholarDB,
        retriever: HybridAcademicRetriever,
        citation_graph: CitationGraph | None = None,
        allowed_doc_ids: set[str] | None = None,
        skill_loader: SkillLoader | None = None,
    ) -> None:
        self.db = db
        self.retriever = retriever
        self.citation_graph = citation_graph
        self.allowed_doc_ids = set(allowed_doc_ids) if allowed_doc_ids else None
        self.skill_loader = skill_loader or SkillLoader()
        self.result_store = ResultStore()

        self.papers_by_int: dict[int, dict[str, Any]] = {}
        self.doc_to_int: dict[str, int] = {}
        for row in db.list_papers():
            pid = int(row.get("paper_id") or row.get("id") or 0)
            if pid > 0:
                self.papers_by_int[pid] = row
                self.doc_to_int[row["doc_id"]] = pid
        self.profiles = db.list_paper_profiles()
        self.collected_hits: list[RetrievalHit] = []
        self.active_skill: Any = None
        self.control_action: dict[str, Any] | None = None
        self.called_tools: set[str] = set()

    def _scope_docs(self, target_paper_ids: list[int] | None = None) -> list[str]:
        if target_paper_ids:
            docs = [self.papers_by_int[pid]["doc_id"] for pid in target_paper_ids if pid in self.papers_by_int]
            if self.allowed_doc_ids is not None:
                docs = [d for d in docs if d in self.allowed_doc_ids]
            return docs
        return sorted(self.allowed_doc_ids) if self.allowed_doc_ids is not None else []

    def _make_hit(
        self,
        p: dict[str, Any],
        *,
        chunk_id: str,
        page_num: int,
        section: str,
        asset_type: str,
        text: str,
        score: float = 0.88,
        parent_id: str = "",
    ) -> RetrievalHit:
        return RetrievalHit(
            chunk_id=chunk_id,
            doc_id=p["doc_id"],
            filename=str(p.get("filename") or ""),
            rel_path=str(p.get("rel_path") or ""),
            category=str(p.get("category") or ""),
            category_label=str(p.get("category_label") or ""),
            title=str(p.get("title") or p.get("short_label") or ""),
            authors=str(p.get("authors") or ""),
            year=p.get("year"),
            year_label=str(p.get("year_label") or "n.d."),
            short_label=str(p.get("short_label") or ""),
            doi=str(p.get("doi") or ""),
            page_num=max(1, int(page_num)),
            page_start=max(1, int(page_num)),
            page_end=max(1, int(page_num)),
            language=str(p.get("language") or "en"),
            section=section,
            section_hint=section,
            weight=1.0,
            is_caption_or_table=(asset_type == "table"),
            text=text,
            highlight_probe=text[:180],
            final_score=score,
            rerank_score=score,
            parent_id=parent_id,
            parent_text=text,
            asset_type=asset_type,
        )

    def execute(self, name: str, args: dict[str, Any], *, default_exclude_intro: bool = False) -> ToolResult:
        if not isinstance(args, dict):
            return ToolResult(ok=False, tool_name=name, error_code="INVALID_INPUT", error_message="Tool arguments must be a JSON object")
        meta_tools = {"load_skill", "read_result", "request_clarification", "report_insufficient_data"}
        if self.active_skill is not None and self.active_skill.contract.allowed_tools:
            permitted = set(self.active_skill.contract.allowed_tools) | meta_tools
            if name not in permitted:
                return ToolResult(
                    ok=False,
                    tool_name=name,
                    error_code="FORBIDDEN_BY_SKILL",
                    error_message=f"Tool `{name}` is not permitted by active skill `{self.active_skill.contract.name}` (allowed: {sorted(permitted)})",
                )
        self.called_tools.add(name)
        try:
            if name == "load_skill":
                return self._load_skill(args)
            if name == "filter_papers":
                return self._filter_papers(args)
            if name == "search_evidence":
                return self._search_evidence(args, default_exclude_intro=default_exclude_intro)
            if name == "read_paper_section":
                return self._read_paper_section(args)
            if name == "inspect_asset":
                return self._inspect_asset(args)
            if name == "get_citation_network":
                return self._get_citation_network(args)
            if name == "safe_calculate":
                return self._safe_calculate(args)
            if name == "read_result":
                return self._read_result(args)
            if name == "request_clarification":
                return self._request_clarification(args)
            if name == "report_insufficient_data":
                return self._report_insufficient_data(args)
            return ToolResult(ok=False, tool_name=name, error_code="NOT_FOUND", error_message=f"Unknown tool: {name}")
        except ValueError as exc:
            return ToolResult(ok=False, tool_name=name, error_code="INVALID_INPUT", error_message=str(exc))
        except Exception as exc:
            return ToolResult(ok=False, tool_name=name, error_code="TOOL_ERROR", error_message=f"{type(exc).__name__}: {exc}")

    def _load_skill(self, args: dict[str, Any]) -> ToolResult:
        sname = str(args.get("skill_name") or "").strip()
        loaded = self.skill_loader.load(sname)
        self.active_skill = loaded
        payload = {
            "skill_name": loaded.contract.name,
            "version": loaded.contract.version,
            "evidence_budget_items": loaded.contract.evidence_budget_items,
            "synthesis_contract": loaded.contract.synthesis_contract,
            "methodology": loaded.body,
        }
        rec = self.result_store.save(tool_name="load_skill", summary=f"激活 Skill `{sname}`", data=payload)
        return ToolResult(ok=True, tool_name="load_skill", result_ref=rec.result_ref, preview=rec.summary, data=payload)

    def _filter_papers(self, args: dict[str, Any]) -> ToolResult:
        kw = str(args.get("keyword") or "").strip().lower()
        y_min = args.get("year_min")
        y_max = args.get("year_max")
        ptype = str(args.get("paper_type") or "").strip().lower()
        limit = max(1, min(35, int(args.get("limit") or 15)))
        tokens = [t for t in re.split(r"[\s,，/|+]+", kw) if len(t) >= 2]

        matched: list[dict[str, Any]] = []
        for pid, p in sorted(self.papers_by_int.items()):
            did = p["doc_id"]
            if self.allowed_doc_ids is not None and did not in self.allowed_doc_ids:
                continue
            yr = p.get("year")
            if y_min is not None and (yr is None or int(yr) < int(y_min)):
                continue
            if y_max is not None and (yr is None or int(yr) > int(y_max)):
                continue
            prof = self.profiles.get(did, {})
            if ptype and str(prof.get("paper_type") or "").lower() != ptype:
                continue
            blob = " ".join(
                [
                    str(p.get("short_label") or ""),
                    str(p.get("title") or ""),
                    str(p.get("authors") or ""),
                    str(p.get("category_label") or ""),
                    str(prof.get("domain") or ""),
                    str(prof.get("research_problem") or ""),
                    " ".join(prof.get("methods_tags") or []),
                    " ".join(prof.get("data_sources") or []),
                    " ".join(prof.get("eval_metrics") or []),
                    " ".join(prof.get("bilingual_keywords") or []),
                ]
            ).lower()
            score = sum(1 for tok in tokens if tok in blob)
            if tokens and score == 0:
                continue
            matched.append(
                {
                    "paper_id": pid,
                    "short_label": p.get("short_label"),
                    "title": p.get("title"),
                    "year": yr,
                    "paper_type": prof.get("paper_type", "empirical"),
                    "methods_tags": prof.get("methods_tags", [])[:6],
                    "data_sources": prof.get("data_sources", [])[:5],
                    "_score": score,
                }
            )
        matched.sort(key=lambda x: (-x["_score"], -(x.get("year") or 0)))
        for m in matched:
            m.pop("_score", None)
        trimmed = trim_items(matched, max_items=limit, max_chars_per_text=300)
        data = {"count": len(matched), "papers": trimmed}
        rec = self.result_store.save(tool_name="filter_papers", summary=f"筛选出 {len(matched)} 篇相关论文", data=data)
        return ToolResult(ok=True, tool_name="filter_papers", result_ref=rec.result_ref, preview=rec.summary, data=data)

    def _search_evidence(self, args: dict[str, Any], *, default_exclude_intro: bool) -> ToolResult:
        query = str(args.get("query") or "").strip()
        if not query:
            return ToolResult(ok=False, tool_name="search_evidence", error_code="INVALID_INPUT", error_message="query must be non-empty")
        pids = [int(x) for x in (args.get("target_paper_ids") or []) if str(x).isdigit()]
        selected_docs = self._scope_docs(pids if pids else None)
        if pids and not selected_docs:
            return ToolResult(ok=False, tool_name="search_evidence", error_code="OUT_OF_SCOPE", error_message="Requested paper_ids outside current scope")
        top_k = max(1, min(14, int(args.get("top_k") or 6)))
        excl_intro = bool(args.get("exclude_intro", default_exclude_intro))
        res = self.retriever.retrieve(
            query,
            selected_doc_ids=selected_docs,
            exclude_intro=excl_intro,
            top_k=top_k,
            compare_mode=len(pids) >= 2 or "对比" in query or "compare" in query.lower(),
            max_per_paper=3 if len(pids) == 1 else 2,
            score_threshold=min(0.18, float(self.retriever.rerank_threshold)),
        )
        items: list[dict[str, Any]] = []
        src_refs: list[dict[str, Any]] = []
        for h in res.hits:
            self.collected_hits.append(h)
            pid = self.doc_to_int.get(h.doc_id, 0)
            items.append(
                {
                    "chunk_id": h.chunk_id,
                    "paper_id": pid,
                    "short_label": h.short_label,
                    "page_num": int(h.page_start),
                    "section": h.section,
                    "section_role": section_role_label(h.section),
                    "score": round(float(h.final_score or h.rerank_score or 0.0), 4),
                    "text": h.text,
                }
            )
            src_refs.append({"paper_id": pid, "short_label": h.short_label, "page_num": int(h.page_start), "chunk_id": h.chunk_id})
        data = {"count": len(items), "mode": res.mode, "hits": trim_items(items, max_items=top_k, max_chars_per_text=720)}
        rec = self.result_store.save(
            tool_name="search_evidence",
            summary=f"检索 `{query[:40]}` 命中 {len(items)} 条片段",
            data=data,
            source_refs=src_refs,
            promote_to_synthesis=False,
        )
        return ToolResult(ok=True, tool_name="search_evidence", result_ref=rec.result_ref, preview=rec.summary, data=data, source_refs=src_refs)

    def _read_paper_section(self, args: dict[str, Any]) -> ToolResult:
        pid = int(args.get("paper_id") or 0)
        p = self.papers_by_int.get(pid)
        if not p:
            return ToolResult(ok=False, tool_name="read_paper_section", error_code="NOT_FOUND", error_message=f"Paper #{pid} not found")
        if self.allowed_doc_ids is not None and p["doc_id"] not in self.allowed_doc_ids:
            return ToolResult(ok=False, tool_name="read_paper_section", error_code="OUT_OF_SCOPE", error_message=f"Paper #{pid} outside current scope")
        sec = str(args.get("section") or "").strip().lower()
        pg = args.get("page_num")

        with self.db.connection(write=False) as conn:
            rows = conn.execute(
                "SELECT parent_id, section, page_start, page_end, asset_type, text FROM parents WHERE doc_id = ? ORDER BY page_start ASC, parent_id ASC;",
                (p["doc_id"],),
            ).fetchall()
            if not rows:
                rows = conn.execute(
                    "SELECT chunk_id AS parent_id, section, page_start, page_end, asset_type, text FROM chunks WHERE doc_id = ? AND weight > 0 ORDER BY chunk_index ASC LIMIT 12;",
                    (p["doc_id"],),
                ).fetchall()

        filtered: list[dict[str, Any]] = []
        for r in rows:
            d = dict(r)
            if sec and sec not in str(d.get("section") or "").lower():
                continue
            if pg is not None and not (int(d["page_start"]) <= int(pg) <= int(d["page_end"])):
                continue
            filtered.append(d)
        if not filtered:
            filtered = [dict(r) for r in rows[:4]]

        src_refs: list[dict[str, Any]] = []
        for s_item in filtered[:4]:
            pg_s = int(s_item.get("page_start") or 1)
            par_id = str(s_item.get("parent_id") or "")
            txt = str(s_item.get("text") or "")
            self.collected_hits.append(
                self._make_hit(
                    p,
                    chunk_id=f"{par_id}_sec" if par_id else f"{p['doc_id']}_sec_p{pg_s}",
                    page_num=pg_s,
                    section=str(s_item.get("section") or "Body"),
                    asset_type=str(s_item.get("asset_type") or "text"),
                    text=txt[:1200],
                    score=0.90,
                    parent_id=par_id,
                )
            )
            src_refs.append({"paper_id": pid, "short_label": p.get("short_label"), "page_num": pg_s})

        trimmed = trim_items(filtered, max_items=6, max_chars_per_text=1100)
        data = {"paper_id": pid, "short_label": p.get("short_label"), "sections": trimmed}
        rec = self.result_store.save(
            tool_name="read_paper_section",
            summary=f"精读 {p.get('short_label')}（{len(trimmed)} 段 Parent 上下文）",
            data=data,
            source_refs=src_refs,
            promote_to_synthesis=True,
        )
        return ToolResult(ok=True, tool_name="read_paper_section", result_ref=rec.result_ref, preview=rec.summary, data=data, source_refs=src_refs)

    def _inspect_asset(self, args: dict[str, Any]) -> ToolResult:
        pid = int(args.get("paper_id") or 0)
        p = self.papers_by_int.get(pid)
        if not p:
            return ToolResult(ok=False, tool_name="inspect_asset", error_code="NOT_FOUND", error_message=f"Paper #{pid} not found")
        if self.allowed_doc_ids is not None and p["doc_id"] not in self.allowed_doc_ids:
            return ToolResult(ok=False, tool_name="inspect_asset", error_code="OUT_OF_SCOPE", error_message=f"Paper #{pid} outside current scope")
        atype = str(args.get("asset_type") or "").strip() or None
        assets = self.db.get_paper_assets(p["doc_id"], asset_type=atype)

        # Promote structured tables/captions straight into Evidence & Tool Artifacts
        items: list[dict[str, Any]] = []
        src_refs: list[dict[str, Any]] = []
        for a in assets:
            md = str(a.get("markdown_content") or "").strip()
            cap = str(a.get("caption") or "").strip()
            lbl = str(a.get("label") or "").strip()
            pg_num = int(a.get("page_num") or 1)
            combined = "\n".join(part for part in (f"[{lbl}] {cap}" if lbl or cap else "", md) if part).strip()
            if a.get("asset_type") == "table" and md:
                self.collected_hits.append(
                    self._make_hit(
                        p,
                        chunk_id=str(a["asset_id"]),
                        page_num=pg_num,
                        section="Results",
                        asset_type="table",
                        text=combined,
                        score=0.95,
                    )
                )
            src_refs.append({"paper_id": pid, "short_label": p.get("short_label"), "page_num": pg_num, "asset_id": a["asset_id"]})
            items.append(
                {
                    "asset_id": a["asset_id"],
                    "asset_type": a["asset_type"],
                    "label": lbl,
                    "page_num": pg_num,
                    "caption": cap,
                    "markdown_content": md,
                    "vlm_summary": a.get("vlm_summary") or "",
                }
            )
        trimmed = trim_items(items, max_items=10, max_chars_per_text=1400)
        data = {"paper_id": pid, "short_label": p.get("short_label"), "count": len(items), "assets": trimmed}
        rec = self.result_store.save(
            tool_name="inspect_asset",
            summary=f"提取 {p.get('short_label')} 图表资产 {len(items)} 项（完整 Markdown/题注）",
            data=data,
            source_refs=src_refs,
            promote_to_synthesis=True,
        )
        return ToolResult(ok=True, tool_name="inspect_asset", result_ref=rec.result_ref, preview=rec.summary, data=data, source_refs=src_refs)

    def _get_citation_network(self, args: dict[str, Any]) -> ToolResult:
        mode = str(args.get("mode") or "").strip().lower()
        limit = max(1, min(20, int(args.get("limit") or 10)))
        pid = args.get("paper_id")
        if self.citation_graph is None:
            return ToolResult(ok=False, tool_name="get_citation_network", error_code="TOOL_ERROR", error_message="CitationGraph unavailable")

        if mode == "top_cited" or pid is None or int(pid or 0) == 0:
            top_rows = self.citation_graph.top_cited(limit=limit)
            data = {"mode": "top_cited", "count": len(top_rows), "top_cited": top_rows}
            rec = self.result_store.save(
                tool_name="get_citation_network",
                summary=f"全库被引 Top-{len(top_rows)} 文献引文统计",
                data=data,
                promote_to_synthesis=True,
            )
            return ToolResult(ok=True, tool_name="get_citation_network", result_ref=rec.result_ref, preview=rec.summary, data=data)

        pid_int = int(pid)
        p = self.papers_by_int.get(pid_int)
        if not p:
            return ToolResult(ok=False, tool_name="get_citation_network", error_code="NOT_FOUND", error_message=f"Paper #{pid_int} not found")
        did = p["doc_id"]
        data = {
            "mode": "paper",
            "paper_id": pid_int,
            "short_label": p.get("short_label"),
            "cites": self.citation_graph.cites(did)[:8],
            "cited_by": self.citation_graph.cited_by(did)[:8],
            "co_cited": self.citation_graph.co_cited(did, limit=5),
            "library_top_cited_preview": self.citation_graph.top_cited(limit=5),
        }
        rec = self.result_store.save(
            tool_name="get_citation_network",
            summary=f"{p.get('short_label')} 引文网络（引用 {len(data['cites'])} / 被引 {len(data['cited_by'])} 篇）",
            data=data,
            source_refs=[{"paper_id": pid_int, "short_label": p.get("short_label"), "page_num": 1}],
            promote_to_synthesis=True,
        )
        return ToolResult(ok=True, tool_name="get_citation_network", result_ref=rec.result_ref, preview=rec.summary, data=data)

    def _safe_calculate(self, args: dict[str, Any]) -> ToolResult:
        expr = str(args.get("expression") or "").strip()
        if not expr:
            return ToolResult(ok=False, tool_name="safe_calculate", error_code="INVALID_INPUT", error_message="expression required")
        try:
            val = evaluate_safe_arithmetic(expr)
            data = {"ok": True, "expression": expr, "value": val}
            rec = self.result_store.save(
                tool_name="safe_calculate",
                summary=f"精确计算 `{expr} = {val}`",
                data=data,
                promote_to_synthesis=True,
            )
            return ToolResult(ok=True, tool_name="safe_calculate", result_ref=rec.result_ref, preview=rec.summary, data=data)
        except CalculationError as exc:
            return ToolResult(ok=False, tool_name="safe_calculate", error_code="INVALID_INPUT", error_message=str(exc))

    def _read_result(self, args: dict[str, Any]) -> ToolResult:
        ref = str(args.get("result_ref") or "").strip()
        offset = int(args.get("offset") or 0)
        limit = int(args.get("limit") or 10)
        res = self.result_store.read_slice(ref, offset=offset, limit=limit)
        if not res.get("found"):
            return ToolResult(ok=False, tool_name="read_result", error_code="NOT_FOUND", error_message=str(res.get("error")))
        return ToolResult(ok=True, tool_name="read_result", result_ref=ref, preview=f"读取 {ref} 切片", data=res)

    def _request_clarification(self, args: dict[str, Any]) -> ToolResult:
        q = str(args.get("question") or "").strip()
        if not q:
            return ToolResult(ok=False, tool_name="request_clarification", error_code="INVALID_INPUT", error_message="question required")
        opts = [str(o).strip() for o in (args.get("options") or []) if str(o).strip()]
        self.control_action = {"type": "CLARIFY", "question": q, "options": opts}
        return ToolResult(ok=True, tool_name="request_clarification", preview=f"澄清：{q}", data=self.control_action)

    def _report_insufficient_data(self, args: dict[str, Any]) -> ToolResult:
        reason = str(args.get("reason") or "").strip()
        if not reason:
            return ToolResult(ok=False, tool_name="report_insufficient_data", error_code="INVALID_INPUT", error_message="reason required")
        missing = [str(m).strip() for m in (args.get("missing_aspects") or []) if str(m).strip()]
        self.control_action = {"type": "REFUSE", "reason": reason, "missing_aspects": missing}
        return ToolResult(ok=True, tool_name="report_insufficient_data", preview=f"依据不足：{reason}", data=self.control_action)
