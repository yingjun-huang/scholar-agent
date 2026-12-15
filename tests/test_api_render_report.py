"""FastAPI contract tests for PNG page rendering, gated HTML export, feedback, and sessions."""

from pathlib import Path

import pymupdf
from fastapi.testclient import TestClient

from scholar_rag.api import AppRuntime, create_app
from scholar_rag.config import Settings
from scholar_rag.db import ScholarDB
from scholar_rag.embeddings import DeterministicTestEmbedder, LexicalTestReranker
from scholar_rag.pdf_render import PdfPageRenderer
from scholar_rag.pipeline import ScholarRAGPipeline
from scholar_rag.retrieval import HybridAcademicRetriever


def _make_sample_pdf(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((72, 90), "FloeD2-Net achieves mIoU of 84.2% on sea ice optical imagery.")
    doc.save(str(path))
    doc.close()


def test_api_endpoints_png_highlight_and_gated_html_report(tmp_path: Path):
    corpus_dir = tmp_path / "corpus"
    rel_pdf = "01_Core_RemoteSensing_and_Imagery/Yang 等 - 2026 - FloeD2-Net.pdf"
    _make_sample_pdf(corpus_dir / rel_pdf)

    db = ScholarDB(tmp_path / "app.db")
    embedder = DeterministicTestEmbedder()
    reranker = LexicalTestReranker()
    text = "FloeD2-Net achieves mIoU of 84.2% on sea ice optical imagery."
    vec = embedder.encode_texts([text])[0]
    db.upsert_paper_and_chunks(
        {
            "doc_id": "doc_yang",
            "filename": "Yang 等 - 2026 - FloeD2-Net.pdf",
            "rel_path": rel_pdf,
            "category": "01_Core_RemoteSensing_and_Imagery",
            "category_label": "遥感影像",
            "title": "FloeD2-Net",
            "authors": "Yang 等",
            "year": 2026,
            "year_label": "2026",
            "short_label": "Yang 等 (2026)",
            "language": "en",
            "page_count": 1,
            "file_size_bytes": 500,
            "sha256": "xyz",
        },
        [{
            "chunk_id": "c1",
            "page_num": 1,
            "chunk_index": 0,
            "language": "en",
            "section_hint": "Results",
            "is_caption_or_table": False,
            "text": text,
            "highlight_probe": "FloeD2-Net achieves mIoU",
            "embedding": vec,
        }],
    )

    chunks, vectors = db.load_all_chunks_with_papers()
    retriever = HybridAcademicRetriever(
        chunks=chunks, vectors=vectors, embedder=embedder, reranker=reranker, rerank_threshold=0.05
    )
    pipeline = ScholarRAGPipeline(db=db, retriever=retriever, llm_mode="offline_mock")
    runtime = AppRuntime(
        settings=Settings(corpus_dir=corpus_dir, db_path=tmp_path / "app.db"),
        db=db,
        retriever=retriever,
        pipeline=pipeline,
        renderer=PdfPageRenderer(corpus_dir),
    )
    client = TestClient(create_app(runtime))

    assert client.get("/").status_code == 200
    assert client.get("/api/v1/health").json()["papers_count"] == 1

    # 1. Valid QA allows HTML export & PNG highlight rendering
    qa = client.post("/api/v1/chat", json={"query": "FloeD2-Net mIoU optical imagery"}).json()
    assert qa["state"] == "SINGLE_QA"
    assert qa["exportable"] is True

    rep = client.get(f"/api/v1/reports/{qa['message_id']}/html")
    assert rep.status_code == 200
    assert "Yang 等 (2026)" in rep.text
    assert "PDF 第 1 页" in rep.text

    png = client.get(
        "/api/v1/papers/doc_yang/pages/1.png",
        params={"highlight": "FloeD2-Net achieves mIoU"},
    )
    assert png.status_code == 200
    assert png.headers["content-type"] == "image/png"
    assert png.content[:8] == b"\x89PNG\r\n\x1a\n"

    # 2. REFUSE blocks HTML export with 409
    ref = client.post("/api/v1/chat", json={"query": "今天股价多少？"}).json()
    assert ref["state"] == "REFUSE"
    assert ref["exportable"] is False
    assert client.get(f"/api/v1/reports/{ref['message_id']}/html").status_code == 409

    # 3. Feedback persistence
    fb = client.post(
        "/api/v1/feedback",
        json={
            "message_id": qa["message_id"],
            "rating": "down",
            "reason_tag": "引用对不上",
            "tester_id": "tester_01",
            "verify_seconds": 4.2,
        },
    )
    assert fb.status_code == 200
    assert client.get("/api/v1/feedback/export").json()["total"] == 1
