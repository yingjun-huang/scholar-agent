"""Full multimodal corpus ingestion: PDF health probe, Parent-Child chunking, SQLite exact vectors, FTS5, Assets & Audit."""

from __future__ import annotations

import argparse
import json
import os
import re
import socket
import sys
import time
from collections import Counter
from pathlib import Path

os.environ.setdefault("HF_HUB_OFFLINE", "1")
ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scholar_rag.config import Settings
from scholar_rag.db import ScholarDB
from scholar_rag.embeddings import LocalBgeM3OnnxEmbedder
from scholar_rag.ingest import assign_disambiguated_short_labels
from scholar_rag.parsing.docling_parser import extract_document
from scholar_rag.parsing.metadata import extract_citation_edges

_GLUED_CHECK_RE = re.compile(
    r"\b(?:inthe|ofthe|tothe|forthe|bythe|onthe|withthe|andthe|fromthe|usingthis|toapproximately|finalprediction|wasconfigured|iceconcentration)\b",
    re.I,
)


def _port_open(port: int = 8010) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(0.4)
        return s.connect_ex(("127.0.0.1", port)) == 0


def run_reingest(*, use_docling: bool = False, limit: int | None = None) -> dict:
    if _port_open(8010):
        raise RuntimeError("Port 8010 is currently active; stop the server before rebuilding the SQLite index.")

    cfg = Settings.from_env()
    db = ScholarDB(cfg.db_path)
    db.init_schema()

    existing_pids = {r["doc_id"]: r["paper_id"] for r in db.list_papers()}
    pdf_files = sorted(cfg.corpus_dir.rglob("*.pdf"))
    if limit:
        pdf_files = pdf_files[:limit]

    t0 = time.perf_counter()
    extracted: list[dict] = []
    seen_sha: set[str] = set()
    errors: list[dict] = []

    for idx, pdf_path in enumerate(pdf_files, start=1):
        try:
            res = extract_document(
                pdf_path,
                cfg.corpus_dir,
                assets_dir=cfg.assets_dir,
                use_docling=use_docling,
                extract_figures=True,
            )
            sha = res["paper"]["sha256"]
            if sha in seen_sha:
                continue
            seen_sha.add(sha)
            extracted.append(res)
            if idx % 5 == 0 or idx == len(pdf_files):
                print(f"[parse] {idx}/{len(pdf_files)} -> {res['paper']['filename']} (tables={sum(1 for a in res['assets'] if a['asset_type']=='table')}, figs={sum(1 for a in res['assets'] if a['asset_type']=='figure')})")
        except Exception as exc:
            errors.append({"file": str(pdf_path), "error": str(exc)})
            print(f"[ERROR] {pdf_path.name}: {exc}")

    assign_disambiguated_short_labels([e["paper"] for e in extracted])

    # Batch encode searchable chunks globally
    all_texts: list[str] = []
    chunk_refs: list[dict] = []
    for e in extracted:
        p = e["paper"]
        for c in e["chunks"]:
            if float(c.get("weight", 1.0)) <= 0.0:
                c["embedding"] = None
                continue
            all_texts.append(f"[{p['short_label']} | {c['section']} | {c.get('asset_type', 'text')}] {c['text']}")
            chunk_refs.append(c)

    print(f"[embed] encoding {len(all_texts)} searchable chunks...")
    embedder = LocalBgeM3OnnxEmbedder(cfg.bge_m3_snapshot_dir)
    if all_texts:
        vecs = embedder.encode_texts(all_texts, batch_size=24)
        for c, v in zip(chunk_refs, vecs):
            c["embedding"] = v
    print(f"[db] upserting {len(extracted)} papers to SQLite...")

    refs_by_doc: dict[str, str] = {}
    papers_for_edges: list[dict] = []
    preserved_ok = True
    for e in extracted:
        p = e["paper"]
        pid = db.upsert_paper_and_chunks(
            p,
            e["chunks"],
            parents=e["parents"],
            assets=e["assets"],
            profile=e["profile"],
        )
        if p["doc_id"] in existing_pids and existing_pids[p["doc_id"]] != pid:
            preserved_ok = False
        p["paper_id"] = pid
        papers_for_edges.append(p)
        if e.get("refs_text"):
            refs_by_doc[p["doc_id"]] = e["refs_text"]

    edges = extract_citation_edges(papers_for_edges, refs_by_doc)
    db.upsert_paper_citations(edges)

    records, vec_matrix = db.load_all_chunks_with_papers()
    vector_count = int(vec_matrix.shape[0]) if vec_matrix.ndim == 2 else 0

    # Audit metrics
    sec_counts = Counter(r["section"] for r in records)
    total_search = max(1, len(records))
    front_pct = round(100.0 * sec_counts.get("Front matter", 0) / total_search, 2)
    glued_chunks = sum(1 for r in records if _GLUED_CHECK_RE.search(r["text"]))
    glued_pct = round(100.0 * glued_chunks / total_search, 2)
    short_chunks = sum(1 for r in records if len(r["text"]) < 80)
    short_pct = round(100.0 * short_chunks / total_search, 2)
    bbox_ok = sum(1 for r in records if r.get("bboxes_json") and r["bboxes_json"] != "[]")
    bbox_pct = round(100.0 * bbox_ok / total_search, 2)
    table_chunks = sum(1 for r in records if r.get("asset_type") == "table")

    yang_tables = [
        r["text"][:260]
        for r in records
        if "Yang" in r.get("short_label", "") and "FloeD2" in r.get("title", "") and r.get("asset_type") == "table"
    ]
    nagi_tables = [
        r["text"][:260]
        for r in records
        if "Nagi" in r.get("short_label", "") and r.get("asset_type") == "table"
    ]

    with db.connection(write=False) as conn:
        fig_cnt = int(conn.execute("SELECT COUNT(*) FROM paper_assets WHERE asset_type='figure';").fetchone()[0])
        tbl_cnt = int(conn.execute("SELECT COUNT(*) FROM paper_assets WHERE asset_type='table';").fetchone()[0])
        par_cnt = int(conn.execute("SELECT COUNT(*) FROM parents;").fetchone()[0])
        prof_cnt = int(conn.execute("SELECT COUNT(*) FROM paper_profiles;").fetchone()[0])
        li_garbled = sum(
            str(r["text"]).count("■")
            for r in records
            if "李钦岚" in str(r.get("short_label", "")) or "李钦岚" in str(r.get("filename", ""))
        )

    audit = {
        "elapsed_sec": round(time.perf_counter() - t0, 2),
        "papers_indexed": len(extracted),
        "paper_ids_preserved": preserved_ok,
        "parents_count": par_cnt,
        "searchable_chunks": len(records),
        "sqlite_vectors": vector_count,
        "figure_assets": fig_cnt,
        "table_assets": tbl_cnt,
        "table_chunks": table_chunks,
        "profiles_count": prof_cnt,
        "citation_edges": len(edges),
        "front_matter_pct": front_pct,
        "glued_words_pct": glued_pct,
        "short_under80_pct": short_pct,
        "bbox_coverage_pct": bbox_pct,
        "yang_2026_table_chunks": len(yang_tables),
        "nagi_2021_table_chunks": len(nagi_tables),
        "liqinlan_garbled_boxes": li_garbled,
        "errors": errors,
        "sections_breakdown": dict(sec_counts),
    }
    report_out = cfg.db_path.parent / "parsing_audit.json"
    report_out.write_text(json.dumps(audit, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(audit, ensure_ascii=False, indent=2))
    return audit


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--docling", action="store_true")
    ap.add_argument("--limit", type=int, default=None)
    args = ap.parse_args()
    run_reingest(use_docling=args.docling, limit=args.limit)
