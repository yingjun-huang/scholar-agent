"""Unit tests for 6-state Answer State Machine, Comparability Guardrail, and Filter scoping."""

import asyncio
from pathlib import Path

from scholar_rag.db import ScholarDB
from scholar_rag.embeddings import DeterministicTestEmbedder, LexicalTestReranker
from scholar_rag.llm import evaluate_comparability, infer_paper_experimental_profile
from scholar_rag.pipeline import ScholarRAGPipeline
from scholar_rag.retrieval import HybridAcademicRetriever


def _build_fixture_pipeline(tmp_path: Path) -> tuple[ScholarDB, ScholarRAGPipeline]:
    db = ScholarDB(tmp_path / "test.db")
    embedder = DeterministicTestEmbedder()
    reranker = LexicalTestReranker()

    p1 = {
        "doc_id": "doc_yang2026",
        "filename": "Yang 等 - 2026 - FloeD2-Net.pdf",
        "rel_path": "01_Core_RemoteSensing_and_Imagery/Yang 等 - 2026 - FloeD2-Net.pdf",
        "category": "01_Core_RemoteSensing_and_Imagery",
        "category_label": "遥感影像",
        "title": "FloeD2-Net Dual-Branch Network for Sea Ice Floe Extraction",
        "authors": "Yang 等",
        "year": 2026,
        "year_label": "2026",
        "short_label": "Yang 等 (2026)",
        "language": "en",
        "page_count": 12,
        "file_size_bytes": 1000,
        "sha256": "aaa",
    }
    p2 = {
        "doc_id": "doc_ren2015",
        "filename": "Ren 等 - 2015 - SAR sea ice segmentation.pdf",
        "rel_path": "01_Core_RemoteSensing_and_Imagery/Ren 等 - 2015 - SAR sea ice segmentation.pdf",
        "category": "01_Core_RemoteSensing_and_Imagery",
        "category_label": "遥感影像",
        "title": "Effective SAR sea ice image segmentation",
        "authors": "Ren 等",
        "year": 2015,
        "year_label": "2015",
        "short_label": "Ren 等 (2015)",
        "language": "en",
        "page_count": 10,
        "file_size_bytes": 1000,
        "sha256": "bbb",
    }
    c1_text = "Table 3 FloeD2-Net on WorldView high-resolution optical imagery achieves mIoU of 84.2%."
    c2_text = "Our SAR Sentinel-1 segmentation method evaluates F1 score for touching floe separation."

    v1 = embedder.encode_texts([c1_text])[0]
    v2 = embedder.encode_texts([c2_text])[0]

    db.upsert_paper_and_chunks(
        p1,
        [{
            "chunk_id": "c1",
            "page_num": 5,
            "chunk_index": 0,
            "language": "en",
            "section_hint": "Experiments",
            "is_caption_or_table": True,
            "text": c1_text,
            "highlight_probe": "FloeD2-Net on WorldView",
            "embedding": v1,
        }],
    )
    db.upsert_paper_and_chunks(
        p2,
        [{
            "chunk_id": "c2",
            "page_num": 4,
            "chunk_index": 0,
            "language": "en",
            "section_hint": "Results",
            "is_caption_or_table": False,
            "text": c2_text,
            "highlight_probe": "SAR Sentinel-1 segmentation",
            "embedding": v2,
        }],
    )

    chunks, vectors = db.load_all_chunks_with_papers()
    retriever = HybridAcademicRetriever(
        chunks=chunks,
        vectors=vectors,
        embedder=embedder,
        reranker=reranker,
        rerank_threshold=0.05,
    )
    pipe = ScholarRAGPipeline(db=db, retriever=retriever, llm_mode="offline_mock")
    return db, pipe


def test_comparability_guardrail_flags_heterogeneous_sensors_and_metrics(tmp_path: Path):
    _, pipe = _build_fixture_pipeline(tmp_path)
    msg = asyncio.run(
        pipe.answer(
            session_id=None,
            query="对比 Yang 等 FloeD2-Net 和 Ren 等 SAR 海冰分割的方法与指标",
            category="all",
        )
    )
    assert msg["state"] == "COMPARE"
    assert msg["exportable"] is True
    assert msg["table_warning"] is True
    assert msg["comparability"]["comparable"] is False
    assert msg["comparability"]["ban_ranking"] is True
    assert "禁止跨论文直接性能排名" in msg["comparability"]["reason"]


def test_insufficient_compare_downgrades_when_only_one_paper_pinned(tmp_path: Path):
    _, pipe = _build_fixture_pipeline(tmp_path)
    msg = asyncio.run(
        pipe.answer(
            session_id=None,
            query="对比海冰分割方法差异",
            selected_doc_ids=["doc_yang2026"],
        )
    )
    assert msg["state"] == "INSUFFICIENT_COMPARE"


def test_filter_empty_probes_global_corpus(tmp_path: Path):
    _, pipe = _build_fixture_pipeline(tmp_path)
    msg = asyncio.run(
        pipe.answer(
            session_id=None,
            query="FloeD2-Net WorldView optical mIoU",
            category="学位论文",
        )
    )
    assert msg["state"] == "FILTER_EMPTY"
    assert msg["exportable"] is False
    assert msg["global_hit_papers"] >= 1


def test_clarify_and_refuse_states(tmp_path: Path):
    _, pipe = _build_fixture_pipeline(tmp_path)
    clarify_msg = asyncio.run(pipe.answer(session_id=None, query="海冰怎么分割？"))
    assert clarify_msg["state"] == "CLARIFY"
    assert clarify_msg["exportable"] is False
    assert len(clarify_msg["clarify_options"]) >= 2

    refuse_msg = asyncio.run(pipe.answer(session_id=None, query="今天杭州天气和股票行情怎么样？"))
    assert refuse_msg["state"] == "REFUSE"
    assert refuse_msg["exportable"] is False


def test_quoted_paper_ieee_brackets_do_not_break_citation_validation(tmp_path: Path):
    from scholar_rag.llm import OfflineStructuredSynthesizer
    from scholar_rag.pipeline import validate_citations
    from scholar_rag.retrieval import RetrievalHit

    hit = RetrievalHit(
        chunk_id="c1",
        doc_id="d1",
        filename="Yang.pdf",
        rel_path="Yang.pdf",
        category="01_Core_RemoteSensing_and_Imagery",
        category_label="遥感影像",
        title="FloeD2-Net",
        authors="Yang 等",
        year=2026,
        year_label="2026",
        short_label="Yang 等 (2026)",
        page_num=2,
        language="en",
        section_hint="Intro",
        is_caption_or_table=False,
        text="Prior work [50, 51] and [73] struggled with SAR speckle noise.",
        highlight_probe="Prior work",
        rerank_score=0.95,
    )
    md = OfflineStructuredSynthesizer().synthesize(
        query="FloeD2-Net", state="SINGLE_QA", hits=[hit], comparability={}
    )
    ok, warnings = validate_citations(md, [hit])
    assert ok is True, f"Unexpected warnings: {warnings}"


def test_exclude_intro_filters_introduction_and_probes_global_filter_empty(tmp_path: Path):
    db = ScholarDB(tmp_path / "intro.db")
    embedder = DeterministicTestEmbedder()
    reranker = LexicalTestReranker()
    intro_text = "In the introduction, prior work used watershed segmentation for sea ice floes."
    vec = embedder.encode_texts([intro_text])[0]
    db.upsert_paper_and_chunks(
        {
            "doc_id": "doc_a",
            "filename": "A - 2023 - Test.pdf",
            "rel_path": "01_Core_RemoteSensing_and_Imagery/A - 2023 - Test.pdf",
            "category": "01_Core_RemoteSensing_and_Imagery",
            "category_label": "遥感影像",
            "title": "Test Sea Ice Floes",
            "authors": "A 等",
            "year": 2023,
            "year_label": "2023",
            "short_label": "A 等 (2023)",
            "language": "en",
            "page_count": 5,
            "file_size_bytes": 100,
            "sha256": "abc",
        },
        [{
            "chunk_id": "c_intro",
            "page_num": 1,
            "chunk_index": 0,
            "language": "en",
            "section": "Introduction",
            "section_hint": "Introduction",
            "is_caption_or_table": False,
            "text": intro_text,
            "highlight_probe": "prior work used watershed",
            "embedding": vec,
        }],
    )
    chunks, vectors = db.load_all_chunks_with_papers()
    retriever = HybridAcademicRetriever(
        chunks=chunks, vectors=vectors, embedder=embedder, reranker=reranker, rerank_threshold=0.05
    )
    pipe = ScholarRAGPipeline(db=db, retriever=retriever, llm_mode="offline_mock")

    normal = asyncio.run(pipe.answer(session_id=None, query="watershed segmentation sea ice floes", exclude_intro=False))
    assert normal["state"] == "SINGLE_QA"
    assert normal["citations"][0]["section_role"] == "引言/前人综述"

    excluded = asyncio.run(pipe.answer(session_id=None, query="watershed segmentation sea ice floes", exclude_intro=True))
    assert excluded["state"] == "FILTER_EMPTY"
    assert excluded["global_hit_papers"] == 1
    assert "已排除引言转引" in excluded["scope"]["category_label"]
