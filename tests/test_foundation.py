"""Unit tests for ScholarAgent foundation: stable paper_id, FTS5, cache/ledger, calc, memory & ingest worker."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pymupdf

from scholar_rag.db import ScholarDB
from scholar_rag.embeddings import DeterministicTestEmbedder
from scholar_rag.graph_agent.calc import CalculationError, evaluate_safe_arithmetic
from scholar_rag.providers.llm_cache import (
    SqliteLLMCache,
    estimate_deepseek_cost_cny,
    record_llm_usage,
    record_stage_latency,
    track_run_usage,
)
from scholar_rag.services.event_bus import EventBus
from scholar_rag.services.ingest_worker import IngestWorker
from scholar_rag.services.memory_service import SessionMemoryService, compact_history_60_40
from scholar_rag.storage.fts import ensure_fts_populated, search_fts5


def _sample_pdf(path: Path, text: str) -> None:
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((72, 90), text)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(doc.tobytes())
    doc.close()


def test_stable_paper_id_and_fts5_across_reupsert(tmp_path: Path):
    db = ScholarDB(tmp_path / "v3.db")
    embedder = DeterministicTestEmbedder()
    txt1 = "FloeD2-Net segmentation achieves 96.4% precision on Sentinel-1 SAR imagery."
    vec = embedder.encode_texts([txt1])[0]

    paper = {
        "doc_id": "doc_test_1",
        "filename": "Yang - 2026 - FloeD2.pdf",
        "rel_path": "01/Yang.pdf",
        "category": "01_Core_RemoteSensing_and_Imagery",
        "category_label": "遥感影像",
        "title": "FloeD2-Net Sea Ice",
        "authors": "Yang et al.",
        "year": 2026,
        "year_label": "2026",
        "short_label": "Yang (2026)",
        "doi": "10.1000/test1",
        "language": "en",
        "page_count": 1,
        "file_size_bytes": 1200,
        "sha256": "sha_test_1",
    }
    chunks = [
        {
            "chunk_id": "c_v3_1",
            "parent_id": "par_1",
            "page_num": 1,
            "page_start": 1,
            "page_end": 1,
            "chunk_index": 0,
            "language": "en",
            "section": "Methods",
            "text": txt1,
            "highlight_probe": "FloeD2-Net segmentation",
            "bboxes": [{"page": 1, "x0": 0.1, "y0": 0.2, "x1": 0.8, "y1": 0.25}],
            "embedding": vec,
        }
    ]
    parents = [{"parent_id": "par_1", "section": "Methods", "page_start": 1, "page_end": 1, "text": txt1}]

    pid1 = db.upsert_paper_and_chunks(paper, chunks, parents=parents)
    assert pid1 >= 1

    # Re-upserting the same doc_id (simulating re-ingestion) MUST preserve paper_id
    chunks[0]["text"] = txt1 + " Power-law exponent alpha is 2.15."
    pid2 = db.upsert_paper_and_chunks(paper, chunks, parents=parents)
    assert pid2 == pid1

    # Pre-computed bboxes & parent section retrieval work cleanly
    boxes = db.get_chunk_bboxes("doc_test_1", 1, chunk_id="c_v3_1")
    assert len(boxes) == 1 and abs(boxes[0]["x0"] - 0.1) < 1e-4
    pmap = db.get_parents_map(["par_1"])
    assert "par_1" in pmap

    # FTS5 search works directly from incremental upsert
    fts_hits = db.search_fts("FloeD2-Net Sentinel-1", limit=10)
    assert "c_v3_1" in fts_hits

    # Backfill stays idempotent
    with db.connection(write=True) as conn:
        assert ensure_fts_populated(conn) >= 1
        assert "c_v3_1" in search_fts5(conn, "Power-law exponent")


def test_llm_cache_and_usage_ledger(tmp_path: Path):
    cache = SqliteLLMCache(tmp_path / "cache.db", enabled=True)
    msgs = [{"role": "user", "content": "Hello"}]
    key = cache.make_key("deepseek-chat", msgs, temperature=0.0, max_tokens=512)
    assert cache.get(key) is None
    cache.put(key, model="deepseek-chat", text="World", prompt_tokens=100, completion_tokens=20, cache_hit_tokens=80)
    hit = cache.get(key)
    assert hit is not None and hit["text"] == "World"

    with track_run_usage() as bucket:
        record_llm_usage(prompt_tokens=100, completion_tokens=20, cache_hit_tokens=80, cache_miss_tokens=20, local_cache_hit=True)
        record_stage_latency("retrieve_ms", 42.5)
    assert bucket["calls"] == 1
    assert bucket["cache_hits"] == 1
    assert bucket["latencies_ms"]["retrieve_ms"] == 42.5
    assert estimate_deepseek_cost_cny(bucket) > 0.0


def test_safe_arithmetic_and_session_memory(tmp_path: Path):
    res = evaluate_safe_arithmetic("(97.57 - 92.10) / 92.10 * 100")
    assert abs(float(res) - 5.9392) < 0.01

    try:
        evaluate_safe_arithmetic("__import__('os').system('echo hi')")
        assert False, "Should have raised CalculationError"
    except CalculationError:
        pass

    db = ScholarDB(tmp_path / "mem.db")
    mem = SessionMemoryService(db)
    with db.connection(write=True) as conn:
        conn.execute(
            "INSERT INTO pa_chat_sessions (id, title, scope, paper_id, created_at, updated_at) VALUES (1, 't', 'library', NULL, '2026-01-01', '2026-01-01');"
        )
    mem.update(1, user_query="对比 SAR 和光学分割", intent="balanced_compare", active_paper_ids=[1, 2], active_topic="SAR vs Optical")
    mem.update(1, user_query="对比 SAR 和光学分割方法", intent="balanced_compare", active_paper_ids=[1, 2, 3], active_topic="SAR vs Optical")
    loaded = mem.load(1)
    assert loaded["state"]["active_paper_ids"] == [1, 2, 3]
    assert len(loaded["items"]) == 1  # Jaccard deduplicated near-identical query

    compacted = compact_history_60_40(
        [{"role": "user" if i % 2 == 0 else "assistant", "content": f"turn {i} " * 40} for i in range(12)],
        max_chars=500,
    )
    assert len(compacted) < 12


def test_ingest_worker_async_and_event_bus(tmp_path: Path):
    db = ScholarDB(tmp_path / "w.db")
    embedder = DeterministicTestEmbedder()
    bus = EventBus()
    q = bus.subscribe()
    uploads = tmp_path / "uploads"
    pdf_path = uploads / "用户上传" / "Tester - 2025 - Async FSD.pdf"
    _sample_pdf(
        pdf_path,
        "Abstract: High-resolution optical imagery tracks sea ice floe size distribution.",
    )
    worker = IngestWorker(
        db=db,
        uploads_root=uploads,
        embedder=embedder,
        event_bus=bus,
    )
    worker.start()
    try:
        job = worker.enqueue(pdf_path, wait=True)
        assert job["status"] == "READY"
        assert job["paper_id"] >= 1
        chunks, vecs = db.load_all_chunks_with_papers()
        assert len(chunks) >= 1 and len(vecs) >= 1

        events = []
        while not q.empty():
            events.append(q.get_nowait())
        stages = [e["data"].get("stage") for e in events if e.get("category") == "ingest_job"]
        assert "QUEUED" in stages and "READY" in stages
    finally:
        worker.stop()
        bus.unsubscribe(q)
