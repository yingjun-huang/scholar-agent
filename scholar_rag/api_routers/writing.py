"""Writing studio, literature matrix extraction, draft citation audit & deep-check routes."""

from __future__ import annotations

import asyncio
import json
import re
from typing import Any, Callable

from fastapi import APIRouter, HTTPException

from scholar_rag.api_routers.commons import (
    AuditCompatPayload,
    AuditDeepCheckPayload,
    MatrixCompatPayload,
    WritingPayload,
    WritingVersionSavePayload,
    _clean_nfkc,
    _format_ref_entry,
    _load_all_papers_mapped,
    _stable_chunk_int_id,
    ensure_pa_schema,
)
from scholar_rag.db import utc_now_iso
from scholar_rag.pipeline import section_role_label
from scholar_rag.providers.llm_cache import track_run_usage
from scholar_rag.retrieval import RetrievalHit
from scholar_rag.workbench import (
    DEFAULT_MATRIX_COLUMNS,
    audit_draft_paragraph,
    extract_literature_matrix,
    rebuild_matrix_exports,
)


def realign_draft_citations(
    draft: str,
    hits: list[RetrievalHit],
    refs: list[dict[str, Any]],
    ev_list: list[dict[str, Any]],
    *,
    citation_style: str,
    by_int_id: dict[int, dict[str, Any]],
    doc_to_int: dict[str, int],
) -> tuple[str, list[dict[str, Any]], list[dict[str, Any]]]:
    """Re-index [n] markers in draft contiguously (1..K) and align references/evidence 1-to-1."""
    max_idx = len(hits)
    ordered_old: list[int] = []
    seen_old: set[int] = set()
    for m in re.finditer(r"\[(\d+)\]", draft or ""):
        n = int(m.group(1))
        if 1 <= n <= max_idx and n not in seen_old:
            seen_old.add(n)
            ordered_old.append(n)

    if not ordered_old:
        cleaned = re.sub(r"\[(\d+)\]", lambda m: m.group(0) if 1 <= int(m.group(1)) <= max_idx else "", draft or "")
        return cleaned, refs, ev_list

    old_to_new = {old_i: new_i for new_i, old_i in enumerate(ordered_old, start=1)}

    def _replace_cite(m: re.Match[str]) -> str:
        old_i = int(m.group(1))
        new_i = old_to_new.get(old_i)
        return f"[{new_i}]" if new_i is not None else ""

    aligned_draft = re.sub(r"\[(\d+)\]", _replace_cite, draft or "")
    ref_by_idx = {int(r["index"]): r for r in refs}
    ev_by_idx = {int(e["index"]): e for e in ev_list}

    aligned_refs: list[dict[str, Any]] = []
    aligned_ev: list[dict[str, Any]] = []
    for old_i in ordered_old:
        new_i = old_to_new[old_i]
        h = hits[old_i - 1]
        pid = doc_to_int.get(h.doc_id, 0)
        row_d = by_int_id.get(pid, {})
        base_ref = ref_by_idx.get(old_i, {})
        aligned_refs.append(
            {
                **base_ref,
                "index": new_i,
                "paperId": pid,
                "formatted": _format_ref_entry(
                    new_i,
                    {**row_d, "title": h.title, "authors": h.authors, "year": h.year, "doi": h.doi, "category": h.category},
                    citation_style,
                ),
            }
        )
        base_ev = ev_by_idx.get(old_i)
        if base_ev is not None:
            aligned_ev.append({**base_ev, "index": new_i})

    return aligned_draft, aligned_refs, aligned_ev


def realign_existing_references(
    draft: str,
    existing_refs: list[dict[str, Any]],
    existing_ev: list[dict[str, Any]],
    *,
    citation_style: str,
    by_int_id: dict[int, dict[str, Any]],
) -> tuple[str, list[dict[str, Any]], list[dict[str, Any]]]:
    """Re-index [n] markers in an edited draft against its ALREADY-aligned reference list (prevents remapping to fresh hits)."""
    ref_by_idx = {int(r["index"]): r for r in existing_refs if "index" in r}
    ev_by_idx = {int(e["index"]): e for e in existing_ev if "index" in e}
    if not ref_by_idx:
        return draft, existing_refs, existing_ev

    ordered_old: list[int] = []
    seen_old: set[int] = set()
    for m in re.finditer(r"\[(\d+)\]", draft or ""):
        n = int(m.group(1))
        if n in ref_by_idx and n not in seen_old:
            seen_old.add(n)
            ordered_old.append(n)

    if not ordered_old:
        cleaned = re.sub(r"\[(\d+)\]", "", draft or "")
        return cleaned, [], []

    old_to_new = {old_i: new_i for new_i, old_i in enumerate(ordered_old, start=1)}

    def _replace_cite(m: re.Match[str]) -> str:
        new_i = old_to_new.get(int(m.group(1)))
        return f"[{new_i}]" if new_i is not None else ""

    aligned_draft = re.sub(r"\[(\d+)\]", _replace_cite, draft or "")
    aligned_refs: list[dict[str, Any]] = []
    aligned_ev: list[dict[str, Any]] = []
    for old_i in ordered_old:
        new_i = old_to_new[old_i]
        base_ref = ref_by_idx[old_i]
        pid = int(base_ref.get("paperId") or 0)
        row_d = by_int_id.get(pid)
        formatted = (
            _format_ref_entry(new_i, row_d, citation_style)
            if row_d
            else re.sub(r"^\[\d+\]", f"[{new_i}]", str(base_ref.get("formatted") or f"[{new_i}]"))
        )
        aligned_refs.append({**base_ref, "index": new_i, "paperId": pid, "formatted": formatted})
        base_ev = ev_by_idx.get(old_i)
        if base_ev is not None:
            aligned_ev.append({**base_ev, "index": new_i})

    return aligned_draft, aligned_refs, aligned_ev


def build_writing_router(get_runtime: Callable[[], Any]) -> APIRouter:
    router = APIRouter(prefix="/api", tags=["writing-v3"])

    def _build_writing_materials(
        rt: Any, req: WritingPayload
    ) -> tuple[list[RetrievalHit], list[dict[str, Any]], list[dict[str, Any]], dict[str, int], dict[int, dict[str, Any]], dict[str, int]]:
        _, by_int_id, doc_to_int = _load_all_papers_mapped(rt)
        selected_docs: list[str] = []
        if req.scope == "selected" and req.paperIds:
            selected_docs = [by_int_id[pid]["doc_id"] for pid in req.paperIds if pid in by_int_id]

        target_papers = 24 if req.length == "detailed" else (16 if req.length == "standard" else 10)
        if selected_docs:
            target_papers = max(target_papers, len(selected_docs))

        best_by_doc: dict[str, RetrievalHit] = {}

        def _ingest_hits(cands: list[RetrievalHit]) -> None:
            for h in cands:
                sc = float(h.final_score or h.rerank_score or 0.0)
                prev = best_by_doc.get(h.doc_id)
                if prev is None or sc > float(prev.final_score or prev.rerank_score or 0.0):
                    best_by_doc[h.doc_id] = h

        res = rt.retriever.retrieve(
            req.topic,
            selected_doc_ids=selected_docs,
            exclude_intro=req.excludeIntro,
            top_k=target_papers,
            compare_mode=True,
            max_per_paper=1,
            score_threshold=0.05,
        )
        _ingest_hits(res.hits)

        if (req.outline or "").strip():
            headings = re.findall(r"^#{2,3}\s+(.+)$", req.outline or "", flags=re.M)
            for raw_h in headings[:4]:
                clean_h = re.sub(r"^[\d一二三四五六七八九十]+[\.\、\s]+", "", raw_h).strip()
                if not clean_h:
                    continue
                sub = rt.retriever.retrieve(
                    f"{req.topic} {clean_h}",
                    selected_doc_ids=selected_docs,
                    exclude_intro=req.excludeIntro,
                    top_k=6,
                    compare_mode=True,
                    max_per_paper=1,
                    score_threshold=0.05,
                )
                _ingest_hits(sub.hits)

        if selected_docs:
            for did in selected_docs:
                if did not in best_by_doc:
                    sub = rt.retriever.retrieve(
                        req.topic,
                        selected_doc_ids=[did],
                        exclude_intro=req.excludeIntro,
                        top_k=1,
                        max_per_paper=1,
                        score_threshold=0.01,
                    )
                    _ingest_hits(sub.hits)

        hits = sorted(
            best_by_doc.values(),
            key=lambda h: float(h.final_score or h.rerank_score or 0.0),
            reverse=True,
        )[:target_papers]

        doc_ref_idx: dict[str, int] = {}
        references: list[dict[str, Any]] = []
        ev_list: list[dict[str, Any]] = []
        for idx, h in enumerate(hits, start=1):
            doc_ref_idx[h.doc_id] = idx
            pid = doc_to_int.get(h.doc_id, 0)
            row_d = by_int_id.get(pid, {})
            doi = (h.doi or "").strip() or None
            references.append(
                {
                    "index": idx,
                    "paperId": pid,
                    "title": _clean_nfkc(h.title),
                    "authors": h.authors if h.authors != "未知作者" else "Unknown",
                    "year": h.year_label,
                    "doi": doi,
                    "sourceUrl": f"https://doi.org/{doi}" if doi else None,
                    "formatted": _format_ref_entry(
                        idx,
                        {**row_d, "title": h.title, "authors": h.authors, "year": h.year, "doi": h.doi, "category": h.category},
                        req.citationStyle,
                    ),
                }
            )
            ev_list.append(
                {
                    "index": idx,
                    "chunkId": _stable_chunk_int_id(h.chunk_id) + idx,
                    "rawChunkId": h.chunk_id,
                    "paperId": pid,
                    "paperTitle": f"{_clean_nfkc(h.title)} · PDF 第 {h.page_start} 页",
                    "chunkIndex": max(0, int(h.page_start) - 1),
                    "pageNum": int(h.page_start),
                    "section": h.section,
                    "sectionRole": section_role_label(h.section),
                    "highlightProbe": h.highlight_probe,
                    "content": h.text,
                    "similarity": round(max(0.0, min(0.999, float(h.final_score or 0.5))), 4),
                }
            )
        return hits, references, ev_list, doc_ref_idx, by_int_id, doc_to_int

    def _render_exports(topic: str, outline: str, draft: str, references: list[dict[str, Any]]) -> tuple[str, str]:
        ref_md = "\n".join(r["formatted"] for r in references)
        export_md = f"# {topic}\n\n## 大纲\n\n{outline}\n\n## 正文草稿\n\n{draft}\n\n## 参考文献\n\n{ref_md}"
        bib_items = "\n".join(f"\\bibitem{{ref{r['index']}}} {r['formatted']}" for r in references)
        export_latex = (
            f"\\section{{{topic}}}\n\n"
            f"{draft}\n\n"
            f"\\begin{{thebibliography}}{{99}}\n{bib_items}\n\\end{{thebibliography}}"
        )
        return export_md, export_latex

    def _synthesize_outline_and_draft(
        req: WritingPayload,
        hits: list[RetrievalHit],
        doc_ref_idx: dict[str, int],
        *,
        with_draft: bool,
    ) -> tuple[str, str]:
        if req.outline and req.outline.strip() and with_draft:
            outline = req.outline
        else:
            type_title = "研究背景与立项依据" if req.writingType == "research-background" else "相关研究文献综述"
            outline_lines = [
                f"# {req.topic} — {type_title}大纲",
                f"1. 问题定义与研究背景（覆盖本库命中 {len(doc_ref_idx)} 篇核心文献）",
                "2. 主流方法演进与数据源特征",
            ]
            seen_sec: set[str] = set()
            for h in hits:
                idx = doc_ref_idx[h.doc_id]
                key = f"{idx}_{h.section}"
                if key in seen_sec:
                    continue
                seen_sec.add(key)
                snippet = re.sub(r"\s+", " ", h.text)[:90].strip()
                outline_lines.append(f"   - {h.short_label} [{idx}]（PDF 第 {h.page_start} 页 · {h.section}）：{snippet}…")
            outline_lines.append("3. 现有方法局限性与待解决的科学问题")
            outline = "\n".join(outline_lines)

        if not with_draft:
            return outline, req.draft or ""

        if req.language == "en":
            paras = [f"## Literature Synthesis: {req.topic}"]
            for h in hits:
                idx = doc_ref_idx[h.doc_id]
                snippet = re.sub(r"\s+", " ", h.text)[:240].strip()
                paras.append(f"{h.short_label} [{idx}] (PDF p.{h.page_start}, {h.section}) reports: {snippet}...")
            draft = "\n\n".join(paras)
        else:
            paras = [f"围绕「{req.topic}」，对本地文献库中的 {len(doc_ref_idx)} 篇相关研究进行证据梳理如下："]
            for h in hits:
                idx = doc_ref_idx[h.doc_id]
                snippet = re.sub(r"\s+", " ", h.text)[:220].strip()
                paras.append(f"**{h.short_label}** [{idx}]（PDF 第 {h.page_start} 页 · {h.section}）指出：{snippet}…")
            paras.append("\n综上，各研究在传感器尺度、实验设计与统计口径上存在差异，撰写时请点击右侧证据卡片核对原页上下文。")
            draft = "\n\n".join(paras)
        return outline, draft

    async def _llm_writing_text(
        rt: Any,
        req: WritingPayload,
        hits: list[RetrievalHit],
        doc_ref_idx: dict[str, int],
        *,
        mode: str,
        existing_outline: str = "",
    ) -> str | None:
        if rt.pipeline.llm_mode != "live" or rt.pipeline.live_llm is None or not rt.pipeline.live_llm.api_key or not hits:
            return None
        is_en = req.language == "en"
        if is_en:
            type_hint = "Research Background and Rationale" if req.writingType == "research-background" else "Related Literature Review"
            len_hint = {"short": "~400 words", "standard": "~800 words", "detailed": "~1400 words"}.get(req.length, "~800 words")
            ev_blocks = [
                f"[{doc_ref_idx[h.doc_id]}] {h.short_label} | PDF p.{h.page_start} | Section: {h.section}\n"
                f"{(h.parent_text if (getattr(h, 'parent_text', '') and len(h.parent_text) > len(h.text)) else h.text)[:950]}"
                for h in hits
            ]
            ev_str = "\n\n".join(ev_blocks)
            if mode == "outline":
                sys_prompt = (
                    f"You are an academic writing assistant. Strictly based on the numbered source excerpts below, generate a concise structural outline for \"{type_hint}\" in English.\n"
                    "Strict format rules: Output ONLY a concise outline (under 200 words total) with 3–4 level-2 headings (`## 1. ...`) and 2–3 one-line bullet points per section citing `[n]`. "
                    "Do NOT expand into full body paragraphs, do NOT output Chinese, and do NOT fabricate methods or findings absent from the sources."
                )
                usr_prompt = f"Topic: {req.topic}\nTarget type: {type_hint}\n\nSource excerpts:\n{ev_str}"
                req_max_tokens = 700
            else:
                sys_prompt = (
                    f"You are an academic writing assistant. Strictly based on the numbered source excerpts [1..{len(hits)}] below, write a coherent, objective, information-dense \"{type_hint}\" draft in English (target length: {len_hint}).\n"
                    "Strict rules: Synthesize broadly across the majority of provided papers [1..N] (do NOT cluster on only 3–4 sources); tag every factual claim with the exact `[n]` supporting it; "
                    "never invent numbers out of range [1..N]; do NOT degenerate into bullet lists and do NOT extrapolate unmentioned metrics."
                )
                outline_part = f"\nReference outline:\n{existing_outline}\n" if existing_outline.strip() else ""
                usr_prompt = f"Topic: {req.topic}{outline_part}\nSource excerpts:\n{ev_str}"
                req_max_tokens = 4096
        else:
            type_hint = "研究背景与立项依据" if req.writingType == "research-background" else "相关文献综述"
            len_hint = {"short": "约 500 字", "standard": "约 1000 字", "detailed": "约 1800 字"}.get(req.length, "约 1000 字")
            ev_blocks = [
                f"[{doc_ref_idx[h.doc_id]}] {h.short_label} | PDF 第 {h.page_start} 页 | 章节: {h.section}\n"
                f"{(h.parent_text if (getattr(h, 'parent_text', '') and len(h.parent_text) > len(h.text)) else h.text)[:950]}"
                for h in hits
            ]
            ev_str = "\n\n".join(ev_blocks)
            if mode == "outline":
                sys_prompt = (
                    f"你是科研文献写作助手。严格依据编号原文证据，用学术中文生成「{type_hint}」的精简骨架提纲。\n"
                    "硬性格式要求：仅输出精简目录提纲，总字数不超过 220 字；仅列出 3–4 个二级标题（`## 1. ...`）及每节 2–3 条一句话要点并附 `[n]` 文献编号，"
                    "严禁展开成大段学术正文，严禁编造文献中未出现的方法或结论。"
                )
                usr_prompt = f"主题：{req.topic}\n目标类型：{type_hint}\n\n原文证据：\n{ev_str}"
                req_max_tokens = 700
            else:
                sys_prompt = (
                    f"你是科研文献写作助手。严格依据下面给出的全部 {len(hits)} 篇编号原文证据 `[1..{len(hits)}]`，用学术中文撰写连贯、客观、信息密度高的「{type_hint}」完整正文草稿（目标篇幅：{len_hint}）。\n"
                    f"硬性规则：1) 必须广泛综合覆盖大部分提供文献 `[1..{len(hits)}]`，切忌只盯着少数 3–4 篇反复引用；"
                    "2) 必须展开成连贯完整的学术正文段落，结合各文献的数据来源、方法原理、评价口径、定量指标与局限进行综合评述；"
                    f"3) 每句关键论述后精确标注支持该论断的原文编号 `[n]`（严格限定在 `1..{len(hits)}` 范围内，严禁越界）；"
                    "4) 严禁退化成提纲式要点列表，不得脑补原文未提及的数值。"
                )
                outline_part = f"\n参考大纲：\n{existing_outline}\n" if existing_outline.strip() else ""
                usr_prompt = f"主题：{req.topic}{outline_part}\n原文证据：\n{ev_str}"
                req_max_tokens = 4096
        try:
            text = await rt.pipeline.live_llm.complete_text(
                [{"role": "system", "content": sys_prompt}, {"role": "user", "content": usr_prompt}],
                temperature=0.2,
                max_tokens=req_max_tokens,
            )
            return text or None
        except Exception:
            return None

    @router.post("/writing/outline")
    async def pa_writing_outline(payload: WritingPayload) -> dict[str, Any]:
        rt = get_runtime()
        with track_run_usage():
            hits, refs, ev_list, doc_ref_idx, by_int_id, doc_to_int = _build_writing_materials(rt, payload)
            outline, draft = _synthesize_outline_and_draft(payload, hits, doc_ref_idx, with_draft=False)
            live_outline = await _llm_writing_text(rt, payload, hits, doc_ref_idx, mode="outline")
            if live_outline:
                outline = live_outline
            if outline.strip():
                outline, refs, ev_list = realign_draft_citations(
                    outline,
                    hits,
                    refs,
                    ev_list,
                    citation_style=payload.citationStyle,
                    by_int_id=by_int_id,
                    doc_to_int=doc_to_int,
                )
            exp_md, exp_tex = _render_exports(payload.topic, outline, draft, refs)
        return {
            "topic": payload.topic,
            "outline": outline,
            "draft": draft,
            "references": refs,
            "evidence": ev_list,
            "exportMarkdown": exp_md,
            "exportLatex": exp_tex,
        }

    @router.post("/writing/draft")
    async def pa_writing_draft(payload: WritingPayload) -> dict[str, Any]:
        rt = get_runtime()
        with track_run_usage():
            hits, refs, ev_list, doc_ref_idx, by_int_id, doc_to_int = _build_writing_materials(rt, payload)
            outline, draft = _synthesize_outline_and_draft(payload, hits, doc_ref_idx, with_draft=True)
            if not (payload.outline or "").strip():
                live_outline = await _llm_writing_text(rt, payload, hits, doc_ref_idx, mode="outline")
                if live_outline:
                    outline = live_outline
            live_draft = await _llm_writing_text(rt, payload, hits, doc_ref_idx, mode="draft", existing_outline=outline)
            if live_draft:
                draft = live_draft
            sep = "\n<<__SCHOLAR_OUTLINE_SPLIT__>>\n"
            combined_aligned, refs, ev_list = realign_draft_citations(
                f"{draft}{sep}{outline}",
                hits,
                refs,
                ev_list,
                citation_style=payload.citationStyle,
                by_int_id=by_int_id,
                doc_to_int=doc_to_int,
            )
            if sep in combined_aligned:
                draft, outline = combined_aligned.split(sep, 1)
            else:
                draft = combined_aligned
            exp_md, exp_tex = _render_exports(payload.topic, outline, draft, refs)
        return {
            "topic": payload.topic,
            "outline": outline,
            "draft": draft,
            "references": refs,
            "evidence": ev_list,
            "exportMarkdown": exp_md,
            "exportLatex": exp_tex,
        }

    @router.post("/writing/export")
    def pa_writing_export(payload: WritingPayload) -> dict[str, Any]:
        rt = get_runtime()
        outline = payload.outline or ""
        draft = payload.draft or ""

        if draft.strip() and payload.references:
            _, by_int_id, _ = _load_all_papers_mapped(rt)
            draft, refs, ev_list = realign_existing_references(
                draft,
                payload.references,
                payload.evidence or [],
                citation_style=payload.citationStyle,
                by_int_id=by_int_id,
            )
            exp_md, exp_tex = _render_exports(payload.topic, outline, draft, refs)
            return {
                "topic": payload.topic,
                "outline": outline,
                "draft": draft,
                "references": refs,
                "evidence": ev_list,
                "exportMarkdown": exp_md,
                "exportLatex": exp_tex,
            }

        hits, refs, ev_list, doc_ref_idx, by_int_id, doc_to_int = _build_writing_materials(rt, payload)
        if not outline or not draft:
            gen_outline, gen_draft = _synthesize_outline_and_draft(payload, hits, doc_ref_idx, with_draft=True)
            outline = outline or gen_outline
            draft = draft or gen_draft
        if draft.strip():
            draft, refs, ev_list = realign_draft_citations(
                draft,
                hits,
                refs,
                ev_list,
                citation_style=payload.citationStyle,
                by_int_id=by_int_id,
                doc_to_int=doc_to_int,
            )
        exp_md, exp_tex = _render_exports(payload.topic, outline, draft, refs)
        return {
            "topic": payload.topic,
            "outline": outline,
            "draft": draft,
            "references": refs,
            "evidence": ev_list,
            "exportMarkdown": exp_md,
            "exportLatex": exp_tex,
        }

    @router.post("/writing/versions")
    def pa_save_writing_version(payload: WritingVersionSavePayload) -> dict[str, Any]:
        rt = get_runtime()
        ensure_pa_schema(rt.db)
        now = utc_now_iso()
        with rt.db.connection(write=True) as conn:
            row = conn.execute("SELECT COALESCE(MAX(version_number), 0) FROM pa_writing_versions WHERE topic = ?;", (payload.topic,)).fetchone()
            next_ver = int(row[0]) + 1
            cur = conn.execute(
                "INSERT INTO pa_writing_versions (topic, version_number, outline, draft, references_json, created_at) VALUES (?, ?, ?, ?, ?, ?);",
                (payload.topic, next_ver, payload.outline, payload.draft, json.dumps(payload.references, ensure_ascii=False), now),
            )
            vid = int(cur.lastrowid)
        return {"id": vid, "topic": payload.topic, "versionNumber": next_ver, "createdAt": now}

    @router.get("/writing/versions")
    def pa_list_writing_versions() -> list[dict[str, Any]]:
        rt = get_runtime()
        ensure_pa_schema(rt.db)
        with rt.db.connection(write=False) as conn:
            rows = conn.execute("SELECT id, topic, version_number, created_at FROM pa_writing_versions ORDER BY id DESC LIMIT 50;").fetchall()
        return [{"id": int(r["id"]), "topic": r["topic"], "versionNumber": int(r["version_number"]), "createdAt": r["created_at"]} for r in rows]

    @router.get("/writing/versions/{version_id:int}")
    def pa_get_writing_version(version_id: int) -> dict[str, Any]:
        rt = get_runtime()
        ensure_pa_schema(rt.db)
        with rt.db.connection(write=False) as conn:
            r = conn.execute("SELECT * FROM pa_writing_versions WHERE id = ?;", (version_id,)).fetchone()
        if r is None:
            raise HTTPException(status_code=404, detail="版本不存在")
        return {
            "id": int(r["id"]),
            "topic": r["topic"],
            "versionNumber": int(r["version_number"]),
            "outline": r["outline"],
            "draft": r["draft"],
            "references": json.loads(r["references_json"] or "[]"),
            "createdAt": r["created_at"],
        }

    @router.delete("/writing/versions/{version_id:int}")
    def pa_delete_writing_version(version_id: int) -> dict[str, str]:
        rt = get_runtime()
        ensure_pa_schema(rt.db)
        with rt.db.connection(write=True) as conn:
            conn.execute("DELETE FROM pa_writing_versions WHERE id = ?;", (version_id,))
        return {"status": "deleted"}

    async def _distill_matrix_row(
        rt: Any,
        row: dict[str, Any],
        cols: list[dict[str, str]],
        sem: asyncio.Semaphore,
    ) -> None:
        if rt.pipeline.llm_mode != "live" or rt.pipeline.live_llm is None or not rt.pipeline.live_llm.api_key:
            return
        col_blocks: list[str] = []
        for col in cols:
            key = col["key"]
            cands = (row.get("cells") or {}).get(key, {}).get("candidates") or []
            if not cands:
                continue
            lines = [
                f"  [{idx}] ({cand['page_label']} · {cand.get('section', 'Body')}) {_clean_nfkc(cand['text'])[:520]}"
                for idx, cand in enumerate(cands)
            ]
            col_blocks.append(f"维度「{col['label']}」(key={key}):\n" + "\n".join(lines))
        if not col_blocks:
            return

        sys_prompt = (
            "你是严谨的科研文献结构化抽取助手。请严格根据下面提供的每篇文献候选原文片段，"
            "为每个维度提炼 35–85 字精炼学术中文要点（保留具体传感器/分辨率/模型名/关键指标或主要局限，"
            "不要照抄大段英文，严禁编造或猜测原文未给出的数字与指标名称；"
            "若表格/公式因 OCR 损坏出现乱码，严禁自行推测还原数值或脑补指标名，"
            "必须如实写明「原文表格/数值存在 OCR 识别不清」或改用同一片段内清晰可读的文字；若候选片段未明确提及，写「原文片段未明确提及」）。\n"
            "必须只输出合法 JSON 对象，格式如下：\n"
            '{"sensor_data": {"summary": "...", "best_idx": 0}, ...}'
        )
        usr_prompt = f"文献：{row['short_label']} | {_clean_nfkc(row['title'])}\n\n" + "\n\n".join(col_blocks)
        async with sem:
            try:
                raw_txt = await rt.pipeline.live_llm.complete_text(
                    [{"role": "system", "content": sys_prompt}, {"role": "user", "content": usr_prompt}],
                    temperature=0.0,
                    max_tokens=900,
                )
                cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw_txt.strip(), flags=re.I)
                m = re.search(r"\{.*\}", cleaned, re.S)
                if not m:
                    return
                parsed = json.loads(m.group(0))
                if not isinstance(parsed, dict):
                    return
                for col in cols:
                    key = col["key"]
                    entry = parsed.get(key)
                    cell = row["cells"].get(key)
                    if not isinstance(entry, dict) or not cell:
                        continue
                    summ = str(entry.get("summary") or "").strip()
                    if summ:
                        cell["summary"] = summ
                    cands = cell.get("candidates") or []
                    try:
                        b_idx = int(entry.get("best_idx", 0))
                    except (TypeError, ValueError):
                        b_idx = 0
                    if 0 <= b_idx < len(cands):
                        cell["citation"] = cands[b_idx]
            except Exception:
                return

    @router.post("/writing/matrix")
    async def pa_writing_matrix(payload: MatrixCompatPayload) -> dict[str, Any]:
        rt = get_runtime()
        with track_run_usage():
            _, by_int_id, doc_to_int = _load_all_papers_mapped(rt)
            doc_ids = [by_int_id[pid]["doc_id"] for pid in payload.paperIds if pid in by_int_id]
            if len(doc_ids) < 2:
                raise HTTPException(status_code=400, detail="请至少选择 2 篇有效文献生成对比表")
            cols = payload.columns if payload.columns else DEFAULT_MATRIX_COLUMNS
            raw = extract_literature_matrix(rt.db, rt.retriever, rt.library_graph, doc_ids=doc_ids, columns=cols)
            if rt.pipeline.llm_mode == "live" and rt.pipeline.live_llm is not None and rt.pipeline.live_llm.api_key:
                sem = asyncio.Semaphore(4)
                await asyncio.gather(*(_distill_matrix_row(rt, r, cols, sem) for r in raw["rows"]))
                raw["markdown"], raw["csv_text"] = rebuild_matrix_exports(cols, raw["rows"])

        rows_out: list[dict[str, Any]] = []
        for r in raw["rows"]:
            pid = doc_to_int.get(r["doc_id"], 0)
            cells_out: dict[str, Any] = {}
            for k, cell in r["cells"].items():
                cit = cell.get("citation")
                cit_out = None
                if cit:
                    c_pid = doc_to_int.get(cit["doc_id"], pid)
                    pg = int(cit.get("page_start") or cit.get("page_num") or 1)
                    cit_out = {
                        "paperId": c_pid,
                        "pageNum": pg,
                        "pageLabel": cit["page_label"],
                        "sectionRole": cit.get("section_role", "正文"),
                        "text": cit["text"],
                        "highlightProbe": cit.get("highlight_probe", ""),
                        "rawChunkId": cit.get("chunk_id", ""),
                    }
                cells_out[k] = {"summary": cell["summary"], "citation": cit_out}
            rows_out.append(
                {
                    "paperId": pid,
                    "docId": r["doc_id"],
                    "shortLabel": r["short_label"],
                    "title": _clean_nfkc(r["title"]),
                    "journal": r["journal"],
                    "categoryLabel": r["category_label"],
                    "doi": r["doi"],
                    "cells": cells_out,
                }
            )
        return {
            "columns": raw["columns"],
            "rows": rows_out,
            "markdown": raw["markdown"],
            "csvText": raw["csv_text"],
        }

    @router.post("/writing/audit")
    def pa_writing_audit(payload: AuditCompatPayload) -> dict[str, Any]:
        rt = get_runtime()
        _, _, doc_to_int = _load_all_papers_mapped(rt)
        raw = audit_draft_paragraph(
            rt.db,
            rt.retriever,
            draft_text=payload.draftText,
            exclude_intro=payload.excludeIntro,
            max_sentences=payload.maxSentences,
        )
        sentences_out: list[dict[str, Any]] = []
        for s in raw["sentences"]:
            cits_out: list[dict[str, Any]] = []
            for c in s["citations"]:
                pg = int(c.get("page_start") or c.get("page_num") or 1)
                cits_out.append(
                    {
                        "paperId": doc_to_int.get(c["doc_id"], 0),
                        "shortLabel": c["short_label"],
                        "title": _clean_nfkc(c["title"]),
                        "pageNum": pg,
                        "pageLabel": c["page_label"],
                        "section": c.get("section", "Body"),
                        "sectionRole": c.get("section_role", "正文"),
                        "text": c["text"],
                        "rawChunkId": c.get("chunk_id", ""),
                        "similarity": round(max(0.0, min(0.999, float(c.get("final_score") or 0.0))), 4),
                    }
                )
            sentences_out.append(
                {
                    "index": s["index"],
                    "sentence": s["sentence"],
                    "status": s["status"],
                    "verdict": s["verdict"],
                    "citations": cits_out,
                }
            )
        extra_out = [
            {
                "paperId": doc_to_int.get(e["doc_id"], 0),
                "shortLabel": e["short_label"],
                "title": _clean_nfkc(e["title"]),
                "pageNum": int(e.get("page_num") or 1),
                "pageLabel": e["page_label"],
                "sectionRole": e["section_role"],
                "text": str(e.get("text") or ""),
                "score": round(float(e["score"]), 4),
            }
            for e in raw["recommended_extra_papers"]
        ]
        summary = raw["summary"]
        return {
            "summary": {
                "totalSentences": summary["total_sentences"],
                "supportedOwn": summary["supported_own"],
                "secondaryCiteRisk": summary["secondary_cite_risk"],
                "weakEvidence": summary["weak_evidence"],
            },
            "sentences": sentences_out,
            "recommendedExtraPapers": extra_out,
        }

    @router.post("/writing/audit/deep-check")
    async def pa_writing_audit_deep_check(payload: AuditDeepCheckPayload) -> dict[str, Any]:
        rt = get_runtime()
        if rt.pipeline.llm_mode != "live" or rt.pipeline.live_llm is None or not rt.pipeline.live_llm.api_key:
            return {
                "results": [
                    {
                        "index": s.index,
                        "factStatus": "unverified",
                        "factDetail": "当前处于离线模式，仅完成一阶检索核查；接入大模型 API 后可执行数值与结论一致性校验。",
                    }
                    for s in payload.sentences
                ]
            }

        with track_run_usage():
            _, by_int_id, _ = _load_all_papers_mapped(rt)
            label_to_doc: dict[str, str] = {
                str(r.get("short_label") or "").strip(): str(r["doc_id"])
                for r in by_int_id.values()
                if r.get("short_label")
            }

            items_block: list[str] = []
            for s in payload.sentences:
                cit_lines: list[str] = []
                seen_texts: set[str] = set()
                target_docs: list[str] = []
                for c in s.citations[:3]:
                    snip = (c.text or "")[:480]
                    if snip:
                        seen_texts.add(snip[:80])
                    cit_lines.append(f"  - [{c.shortLabel} · PDF 第{c.pageNum}页 · {c.sectionRole}]: {snip}")
                    did = None
                    if c.paperId and c.paperId in by_int_id:
                        did = by_int_id[c.paperId]["doc_id"]
                    elif c.shortLabel and c.shortLabel.strip() in label_to_doc:
                        did = label_to_doc[c.shortLabel.strip()]
                    if did and did not in target_docs:
                        target_docs.append(did)

                if target_docs and re.search(r"\d|%|mIoU|IoU|OA|F1|accuracy|RMSE", s.sentence, re.I):
                    enrich_res = rt.retriever.retrieve(
                        f"{s.sentence} quantitative performance Table Results metrics",
                        selected_doc_ids=target_docs[:1],
                        top_k=10,
                        max_per_paper=10,
                        score_threshold=0.03,
                    )
                    ent_tokens = [
                        tok.lower()
                        for tok in re.findall(r"[A-Za-z][A-Za-z0-9\-+]{2,}", s.sentence)
                        if tok.lower() not in {"the", "and", "for", "with", "from", "sentinel", "miou", "iou"}
                    ]

                    sent_decimals = re.findall(r"\b\d+\.\d+\b", s.sentence)
                    exact_num_hits: list[RetrievalHit] = []
                    if sent_decimals:
                        for td in target_docs[:2]:
                            for raw_c in rt.retriever._chunks_by_doc.get(td, []):
                                if float(raw_c.get("weight", 1.0)) > 0.0 and any(num in str(raw_c.get("text") or "") for num in sent_decimals):
                                    exact_num_hits.append(
                                        rt.retriever._to_hit(raw_c, bm25_score=1.0, vector_score=0.9, rrf_score=0.03, rerank_score=0.95, final_score=0.95)
                                    )

                    def _enrich_rank(h: RetrievalHit) -> tuple[int, int, int, float]:
                        low = h.text.lower()
                        exact_dec = 1 if (sent_decimals and any(num in h.text for num in sent_decimals)) else 0
                        has_num = 1 if ("%" in h.text or re.search(r"\b\d+\.\d+", h.text)) else 0
                        ent_and_num = 1 if (has_num and any(tok in low for tok in ent_tokens)) else 0
                        return (exact_dec, ent_and_num, has_num, h.final_score)

                    merged_cands = list({h.chunk_id: h for h in [*exact_num_hits, *enrich_res.hits]}.values())
                    extra_hits = sorted(merged_cands, key=_enrich_rank, reverse=True)
                    added = 0
                    for eh in extra_hits:
                        esnip = (eh.text or "")[:600]
                        if esnip[:80] in seen_texts:
                            continue
                        seen_texts.add(esnip[:80])
                        cit_lines.append(
                            f"  - [{eh.short_label} · PDF 第{eh.page_start}页 · {eh.section}（补充数值/实验页）]: {esnip}"
                        )
                        added += 1
                        if added >= 4:
                            break

                cits = "\n".join(cit_lines) or "  - （未命中高相关原文片段）"
                items_block.append(f"句子 #{s.index}: {s.sentence}\n检索片段:\n{cits}")

            sys_prompt = (
                "你是严谨的科研论文事实与数值核查器（NLI Verifier）。"
                "请逐句比对「草稿句子」与「检索到的原文片段」，重点检查定量数字、百分比、数据集/模型结论是否一致。\n"
                "仅输出合法 JSON 数组，格式：\n"
                '[{"index": 1, "factStatus": "entailed|contradicted|unverified", "factDetail": "35字以内中文核查说明"}]\n'
                "判定口径：\n"
                "- entailed：草稿句核心主张和关键数值均与原文片段明确一致；\n"
                "- contradicted：草稿句关键数值（如 mIoU/OA/样本数）或核心结论与原文片段明显冲突/相反；\n"
                "- unverified：原文虽涉及同一模型或主题，但片段未提及该句中的具体数值或特定论断。"
            )
            usr_prompt = "\n\n".join(items_block)
            try:
                raw = await rt.pipeline.live_llm.complete_text(
                    [{"role": "system", "content": sys_prompt}, {"role": "user", "content": usr_prompt}],
                    temperature=0.0,
                    max_tokens=1600,
                )
                cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw.strip(), flags=re.I)
                m = re.search(r"\[.*\]", cleaned, re.S)
                parsed = json.loads(m.group(0)) if m else []
                by_idx: dict[int, dict[str, str]] = {}
                if isinstance(parsed, list):
                    for row in parsed:
                        if not isinstance(row, dict):
                            continue
                        idx_v = int(row.get("index") or 0)
                        st = str(row.get("factStatus") or "unverified").strip()
                        if st not in {"entailed", "contradicted", "unverified"}:
                            st = "unverified"
                        by_idx[idx_v] = {
                            "factStatus": st,
                            "factDetail": str(row.get("factDetail") or "").strip(),
                        }
                return {
                    "results": [
                        {
                            "index": s.index,
                            "factStatus": by_idx.get(s.index, {}).get("factStatus", "unverified"),
                            "factDetail": by_idx.get(s.index, {}).get("factDetail") or "原文片段未明确核实该断言",
                        }
                        for s in payload.sentences
                    ]
                }
            except Exception as exc:
                return {
                    "results": [
                        {
                            "index": s.index,
                            "factStatus": "unverified",
                            "factDetail": f"深度核查调用异常：{type(exc).__name__}",
                        }
                        for s in payload.sentences
                    ]
                }

    return router
