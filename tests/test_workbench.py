"""Tests for ScholarAgent workbench services and FastAPI routes."""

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
from scholar_rag.workbench import (
    audit_draft_paragraph,
    build_library_citation_graph,
    extract_literature_matrix,
    get_paper_dossier,
    infer_journal,
)


def _make_pdf(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((72, 90), text)
    doc.save(str(path))
    doc.close()


def _build_workbench_fixture(tmp_path: Path) -> tuple[ScholarDB, HybridAcademicRetriever, TestClient]:
    corpus_dir = tmp_path / "corpus"
    rel_a = "01_Core_RemoteSensing_and_Imagery/Yang 等 - 2026 - FloeD2-Net.pdf"
    rel_b = "01_Core_RemoteSensing_and_Imagery/Stern 等 - 2018 - On reconciling.pdf"
    _make_pdf(corpus_dir / rel_a, "FloeD2-Net uses Sentinel-1 SAR imagery and watershed post-processing.")
    _make_pdf(corpus_dir / rel_b, "Stern et al. recommend MLE over least-squares binning for FSD fitting.")

    db = ScholarDB(tmp_path / "wb.db")
    embedder = DeterministicTestEmbedder()
    reranker = LexicalTestReranker()

    t_a_method = "Our FloeD2-Net dual-branch model processes Sentinel-1 SAR imagery with mIoU 86%."
    t_a_ref = "[1] Stern, H. L. et al. (2018), Elementa, 10.1525/elementa.304."
    t_b_intro = "In previous work, watershed segmentation was widely discussed for ice floes."
    t_b_method = "Maximum likelihood estimation (MLE) avoids binning bias in FSD power-law fitting."

    va_m, vb_i, vb_m = embedder.encode_texts([t_a_method, t_b_intro, t_b_method])

    db.upsert_paper_and_chunks(
        {
            "doc_id": "doc_a",
            "filename": "Yang 等 - 2026 - FloeD2-Net.pdf",
            "rel_path": rel_a,
            "category": "01_Core_RemoteSensing_and_Imagery",
            "category_label": "遥感影像",
            "title": "FloeD2-Net Automatic Ice Floe Identification",
            "authors": "Yang 等",
            "year": 2026,
            "year_label": "2026",
            "short_label": "Yang 等 (2026)",
            "doi": "10.1109/JSTARS.2026.3745919",
            "language": "en",
            "page_count": 1,
            "file_size_bytes": 400,
            "sha256": "hash_a",
        },
        [
            {
                "chunk_id": "a_m",
                "page_num": 1,
                "chunk_index": 0,
                "language": "en",
                "section": "Methods",
                "section_hint": "Methods",
                "weight": 1.2,
                "is_caption_or_table": False,
                "text": t_a_method,
                "highlight_probe": "FloeD2-Net dual-branch model",
                "embedding": va_m,
            },
            {
                "chunk_id": "a_ref",
                "page_num": 1,
                "chunk_index": 1,
                "language": "en",
                "section": "References",
                "section_hint": "References",
                "weight": 0.0,
                "is_caption_or_table": False,
                "text": t_a_ref,
                "highlight_probe": "Stern",
                "embedding": [],
            },
        ],
    )

    db.upsert_paper_and_chunks(
        {
            "doc_id": "doc_b",
            "filename": "Stern 等 - 2018 - On reconciling.pdf",
            "rel_path": rel_b,
            "category": "01_Core_RemoteSensing_and_Imagery",
            "category_label": "遥感影像",
            "title": "On reconciling disparate studies of the sea-ice floe size distribution",
            "authors": "Stern 等",
            "year": 2018,
            "year_label": "2018",
            "short_label": "Stern 等 (2018a)",
            "doi": "10.1525/elementa.304",
            "language": "en",
            "page_count": 1,
            "file_size_bytes": 400,
            "sha256": "hash_b",
        },
        [
            {
                "chunk_id": "b_i",
                "page_num": 1,
                "chunk_index": 0,
                "language": "en",
                "section": "Introduction",
                "section_hint": "Introduction",
                "weight": 1.0,
                "is_caption_or_table": False,
                "text": t_b_intro,
                "highlight_probe": "watershed segmentation",
                "embedding": vb_i,
            },
            {
                "chunk_id": "b_m",
                "page_num": 1,
                "chunk_index": 1,
                "language": "en",
                "section": "Methods",
                "section_hint": "Methods",
                "weight": 1.2,
                "is_caption_or_table": False,
                "text": t_b_method,
                "highlight_probe": "Maximum likelihood estimation",
                "embedding": vb_m,
            },
        ],
    )

    chunks, vectors = db.load_all_chunks_with_papers()
    retriever = HybridAcademicRetriever(
        chunks=chunks, vectors=vectors, embedder=embedder, reranker=reranker, rerank_threshold=0.05
    )
    pipeline = ScholarRAGPipeline(db=db, retriever=retriever, llm_mode="offline_mock")
    runtime = AppRuntime(
        settings=Settings(corpus_dir=corpus_dir, db_path=tmp_path / "wb.db"),
        db=db,
        retriever=retriever,
        pipeline=pipeline,
        renderer=PdfPageRenderer(corpus_dir),
    )
    return db, retriever, TestClient(create_app(runtime))


def test_infer_journal_matches_doi_prefixes():
    assert infer_journal("10.5194/tc-16-1563-2022", "01_Core_RemoteSensing_and_Imagery") == "The Cryosphere"
    assert infer_journal("10.1109/JSTARS.2026.3745919", "01_Core_RemoteSensing_and_Imagery") == "IEEE 遥感期刊"
    assert infer_journal("10.1098/rsta.2021.0259", "01_Core_RemoteSensing_and_Imagery") == "Phil. Trans. A"
    assert infer_journal("10.1002/2015GL065224", "01_Core_RemoteSensing_and_Imagery") == "GRL"
    assert infer_journal("10.1029/2017JC013692", "02_Theoretical_and_Numerical_Models") == "JGR: Oceans"
    assert infer_journal("10.1016/j.dsr2.2010.10.034", "01_Core_RemoteSensing_and_Imagery") == "Deep-Sea Research II"
    assert infer_journal("10.1038/nature13262", "01_Core_RemoteSensing_and_Imagery") == "Nature"
    assert infer_journal("", "学位论文") == "中文学位论文"


def test_workbench_graph_dossier_matrix_audit_and_api_routes(tmp_path: Path):
    db, retriever, client = _build_workbench_fixture(tmp_path)
    graph = build_library_citation_graph(db)
    assert graph["stats"]["citation_edges_count"] == 1
    assert graph["paper_by_id"]["doc_b"]["cited_by_count"] == 1

    dossier = get_paper_dossier(db, graph, "doc_b")
    assert dossier is not None
    assert dossier["cited_by_in_lib"][0]["doc_id"] == "doc_a"

    matrix = extract_literature_matrix(
        db,
        retriever,
        graph,
        doc_ids=["doc_a", "doc_b"],
        columns=[{"key": "m", "label": "核心方法", "query": "FloeD2-Net Sentinel-1 MLE watershed"}],
    )
    assert len(matrix["rows"]) == 2
    assert "Yang 等 (2026)" in matrix["markdown"]

    audit = audit_draft_paragraph(
        db,
        retriever,
        draft_text=(
            "Maximum likelihood estimation (MLE) avoids binning bias in FSD power-law fitting.\n"
            "Watershed segmentation was widely discussed for ice floes."
        ),
    )
    assert audit["summary"]["total_sentences"] == 2
    assert any(s["status"] == "secondary_cite_risk" for s in audit["sentences"])

    # FastAPI route contract checks
    ov = client.get("/api/v1/library/overview").json()
    assert ov["stats"]["papers_count"] == 2
    assert client.get("/api/v1/papers/doc_b/dossier").json()["cited_by_count"] == 1
    mx = client.post("/api/v1/matrix", json={"doc_ids": ["doc_a", "doc_b"], "columns": []}).json()
    assert len(mx["rows"]) == 2
    au = client.post(
        "/api/v1/audit",
        json={"draft_text": "FloeD2-Net dual-branch model processes Sentinel-1 SAR imagery."},
    ).json()
    assert au["summary"]["total_sentences"] == 1


def test_online_pdf_upload_duplicate_bad_file_and_safe_delete(tmp_path: Path):
    _, _, client = _build_workbench_fixture(tmp_path)

    # 1. Reject non-PDF
    bad = client.post("/api/v1/papers/upload?filename=bad.txt&sync=1", content=b"hello")
    assert bad.status_code == 400

    # 2. Build a real fresh PDF in memory & upload synchronously for deterministic check
    doc = pymupdf.open()
    pg = doc.new_page()
    pg.insert_text((72, 90), "Sea ice floe breakup caused by Arctic cyclone wave propagation 2025.")
    pdf_bytes = doc.tobytes()
    doc.close()

    up = client.post(
        "/api/v1/papers/upload?filename=Cyclone_2025_Test.pdf&sync=1",
        content=pdf_bytes,
    )
    assert up.status_code == 200
    job = up.json()
    assert job["status"] == "READY"
    new_doc_id = job["doc_id"]

    # Overview count increased to 3, PNG renders cleanly, and chat finds the newly uploaded paper
    ov = client.get("/api/v1/library/overview").json()
    assert ov["stats"]["papers_count"] == 3
    png = client.get(f"/api/v1/papers/{new_doc_id}/pages/1.png")
    assert png.status_code == 200 and png.content[:8] == b"\x89PNG\r\n\x1a\n"

    qa = client.post(
        "/api/v1/chat",
        json={"query": "Arctic cyclone wave propagation breakup", "selected_doc_ids": [new_doc_id]},
    ).json()
    assert qa["state"] == "SINGLE_QA" and qa["citations"][0]["doc_id"] == new_doc_id

    # 3. Duplicate upload detected by SHA-256
    dup = client.post(
        "/api/v1/papers/upload?filename=Cyclone_Copy.pdf&sync=1",
        content=pdf_bytes,
    )
    assert dup.status_code == 200
    assert dup.json()["status"] == "DUPLICATE"

    # 4. Upload status endpoint works
    st = client.get("/api/v1/papers/upload/status").json()
    assert st["ready_count"] >= 1

    # 5. Delete moves file to _trash/ and refreshes index count back to 2
    dele = client.delete(f"/api/v1/papers/{new_doc_id}")
    assert dele.status_code == 200
    assert client.get("/api/v1/library/overview").json()["stats"]["papers_count"] == 2
    trash_files = list((tmp_path / "uploads" / "_trash").glob("*.pdf"))
    assert len(trash_files) == 1
