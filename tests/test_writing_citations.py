"""Tests for 1-to-1 writing draft retrieval, citation re-indexing, and rawChunkId alignment."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from scholar_rag.api import AppRuntime, create_app
from scholar_rag.api_routers.writing import realign_draft_citations
from scholar_rag.config import Settings
from scholar_rag.db import ScholarDB
from scholar_rag.embeddings import DeterministicTestEmbedder, LexicalTestReranker
from scholar_rag.pdf_render import PdfPageRenderer
from scholar_rag.pipeline import ScholarRAGPipeline
from scholar_rag.retrieval import HybridAcademicRetriever, RetrievalHit


def _dummy_hit(doc_id: str, chunk_id: str, title: str, short_label: str, year: int = 2024) -> RetrievalHit:
    return RetrievalHit(
        chunk_id=chunk_id,
        doc_id=doc_id,
        filename=f"{short_label}.pdf",
        rel_path=f"01/{short_label}.pdf",
        category="01_Core_RemoteSensing_and_Imagery",
        category_label="遥感影像",
        title=title,
        authors="Author",
        year=year,
        year_label=str(year),
        short_label=short_label,
        doi="",
        page_num=3,
        page_start=3,
        page_end=3,
        language="en",
        section="Methods",
        section_hint="Methods",
        weight=1.0,
        is_caption_or_table=False,
        text="Sea ice floe segmentation excerpt.",
        highlight_probe="Sea ice floe segmentation",
        final_score=0.85,
    )


def test_realign_draft_citations_reindexes_contiguously_and_strips_invalid():
    hits = [
        _dummy_hit("d1", "c1", "Paper One", "One (2021)", 2021),
        _dummy_hit("d2", "c2", "Paper Two", "Two (2022)", 2022),
        _dummy_hit("d3", "c3", "Paper Three", "Three (2023)", 2023),
    ]
    refs = [
        {"index": 1, "paperId": 1, "title": "Paper One", "formatted": "[1] One"},
        {"index": 2, "paperId": 2, "title": "Paper Two", "formatted": "[2] Two"},
        {"index": 3, "paperId": 3, "title": "Paper Three", "formatted": "[3] Three"},
    ]
    ev_list = [
        {"index": 1, "rawChunkId": "c1", "paperId": 1, "content": "x1"},
        {"index": 2, "rawChunkId": "c2", "paperId": 2, "content": "x2"},
        {"index": 3, "rawChunkId": "c3", "paperId": 3, "content": "x3"},
    ]
    by_int_id = {
        1: {"doc_id": "d1", "title": "Paper One", "authors": "A1", "year": 2021},
        2: {"doc_id": "d2", "title": "Paper Two", "authors": "A2", "year": 2022},
        3: {"doc_id": "d3", "title": "Paper Three", "authors": "A3", "year": 2023},
    }
    doc_to_int = {"d1": 1, "d2": 2, "d3": 3}

    draft = "First claim [3], second claim [1], hallucinated [99], and repeat [3]."
    aligned_draft, aligned_refs, aligned_ev = realign_draft_citations(
        draft,
        hits,
        refs,
        ev_list,
        citation_style="gbt7714",
        by_int_id=by_int_id,
        doc_to_int=doc_to_int,
    )

    assert aligned_draft == "First claim [1], second claim [2], hallucinated , and repeat [1]."
    assert [r["index"] for r in aligned_refs] == [1, 2]
    assert [r["paperId"] for r in aligned_refs] == [3, 1]
    assert [e["index"] for e in aligned_ev] == [1, 2]
    assert [e["rawChunkId"] for e in aligned_ev] == ["c3", "c1"]


def test_writing_draft_endpoint_returns_one_to_one_evidence_and_raw_chunk_id(tmp_path: Path):
    db = ScholarDB(tmp_path / "app.db")
    embedder = DeterministicTestEmbedder()
    reranker = LexicalTestReranker()
    corpus_dir = tmp_path / "corpus"
    corpus_dir.mkdir(parents=True, exist_ok=True)

    for idx, (doc_id, title, txt) in enumerate(
        [
            ("d1", "FloeD2-Net SAR segmentation", "FloeD2-Net uses Sentinel-1 SAR for sea ice floe segmentation."),
            ("d2", "Optical FSD watershed", "High-resolution optical imagery with watershed extracts Arctic floes."),
        ],
        start=1,
    ):
        vec = embedder.encode_texts([txt])[0]
        db.upsert_paper_and_chunks(
            {
                "doc_id": doc_id,
                "filename": f"Paper{idx}.pdf",
                "rel_path": f"01/Paper{idx}.pdf",
                "category": "01_Core_RemoteSensing_and_Imagery",
                "category_label": "遥感影像",
                "title": title,
                "authors": f"Author{idx}",
                "year": 2020 + idx,
                "year_label": str(2020 + idx),
                "short_label": f"Author{idx} ({2020 + idx})",
                "doi": "",
                "language": "en",
                "page_count": 5,
                "file_size_bytes": 1000,
                "sha256": f"sha_{idx}",
            },
            [
                {
                    "chunk_id": f"{doc_id}_c1",
                    "page_num": 2,
                    "page_start": 2,
                    "page_end": 2,
                    "chunk_index": 0,
                    "language": "en",
                    "section": "Methods",
                    "section_hint": "Methods",
                    "is_caption_or_table": False,
                    "text": txt,
                    "highlight_probe": txt[:30],
                    "embedding": vec,
                }
            ],
        )

    chunks, vectors = db.load_all_chunks_with_papers()
    retriever = HybridAcademicRetriever(
        chunks=chunks, vectors=vectors, embedder=embedder, reranker=reranker, rerank_threshold=0.01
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

    res = client.post(
        "/api/writing/draft",
        json={
            "topic": "SAR and optical sea ice floe segmentation",
            "scope": "library",
            "writingType": "literature-review",
            "language": "zh",
            "length": "standard",
            "citationStyle": "gbt7714",
        },
    )
    assert res.status_code == 200
    data = res.json()
    ev_idxs = [e["index"] for e in data["evidence"]]
    ref_idxs = [r["index"] for r in data["references"]]
    assert ev_idxs == ref_idxs == [1, 2]
    assert all(e.get("rawChunkId") for e in data["evidence"])

    # P0-1 regression: editing draft and calling /api/writing/export with existing references
    # must preserve exact paper mapping (deleting [1] compacts [2]->[1] pointing to the 2nd paper, NOT hits[0])
    second_paper_id = data["references"][1]["paperId"]
    second_chunk_id = data["evidence"][1]["rawChunkId"]
    exp_res = client.post(
        "/api/writing/export",
        json={
            "topic": "SAR and optical sea ice floe segmentation",
            "scope": "library",
            "writingType": "literature-review",
            "language": "zh",
            "length": "standard",
            "citationStyle": "apa",
            "outline": data["outline"],
            "draft": "Edited claim keeping only the second reference [2].",
            "references": data["references"],
            "evidence": data["evidence"],
        },
    )
    assert exp_res.status_code == 200
    exp_data = exp_res.json()
    assert exp_data["draft"] == "Edited claim keeping only the second reference [1]."
    assert len(exp_data["references"]) == 1
    assert exp_data["references"][0]["index"] == 1
    assert exp_data["references"][0]["paperId"] == second_paper_id
    assert exp_data["evidence"][0]["rawChunkId"] == second_chunk_id

    # P1-6 regression: /api/chat/export-html renders standalone HTML brief with citation anchors
    html_res = client.post(
        "/api/chat/export-html",
        json={
            "query": "Compare SAR and optical segmentation",
            "answer": "FloeD2-Net uses SAR [1] while watershed uses optical imagery [2].",
            "evidence": [
                {
                    "chunkId": 1,
                    "rawChunkId": "d1_c1",
                    "paperId": data["references"][0]["paperId"],
                    "paperTitle": "Author1 (2021)",
                    "chunkIndex": 0,
                    "pageNum": 2,
                    "section": "Methods",
                    "sectionRole": "一手方法",
                    "content": "FloeD2-Net uses Sentinel-1 SAR.",
                    "similarity": 0.91,
                },
                {
                    "chunkId": 2,
                    "rawChunkId": "d2_c1",
                    "paperId": data["references"][1]["paperId"],
                    "paperTitle": "Author2 (2022)",
                    "chunkIndex": 0,
                    "pageNum": 2,
                    "section": "Methods",
                    "sectionRole": "一手方法",
                    "content": "Watershed extracts Arctic floes.",
                    "similarity": 0.88,
                },
            ],
            "latencyMs": 1200,
        },
    )
    assert html_res.status_code == 200
    assert "<!DOCTYPE html>" in html_res.text
    assert 'href="#ref-1"' in html_res.text
    assert "FloeD2-Net uses Sentinel-1 SAR." in html_res.text


def test_scope_isolation_skill_acl_and_ood_author_hints(tmp_path: Path):
    from scholar_rag.citation_graph import CitationGraph
    from scholar_rag.graph_agent.skill_loader import SkillLoader
    from scholar_rag.graph_agent.tools import ScholarToolRuntime
    from scholar_rag.retrieval import _extract_query_author_year_hints

    # 1. P1-3 regression: English query starters & domain nouns must not become false-positive author hints
    authors, years = _extract_query_author_year_hints("Write Python quicksort using Arctic Sea Ice Sentinel data")
    assert authors == set()
    assert years == set()
    authors2, years2 = _extract_query_author_year_hints("Compare Hwang 2017 and Stern 2018 floe size")
    assert {"hwang", "stern"}.issubset(authors2)
    assert years2 == {2017, 2018}

    # 2. P0-4 regression: 1-hop CitationGraph expansion must NEVER leak outside selected_doc_ids
    db = ScholarDB(tmp_path / "iso.db")
    embedder = DeterministicTestEmbedder()
    reranker = LexicalTestReranker()
    for idx, (did, txt) in enumerate(
        [
            ("d1", "Sentinel-1 SAR sea ice floe segmentation method."),
            ("d2", "Sentinel-1 SAR sea ice floe segmentation neighbor paper."),
        ],
        start=1,
    ):
        db.upsert_paper_and_chunks(
            {
                "doc_id": did,
                "filename": f"P{idx}.pdf",
                "rel_path": f"01/P{idx}.pdf",
                "category": "01_Core_RemoteSensing_and_Imagery",
                "category_label": "遥感影像",
                "title": f"Paper {idx}",
                "authors": f"Auth{idx}",
                "year": 2022 + idx,
                "year_label": str(2022 + idx),
                "short_label": f"Auth{idx} ({2022 + idx})",
                "doi": "",
                "language": "en",
                "page_count": 3,
                "file_size_bytes": 500,
                "sha256": f"h{idx}",
            },
            [
                {
                    "chunk_id": f"{did}_c0",
                    "page_num": 1,
                    "page_start": 1,
                    "page_end": 1,
                    "chunk_index": 0,
                    "language": "en",
                    "section": "Methods",
                    "section_hint": "Methods",
                    "is_caption_or_table": False,
                    "text": txt,
                    "highlight_probe": txt[:20],
                    "embedding": embedder.encode_texts([txt])[0],
                }
            ],
        )
    db.upsert_paper_citations([{"src_doc_id": "d1", "dst_doc_id": "d2", "raw_ref": "Auth2", "match_type": "author_year"}])
    chunks, vectors = db.load_all_chunks_with_papers()
    papers_map = {p["doc_id"]: p for p in db.list_papers()}
    cgraph = CitationGraph(db.list_paper_citations(), papers_map)
    retriever = HybridAcademicRetriever(
        chunks=chunks,
        vectors=vectors,
        embedder=embedder,
        reranker=reranker,
        rerank_threshold=0.01,
        db=db,
        citation_graph=cgraph,
    )
    scoped = retriever.retrieve("Sentinel-1 SAR sea ice floe segmentation", selected_doc_ids=["d1"], top_k=5)
    assert {h.doc_id for h in scoped.hits} == {"d1"}

    # 3. P1-2 regression: SkillContract allowed_tools runtime enforcement
    skills_dir = Path(__file__).resolve().parent.parent / "skills"
    loader = SkillLoader(skills_dir)
    rt_tools = ScholarToolRuntime(
        db=db,
        retriever=retriever,
        citation_graph=cgraph,
        skill_loader=loader,
    )
    rt_tools.execute("load_skill", {"skill_name": "panoramic-survey"})
    # `inspect_asset` is NOT in panoramic-survey's allowed_tools
    blocked = rt_tools.execute("inspect_asset", {"paper_id": next(iter(rt_tools.papers_by_int)), "asset_type": "table"})
    assert blocked.ok is False
    assert blocked.error_code == "FORBIDDEN_BY_SKILL"
