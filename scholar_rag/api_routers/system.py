"""System capabilities, diagnostics/traces, health, and legacy /api/v1 compatibility routes."""

from __future__ import annotations

import importlib.util
from pathlib import Path
from typing import Any, Callable

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, JSONResponse, Response
from pydantic import BaseModel, Field

from scholar_rag.ingest import ingest_uploaded_pdf
from scholar_rag.providers.gpu_guard import probe_cuda_liveness
from scholar_rag.report import render_standalone_html_report
from scholar_rag.workbench import audit_draft_paragraph, build_library_citation_graph, extract_literature_matrix


class LegacyChatRequest(BaseModel):
    query: str = Field(..., min_length=1, max_length=2000)
    session_id: str | None = None
    category: str = "all"
    selected_doc_ids: list[str] = Field(default_factory=list)
    year_min: int | None = None
    year_max: int | None = None


class LegacyFeedbackRequest(BaseModel):
    message_id: str
    rating: str = Field(..., pattern="^(up|down)$")
    reason_tag: str = ""
    comment: str = ""
    tester_id: str = "anonymous"
    task_id: str = ""
    verify_seconds: float | None = None


class LegacyMatrixRequest(BaseModel):
    doc_ids: list[str] = Field(..., min_length=2, max_length=15)
    columns: list[dict[str, str]] = Field(default_factory=list)


class LegacyAuditRequest(BaseModel):
    draft_text: str = Field(..., min_length=10, max_length=4000)
    exclude_intro: bool = False
    max_sentences: int = Field(default=10, ge=1, le=20)


def build_system_router(get_runtime: Callable[[], Any]) -> APIRouter:
    router = APIRouter(prefix="/api", tags=["system-v3"])

    @router.get("/health")
    def pa_health() -> dict[str, Any]:
        rt = get_runtime()
        return {
            "status": "ok",
            "papersCount": len(rt.db.list_papers()),
            "chunksCount": len(rt.retriever.chunks),
            "llmMode": rt.pipeline.llm_mode,
        }

    @router.get("/system/capabilities")
    def system_capabilities() -> dict[str, Any]:
        rt = get_runtime()
        cuda_info = probe_cuda_liveness()
        vec_count = len(getattr(rt.retriever, "chunks", []) or [])
        vec_mode = "sqlite_numpy_exact"

        with rt.db.connection(write=False) as conn:
            papers_cnt = int(conn.execute("SELECT COUNT(*) FROM papers;").fetchone()[0])
            parents_cnt = int(conn.execute("SELECT COUNT(*) FROM parents;").fetchone()[0])
            chunks_cnt = int(conn.execute("SELECT COUNT(*) FROM chunks WHERE weight > 0;").fetchone()[0])
            assets_cnt = int(conn.execute("SELECT COUNT(*) FROM paper_assets;").fetchone()[0])
            profiles_cnt = int(conn.execute("SELECT COUNT(*) FROM paper_profiles;").fetchone()[0])
            citations_cnt = int(conn.execute("SELECT COUNT(*) FROM paper_citations;").fetchone()[0])
            fts_cnt = int(conn.execute("SELECT COUNT(*) FROM chunks_fts;").fetchone()[0])

        return {
            "status": "ok",
            "schemaVersion": 3,
            "llmMode": rt.pipeline.llm_mode,
            "llmCacheEnabled": bool(getattr(getattr(rt, "llm_cache", None), "enabled", False)),
            "cuda": cuda_info,
            "packages": {
                "docling": importlib.util.find_spec("docling") is not None,
                "rapidocr": importlib.util.find_spec("rapidocr_onnxruntime") is not None,
                "networkx": importlib.util.find_spec("networkx") is not None,
                "langgraph": importlib.util.find_spec("langgraph") is not None,
            },
            "storage": {
                "papers": papers_cnt,
                "parents": parents_cnt,
                "searchableChunks": chunks_cnt,
                "ftsRows": fts_cnt,
                "vectorBackend": vec_mode,
                "vectorCount": vec_count,
                "qdrantVectors": vec_count,
                "qdrantMode": vec_mode,
                "assets": assets_cnt,
                "profiles": profiles_cnt,
                "citations": citations_cnt,
            },
        }

    @router.get("/system/traces")
    def system_traces(limit: int = Query(30, ge=1, le=100)) -> dict[str, Any]:
        rt = get_runtime()
        return {
            "summary": rt.db.summarize_traces(),
            "traces": rt.db.list_agent_traces(limit=limit),
        }

    return router


def build_legacy_v1_router(get_runtime: Callable[[], Any]) -> APIRouter:
    """Preserve /api/v1/* endpoints tested by test_api_render_report & test_workbench."""
    router = APIRouter(prefix="/api/v1", tags=["legacy-v1"])

    @router.get("/health")
    def health() -> dict[str, Any]:
        rt = get_runtime()
        return {
            "status": "ok",
            "llm_mode": rt.pipeline.llm_mode,
            "papers_count": len(rt.db.list_papers()),
            "chunks_count": len(rt.retriever.chunks),
            "embedder_backend": type(rt.retriever.embedder).__name__,
            "reranker_backend": type(rt.retriever.reranker).__name__,
        }

    @router.get("/papers")
    def list_papers(category: str = Query("all"), search: str = Query("")) -> dict[str, Any]:
        rt = get_runtime()
        items = rt.db.list_papers(category=category, search=search)
        return {"items": items, "total": len(items)}

    @router.get("/papers/{doc_id}/pages/{page_num}.png")
    def get_page_png(doc_id: str, page_num: int, highlight: str = Query("", max_length=240)) -> Response:
        rt = get_runtime()
        paper = rt.db.get_paper(doc_id)
        if not paper:
            raise HTTPException(status_code=404, detail=f"Unknown doc_id: {doc_id}")
        try:
            png_bytes = rt.renderer.render_page_png(rel_path=paper["rel_path"], page_num=page_num, highlight=highlight)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        return Response(content=png_bytes, media_type="image/png")

    @router.get("/papers/{doc_id}/dossier")
    def paper_dossier(doc_id: str) -> dict[str, Any]:
        rt = get_runtime()
        dossier = (rt.library_graph or {}).get("paper_by_id", {}).get(doc_id)
        if not dossier:
            raise HTTPException(status_code=404, detail=f"Unknown doc_id: {doc_id}")
        return dossier

    @router.get("/library/overview")
    def library_overview() -> dict[str, Any]:
        rt = get_runtime()
        if not rt.library_graph:
            rt.library_graph = build_library_citation_graph(rt.db)
        return rt.library_graph

    @router.post("/matrix")
    def matrix_extract(req: LegacyMatrixRequest) -> dict[str, Any]:
        rt = get_runtime()
        return extract_literature_matrix(rt.db, rt.retriever, rt.library_graph, doc_ids=req.doc_ids, columns=req.columns or None)

    @router.post("/audit")
    def audit_draft(req: LegacyAuditRequest) -> dict[str, Any]:
        rt = get_runtime()
        return audit_draft_paragraph(rt.db, rt.retriever, draft_text=req.draft_text, exclude_intro=req.exclude_intro, max_sentences=req.max_sentences)

    @router.get("/papers/upload/status")
    def upload_status() -> dict[str, Any]:
        rt = get_runtime()
        jobs = rt.db.list_ingest_jobs(limit=15)
        return {
            "ready_count": sum(1 for j in jobs if j["status"] == "READY"),
            "pending_count": sum(1 for j in jobs if j["status"] in {"QUEUED", "RUNNING"}),
            "failed_count": sum(1 for j in jobs if j["status"] == "FAILED"),
            "jobs": [
                {"job_id": j["job_id"], "filename": j["filename"], "status": j["status"], "progress": j["stage"]}
                for j in jobs
            ],
        }

    @router.post("/papers/upload")
    async def upload_pdf(
        request: Request,
        filename: str = Query(..., min_length=1, max_length=240),
        category: str = Query("用户上传"),
        sync: int = Query(0, ge=0, le=1),
    ) -> JSONResponse:
        rt = get_runtime()
        safe_name = Path(filename).name
        if not safe_name.lower().endswith(".pdf"):
            raise HTTPException(status_code=400, detail="Only .pdf files are supported")
        raw = await request.body()
        if not raw or len(raw) > 80 * 1024 * 1024:
            raise HTTPException(status_code=400, detail="Empty upload or exceeds 80MB limit")
        if not raw[:5].startswith(b"%PDF"):
            raise HTTPException(status_code=400, detail="Invalid PDF file header")

        import hashlib

        sha = hashlib.sha256(raw).hexdigest()
        existing = rt.db.get_paper_by_sha256(sha)
        if existing is not None:
            return JSONResponse({"status": "DUPLICATE", "doc_id": existing["doc_id"], "paper": existing})

        dest_dir = rt.uploads_root / category
        dest_dir.mkdir(parents=True, exist_ok=True)
        dest_path = dest_dir / safe_name
        dest_path.write_bytes(raw)

        if sync == 1:
            job = rt.ingest_worker.enqueue(dest_path, category=category, filename=safe_name, wait=True)
            doc_id = str(job.get("doc_id") or "")
            paper = rt.db.get_paper(doc_id)
            return JSONResponse({"status": "READY", "job_id": job["job_id"], "doc_id": doc_id, "paper": paper})

        job = rt.ingest_worker.enqueue(dest_path, category=category, filename=safe_name, wait=False)
        return JSONResponse({"status": "accepted", "job_id": job["job_id"]}, status_code=202)

    @router.delete("/papers/{doc_id}")
    def delete_paper(doc_id: str) -> dict[str, Any]:
        import shutil

        rt = get_runtime()
        paper = rt.db.get_paper(doc_id)
        if not paper:
            raise HTTPException(status_code=404, detail=f"Unknown doc_id: {doc_id}")
        with rt._index_lock:
            rt.db.delete_paper(doc_id)
            rel_path = paper.get("rel_path", "")
            uploads_res = rt.uploads_root.resolve()
            if rel_path:
                cand = (uploads_res / rel_path).resolve()
                if cand.is_relative_to(uploads_res) and cand.exists() and cand.is_file():
                    trash_dir = uploads_res / "_trash"
                    trash_dir.mkdir(parents=True, exist_ok=True)
                    shutil.move(str(cand), str(trash_dir / f"{doc_id}_{cand.name}"))
            if getattr(rt, "vector_store", None) is not None:
                rt.vector_store.delete_doc(doc_id)
            rt.reload_index()
        return {"deleted": True, "doc_id": doc_id}

    @router.post("/chat")
    async def chat_sync(req: LegacyChatRequest) -> dict[str, Any]:
        rt = get_runtime()
        return await rt.pipeline.answer(
            session_id=req.session_id,
            query=req.query,
            category=req.category,
            selected_doc_ids=req.selected_doc_ids,
        )

    @router.get("/reports/{message_id}/html", response_class=HTMLResponse)
    def export_report(message_id: str) -> HTMLResponse:
        rt = get_runtime()
        msg = rt.db.get_message(message_id)
        if not msg:
            raise HTTPException(status_code=404, detail=f"Message not found: {message_id}")
        if not msg["exportable"]:
            raise HTTPException(status_code=409, detail=f"Only grounded ANSWER/COMPARE messages are exportable (state={msg['state']})")
        return HTMLResponse(content=render_standalone_html_report(msg))

    @router.post("/feedback")
    def submit_feedback(req: LegacyFeedbackRequest) -> dict[str, Any]:
        rt = get_runtime()
        if not rt.db.get_message(req.message_id):
            raise HTTPException(status_code=404, detail=f"Message not found: {req.message_id}")
        return rt.db.save_feedback(req.model_dump())

    @router.get("/feedback/export")
    def export_feedback() -> dict[str, Any]:
        rt = get_runtime()
        rows = rt.db.list_feedback()
        return {"total": len(rows), "items": rows}

    return router
