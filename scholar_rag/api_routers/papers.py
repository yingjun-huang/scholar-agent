"""Papers, semantic search, BibTeX, multimodal assets, bbox highlights, and async ingest jobs."""

from __future__ import annotations

import asyncio
import hashlib
import json
import queue
import re
import shutil
import urllib.parse
import uuid
from pathlib import Path
from typing import Any, Callable

import httpx
from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse, StreamingResponse

from scholar_rag.api_routers.commons import (
    BatchImportPayload,
    PaperImportPayload,
    PaperUpdatePayload,
    SemanticSearchPayload,
    _clean_nfkc,
    _format_bibtex_entry,
    _get_paper_row_by_int_id,
    _hits_to_evidence_chunks,
    _hydrate_single_paper_item,
    _load_all_papers_mapped,
    _parse_multipart_file,
    ensure_pa_schema,
)
from scholar_rag.db import utc_now_iso
from scholar_rag.ingest import ingest_uploaded_pdf


def build_papers_router(get_runtime: Callable[[], Any]) -> APIRouter:
    router = APIRouter(prefix="/api", tags=["papers-v3"])

    # ── Async Ingestion Jobs & Live EventBus SSE ──

    @router.get("/jobs")
    def pa_list_jobs(limit: int = Query(30, ge=1, le=100)) -> list[dict[str, Any]]:
        rt = get_runtime()
        if getattr(rt, "ingest_worker", None) is not None:
            return rt.ingest_worker.list_jobs(limit=limit)
        return rt.db.list_ingest_jobs(limit=limit)

    @router.get("/jobs/stream")
    async def pa_jobs_stream() -> StreamingResponse:
        rt = get_runtime()
        bus = getattr(rt, "event_bus", None)
        if bus is None:
            async def _empty():
                yield "data: {\"type\": \"ready\"}\n\n"
            return StreamingResponse(_empty(), media_type="text/event-stream")

        q = bus.subscribe()

        async def _gen():
            try:
                for past in bus.history(limit=25):
                    if past.get("category") == "ingest_job":
                        yield f"data: {json.dumps(past, ensure_ascii=False)}\n\n"
                while True:
                    try:
                        ev = await asyncio.to_thread(q.get, True, 1.0)
                        if ev.get("category") == "ingest_job":
                            yield f"data: {json.dumps(ev, ensure_ascii=False)}\n\n"
                    except queue.Empty:
                        yield ": keepalive\n\n"
            finally:
                bus.unsubscribe(q)

        return StreamingResponse(
            _gen(),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )

    @router.get("/jobs/{job_id}")
    def pa_get_job(job_id: str) -> dict[str, Any]:
        rt = get_runtime()
        job = rt.db.get_ingest_job(job_id)
        if not job:
            raise HTTPException(status_code=404, detail=f"入库任务 {job_id} 不存在")
        return job

    # ── Papers CRUD & Metadata ──

    @router.get("/papers")
    def pa_list_papers(
        query: str = Query(""),
        status: str = Query(""),
        tag: str = Query(""),
    ) -> list[dict[str, Any]]:
        rt = get_runtime()
        items, _, _ = _load_all_papers_mapped(rt)
        if status and status != "READY":
            return []
        if tag:
            items = [p for p in items if tag in p["tags"]]
        if query.strip():
            kw = query.strip().lower()
            items = [
                p
                for p in items
                if kw
                in f"{p['title']} {p['authors'] or ''} {p['filename']} {p['summary'] or ''} {' '.join(p['tags'])} {p['doi'] or ''}".lower()
            ]
        return items

    @router.get("/papers/stats")
    def pa_paper_stats() -> dict[str, Any]:
        rt = get_runtime()
        items, _, _ = _load_all_papers_mapped(rt)
        all_tags = [t for p in items for t in p["tags"]]
        ensure_pa_schema(rt.db)
        with rt.db.connection(write=False) as conn:
            sc_pa = int(conn.execute("SELECT COUNT(*) FROM pa_chat_sessions;").fetchone()[0])
            mc_pa = int(conn.execute("SELECT COUNT(*) FROM pa_chat_messages;").fetchone()[0])
            fb_rows = conn.execute("SELECT rating, reason_tag FROM pa_chat_feedback;").fetchall()
        sc_v1, mc_v1 = rt.db.count_sessions_and_messages()
        up_cnt = sum(1 for r in fb_rows if r["rating"] == "up")
        down_cnt = sum(1 for r in fb_rows if r["rating"] == "down")
        by_reason: dict[str, int] = {}
        for r in fb_rows:
            tag_val = (r["reason_tag"] or "").strip()
            if tag_val:
                by_reason[tag_val] = by_reason.get(tag_val, 0) + 1
        return {
            "totalPapers": len(items),
            "readyPapers": len(items),
            "processingPapers": 0,
            "errorPapers": 0,
            "totalTags": len(all_tags),
            "uniqueTags": len(set(all_tags)),
            "totalChunks": len(rt.retriever.chunks),
            "totalChatSessions": sc_pa + sc_v1,
            "totalChatMessages": mc_pa + mc_v1,
            "feedbackSummary": {
                "total": len(fb_rows),
                "up": up_cnt,
                "down": down_cnt,
                "byReason": by_reason,
            },
        }

    @router.get("/papers/tags")
    def pa_paper_tags() -> list[str]:
        rt = get_runtime()
        items, _, _ = _load_all_papers_mapped(rt)
        counts: dict[str, int] = {}
        for p in items:
            for t in p["tags"]:
                counts[t] = counts.get(t, 0) + 1
        cat_order = ["遥感影像", "理论与数值模式", "学位论文", "用户上传"]
        ordered_cats = [c for c in cat_order if c in counts]
        min_cnt = 2 if len(items) >= 10 else 1
        rest = sorted(
            [t for t, c in counts.items() if t not in cat_order and c >= min_cnt],
            key=lambda t: (-counts[t], t.lower()),
        )
        return ordered_cats + rest

    @router.post("/papers/upload")
    async def pa_upload_paper(
        request: Request,
        async_mode: bool = Query(False),
    ) -> Any:
        rt = get_runtime()
        ensure_pa_schema(rt.db)
        ctype = request.headers.get("content-type", "")
        raw_body = await request.body()
        filename, pdf_bytes = _parse_multipart_file(ctype, raw_body)

        safe_name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", Path(filename).name).strip()
        if not safe_name.lower().endswith(".pdf"):
            raise HTTPException(status_code=400, detail="仅支持上传 .pdf 格式学术文献")
        if not pdf_bytes or len(pdf_bytes) > 60 * 1024 * 1024:
            raise HTTPException(status_code=400, detail="上传文件为空或超过 60 MB 限制")
        if not pdf_bytes[:5].startswith(b"%PDF"):
            raise HTTPException(status_code=400, detail="文件内容不是有效的 PDF（缺少 %PDF 头）")

        sha256 = hashlib.sha256(pdf_bytes).hexdigest()
        existing = rt.db.get_paper_by_sha256(sha256)
        if existing is not None:
            _, _, doc_to_int = _load_all_papers_mapped(rt)
            item = _hydrate_single_paper_item(rt, doc_to_int[existing["doc_id"]])
            return item

        job_tag = uuid.uuid4().hex[:10]
        dest_dir = rt.uploads_root / "用户上传" / f"job_{job_tag}"
        dest_dir.mkdir(parents=True, exist_ok=True)
        dest_path = dest_dir / safe_name
        dest_path.write_bytes(pdf_bytes)

        worker = getattr(rt, "ingest_worker", None)
        if worker is not None:
            if async_mode:
                job = worker.enqueue(dest_path, category="用户上传", filename=safe_name, wait=False)
                return JSONResponse(
                    {
                        "jobId": job["job_id"],
                        "filename": safe_name,
                        "status": job.get("status", "QUEUED"),
                        "stage": job.get("stage", "QUEUED"),
                        "progress": int(job.get("progress", 5)),
                    },
                    status_code=202,
                )
            job = await asyncio.to_thread(
                worker.enqueue,
                dest_path,
                category="用户上传",
                filename=safe_name,
                wait=True,
            )
            _, _, doc_to_int = _load_all_papers_mapped(rt)
            item = _hydrate_single_paper_item(rt, doc_to_int[job["doc_id"]])
            item["jobId"] = job["job_id"]
            return item

        def _sync_ingest() -> dict[str, Any]:
            with rt._index_lock:
                persisted = ingest_uploaded_pdf(
                    dest_path,
                    rt.uploads_root,
                    rt.db,
                    rt.retriever.embedder,
                    category="用户上传",
                )
                rt.reload_index()
                return persisted

        persisted = await asyncio.to_thread(_sync_ingest)
        _, _, doc_to_int = _load_all_papers_mapped(rt)
        return _hydrate_single_paper_item(rt, doc_to_int[persisted["doc_id"]])

    @router.post("/papers/import")
    async def pa_import_paper(payload: PaperImportPayload) -> dict[str, Any]:
        target = payload.urlOrDoi.strip()
        pdf_url = target
        arxiv_m = re.search(r"arxiv\.org/(?:abs|pdf)/([0-9]+\.[0-9]+(?:v\d+)?)", target, re.I)
        arxiv_doi_m = re.search(r"10\.48550/arxiv\.([0-9]+\.[0-9]+(?:v\d+)?)", target, re.I)
        if arxiv_m:
            pdf_url = f"https://arxiv.org/pdf/{arxiv_m.group(1)}.pdf"
        elif arxiv_doi_m:
            pdf_url = f"https://arxiv.org/pdf/{arxiv_doi_m.group(1)}.pdf"
        elif re.fullmatch(r"\d{4}\.\d{4,5}(?:v\d+)?", target):
            pdf_url = f"https://arxiv.org/pdf/{target}.pdf"

        if not (pdf_url.startswith("http://") or pdf_url.startswith("https://")):
            raise HTTPException(
                status_code=400,
                detail="当前本地模式仅支持直接可下载的 arXiv 链接或 PDF URL；版权期刊文献请使用「上传论文」直接导入本地 PDF。",
            )

        try:
            async with httpx.AsyncClient(timeout=12.0, follow_redirects=True) as client:
                resp = await client.get(pdf_url)
                resp.raise_for_status()
                raw_bytes = resp.content
        except Exception as exc:
            raise HTTPException(
                status_code=400,
                detail=f"远程 PDF 拉取失败（{type(exc).__name__}）。如为离线环境或需权限期刊，请直接通过「上传论文」导入本地 PDF。",
            ) from exc

        if not raw_bytes[:5].startswith(b"%PDF"):
            raise HTTPException(status_code=400, detail="目标链接未返回有效的 PDF 二进制文件，请下载后本地上传。")

        rt = get_runtime()
        sha256 = hashlib.sha256(raw_bytes).hexdigest()
        existing = rt.db.get_paper_by_sha256(sha256)
        if existing is not None:
            _, _, doc_to_int = _load_all_papers_mapped(rt)
            return _hydrate_single_paper_item(rt, doc_to_int[existing["doc_id"]])

        safe_name = re.sub(r'[<>:"/\\|?*]', "_", Path(urllib.parse.urlparse(pdf_url).path).name or "imported.pdf")
        if not safe_name.lower().endswith(".pdf"):
            safe_name += ".pdf"
        dest_dir = rt.uploads_root / "用户上传" / f"imp_{uuid.uuid4().hex[:8]}"
        dest_dir.mkdir(parents=True, exist_ok=True)
        dest_path = dest_dir / safe_name
        dest_path.write_bytes(raw_bytes)

        worker = getattr(rt, "ingest_worker", None)
        if worker is not None:
            job = await asyncio.to_thread(worker.enqueue, dest_path, category="用户上传", filename=safe_name, wait=True)
            _, _, doc_to_int = _load_all_papers_mapped(rt)
            return _hydrate_single_paper_item(rt, doc_to_int[job["doc_id"]])

        def _sync_ingest() -> dict[str, Any]:
            with rt._index_lock:
                persisted = ingest_uploaded_pdf(
                    dest_path,
                    rt.uploads_root,
                    rt.db,
                    rt.retriever.embedder,
                    category="用户上传",
                )
                rt.reload_index()
                return persisted

        persisted = await asyncio.to_thread(_sync_ingest)
        _, _, doc_to_int = _load_all_papers_mapped(rt)
        return _hydrate_single_paper_item(rt, doc_to_int[persisted["doc_id"]])

    @router.post("/papers/import/batch")
    async def pa_batch_import(payload: BatchImportPayload) -> list[dict[str, Any]]:
        results: list[dict[str, Any]] = []
        for item in payload.urlsOrDois:
            if not item.strip():
                continue
            results.append(await pa_import_paper(PaperImportPayload(urlOrDoi=item.strip())))
        return results

    @router.get("/papers/{paper_id:int}")
    def pa_get_paper(paper_id: int) -> dict[str, Any]:
        rt = get_runtime()
        return _hydrate_single_paper_item(rt, paper_id)

    @router.patch("/papers/{paper_id:int}")
    def pa_update_paper(paper_id: int, payload: PaperUpdatePayload) -> dict[str, Any]:
        rt = get_runtime()
        row_d, _ = _get_paper_row_by_int_id(rt.db, paper_id)
        now = utc_now_iso()
        with rt.db.connection(write=True) as conn:
            conn.execute(
                """
                INSERT INTO pa_paper_meta (
                    doc_id, custom_title, custom_authors, custom_doi, source_url,
                    published_at, summary, notes, tags_json, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(doc_id) DO UPDATE SET
                    custom_title = excluded.custom_title,
                    custom_authors = excluded.custom_authors,
                    custom_doi = excluded.custom_doi,
                    source_url = excluded.source_url,
                    published_at = excluded.published_at,
                    summary = excluded.summary,
                    notes = excluded.notes,
                    tags_json = excluded.tags_json,
                    updated_at = excluded.updated_at;
                """,
                (
                    row_d["doc_id"],
                    payload.title.strip(),
                    payload.authors,
                    payload.doi,
                    payload.sourceUrl,
                    payload.publishedAt,
                    payload.summary,
                    payload.notes,
                    json.dumps(payload.tags, ensure_ascii=False),
                    now,
                ),
            )
        return _hydrate_single_paper_item(rt, paper_id)

    @router.delete("/papers/{paper_id:int}")
    def pa_delete_paper(paper_id: int) -> dict[str, Any]:
        rt = get_runtime()
        row_d, _ = _get_paper_row_by_int_id(rt.db, paper_id)
        doc_id = row_d["doc_id"]
        with rt._index_lock:
            with rt.db.connection(write=True) as conn:
                conn.execute("DELETE FROM pa_paper_meta WHERE doc_id = ?;", (doc_id,))
            rt.db.delete_paper(doc_id)
            if getattr(rt, "vector_store", None) is not None:
                try:
                    rt.vector_store.delete_doc(doc_id)
                except Exception:
                    pass
            rel_path = row_d.get("rel_path", "")
            uploads_res = rt.uploads_root.resolve()
            if rel_path:
                cand = (uploads_res / rel_path).resolve()
                if cand.is_relative_to(uploads_res) and cand.exists() and cand.is_file():
                    trash_dir = uploads_res / "_trash"
                    trash_dir.mkdir(parents=True, exist_ok=True)
                    shutil.move(str(cand), str(trash_dir / f"{doc_id}_{cand.name}"))
            rt.reload_index()
        return {"status": "deleted", "id": paper_id}

    @router.get("/papers/{paper_id:int}/status")
    def pa_paper_status(paper_id: int) -> dict[str, str]:
        rt = get_runtime()
        _get_paper_row_by_int_id(rt.db, paper_id)
        return {"status": "READY"}

    @router.get("/papers/{paper_id:int}/bibtex")
    def pa_paper_bibtex(paper_id: int) -> dict[str, Any]:
        rt = get_runtime()
        row_d, _ = _get_paper_row_by_int_id(rt.db, paper_id)
        cit_key, bib = _format_bibtex_entry(row_d)
        return {"paperId": paper_id, "citationKey": cit_key, "bibtex": bib}

    @router.get("/papers/{paper_id:int}/assets")
    def pa_paper_assets(paper_id: int) -> list[dict[str, Any]]:
        rt = get_runtime()
        row_d, _ = _get_paper_row_by_int_id(rt.db, paper_id)
        assets = rt.db.get_paper_assets(row_d["doc_id"])
        for a in assets:
            a["fileUrl"] = f"/api/assets/{a['asset_id']}/file" if a.get("file_path") else None
        return assets

    @router.get("/assets/{asset_id}/file")
    def pa_asset_file(asset_id: str) -> FileResponse:
        rt = get_runtime()
        asset = rt.db.get_asset(asset_id)
        if not asset or not asset.get("file_path"):
            raise HTTPException(status_code=404, detail="图表资源不存在")
        assets_root = Path(rt.settings.assets_dir).resolve()
        cand = Path(asset["file_path"]).resolve()
        if not cand.is_relative_to(assets_root) or not cand.exists() or not cand.is_file():
            raise HTTPException(status_code=404, detail="图表图片文件未找到")
        return FileResponse(path=cand, media_type="image/png")

    @router.post("/assets/{asset_id}/analyze")
    async def pa_analyze_asset(asset_id: str) -> dict[str, Any]:
        rt = get_runtime()
        asset = rt.db.get_asset(asset_id)
        if not asset:
            raise HTTPException(status_code=404, detail="图表资源不存在")
        if asset.get("vlm_summary"):
            return {"assetId": asset_id, "summary": asset["vlm_summary"], "cached": True}

        caption = str(asset.get("caption") or "").strip()
        label = str(asset.get("label") or asset.get("asset_type") or "图表").strip()
        md = str(asset.get("markdown_content") or "").strip()
        if rt.pipeline.llm_mode == "live" and rt.pipeline.live_llm is not None and rt.pipeline.live_llm.api_key:
            prompt = (
                f"文献插图/表格标识：{label}（PDF 第 {asset.get('page_num', 1)} 页）\n"
                f"图注/表注：{caption}\n"
                f"关联表格/文本：{md[:1200]}\n\n"
                "请用 2-3 句客观中文概括该图表展示的核心方法模块、变量或实验结论，仅依据上述文字，不得编造数值。"
            )
            summary = await rt.pipeline.live_llm.complete_text(
                [{"role": "system", "content": "你是严谨的科研图表解读助手。"}, {"role": "user", "content": prompt}],
                temperature=0.1,
                max_tokens=300,
            )
        else:
            summary = f"{label}（PDF 第 {asset.get('page_num', 1)} 页）：{caption or md[:160] or '暂无图注详情'}"
        rt.db.update_asset_vlm_summary(asset_id, summary)
        return {"assetId": asset_id, "summary": summary, "cached": False}

    @router.get("/papers/{paper_id:int}/fulltext")
    def pa_paper_fulltext(paper_id: int) -> PlainTextResponse:
        rt = get_runtime()
        row_d, _ = _get_paper_row_by_int_id(rt.db, paper_id)
        with rt.db.connection(write=False) as conn:
            rows = conn.execute(
                "SELECT page_num, section, text FROM chunks WHERE doc_id = ? ORDER BY chunk_index ASC;",
                (row_d["doc_id"],),
            ).fetchall()
        text = "\n\n".join(f"[p.{r['page_num']} · {r['section']}]\n{r['text']}" for r in rows)
        return PlainTextResponse(content=text)

    @router.get("/papers/{paper_id:int}/file")
    def pa_paper_file(paper_id: int) -> FileResponse:
        rt = get_runtime()
        row_d, _ = _get_paper_row_by_int_id(rt.db, paper_id)
        try:
            pdf_path = rt.renderer._resolve_pdf_path(row_d["rel_path"])
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail=f"PDF 文件未找到: {row_d['rel_path']}") from exc
        encoded_name = urllib.parse.quote(row_d["filename"])
        return FileResponse(
            path=pdf_path,
            media_type="application/pdf",
            headers={"Content-Disposition": f"inline; filename*=UTF-8''{encoded_name}"},
        )

    @router.get("/papers/{paper_id:int}/pages/{page_num:int}/highlight-boxes")
    def pa_paper_highlight_boxes(
        paper_id: int,
        page_num: int,
        text: str = Query("", max_length=2500),
        chunk_id: str | None = Query(None),
    ) -> dict[str, Any]:
        if not chunk_id and len(text.strip()) < 4:
            raise HTTPException(status_code=400, detail="高亮检索文本长度至少为 4 个字符，或提供有效 chunk_id")
        rt = get_runtime()
        row_d, _ = _get_paper_row_by_int_id(rt.db, paper_id)
        boxes = rt.db.get_chunk_bboxes(row_d["doc_id"], page_num, chunk_id=chunk_id, text=text)
        source = "precomputed"
        if not boxes and len(text.strip()) >= 4:
            source = "pymupdf"
            try:
                boxes = rt.renderer.find_highlight_boxes(
                    rel_path=row_d["rel_path"],
                    page_num=page_num,
                    text=text,
                )
            except FileNotFoundError:
                boxes = []
        return {"paperId": paper_id, "pageNum": page_num, "boxes": boxes, "source": source}

    # ── Semantic Search ──

    @router.post("/search/semantic")
    def pa_semantic_search(payload: SemanticSearchPayload) -> dict[str, Any]:
        rt = get_runtime()
        _, by_int_id, doc_to_int = _load_all_papers_mapped(rt)
        selected_docs: list[str] = []
        if payload.paperId is not None and payload.paperId in by_int_id:
            selected_docs = [by_int_id[payload.paperId]["doc_id"]]

        res = rt.retriever.retrieve(
            payload.query,
            selected_doc_ids=selected_docs,
            exclude_intro=payload.excludeIntro,
            top_k=payload.limit,
            score_threshold=0.05,
        )
        return {
            "query": payload.query,
            "paperId": payload.paperId,
            "evidence": _hits_to_evidence_chunks(res.hits, doc_to_int),
        }

    return router
