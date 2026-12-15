"""ScholarAgent workbench services: journal/citation graph, dossier, Table-1 matrix extraction, and draft audit."""

from __future__ import annotations

import csv
import io
import re
from typing import Any

from scholar_rag.cleaning import (
    _REF_DOI_RE,
    _match_library_paper,
    parse_author_year_references,
    parse_references,
)
from scholar_rag.db import ScholarDB
from scholar_rag.pipeline import build_citation_payload, section_role_label
from scholar_rag.retrieval import HybridAcademicRetriever

DEFAULT_MATRIX_COLUMNS: list[dict[str, str]] = [
    {
        "key": "sensor_data",
        "label": "数据源与分辨率",
        "query": "satellite sensor imagery dataset Sentinel-1 MODIS Landsat WorldView optical SAR spatial resolution pixel size study area",
    },
    {
        "key": "method",
        "label": "核心方法与流程",
        "query": "proposed method algorithm architecture segmentation classification watershed GVF SAM U-Net parameterization workflow",
    },
    {
        "key": "metrics",
        "label": "统计/评价口径",
        "query": "evaluation metrics accuracy mIoU F1 IoU RMSE MAE power-law exponent alpha MLE KS test perimeter density FPD",
    },
    {
        "key": "validation_limit",
        "label": "验证与局限",
        "query": "validation ground truth limitation error bias uncertainty missed floes melt pond touching floes drawback conclusion",
    },
]

_SENT_SPLIT_RE = re.compile(r"(?<=[。！？；])\s*|(?<=[\.\!\?])\s+|\n+")
_HISTORICAL_AUTHOR_RE = re.compile(
    r"\b(?:Rothrock|Thorndike|Perovich|Toyota|Steer|Weeks|Hibler|Wadhams|Maykut|Untersteiner)\b",
    re.I,
)
_SENT_YEAR_RE = re.compile(r"\b((?:19\d{2}|200\d|201[0-4]))\b")
_IN_CHUNK_CITE_RE = re.compile(r"(?:\[\d{1,3}\]|et\s+al\.|等人|\(\s*(?:19|20)\d{2}\s*\))", re.I)


def _has_inbody_secondary_risk(sentence: str, top_cit: dict[str, Any]) -> bool:
    """Detect when a body/methods chunk is actually citing an earlier foundational work."""
    short_lbl = str(top_cit.get("short_label") or "")
    chunk_txt = str(top_cit.get("text") or "")
    has_cite_marker = bool(_IN_CHUNK_CITE_RE.search(chunk_txt)) or bool(top_cit.get("cited_refs"))
    if not has_cite_marker:
        return False

    for m_auth in _HISTORICAL_AUTHOR_RE.finditer(sentence):
        if m_auth.group(0).lower() not in short_lbl.lower():
            return True
    for m_yr in _SENT_YEAR_RE.finditer(sentence):
        if m_yr.group(1) not in short_lbl:
            return True
    return False


def infer_journal(doi: str, category: str) -> str:
    """Infer exact journal/venue from verified DOI prefix or corpus category."""
    if category == "学位论文":
        return "中文学位论文"
    if category == "用户上传":
        d_low = (doi or "").lower()
        if not d_low:
            return "用户上传 PDF"
    d = (doi or "").lower()
    if "10.5194/tc-" in d or "10.5194/egusphere-" in d:
        return "The Cryosphere"
    if "10.5194/gmd-" in d:
        return "GMD"
    if "10.1109/jstars" in d or "10.1109/tgrs" in d or "10.1109/igarss" in d:
        return "IEEE 遥感期刊"
    if "10.1029/" in d or "10.1002/" in d:
        if "gl" in d:
            return "GRL"
        if "ea" in d:
            return "Earth & Space Science"
        return "JGR: Oceans"
    if "10.1525/elementa" in d:
        return "Elementa"
    if "10.3390/rs" in d:
        return "Remote Sensing"
    if "10.1038/nature" in d:
        return "Nature"
    if "10.1038/srep" in d:
        return "Scientific Reports"
    if "10.1016/j.dsr2" in d:
        return "Deep-Sea Research II"
    if "10.1016/j.oceaneng" in d:
        return "Ocean Engineering"
    if "10.1016/j.jag" in d:
        return "JAG"
    if "10.1016/j.polar" in d:
        return "Polar Science"
    if "10.1016/" in d:
        return "Elsevier"
    if "10.1098/rsta" in d:
        return "Phil. Trans. A"
    if "10.3389/feart" in d:
        return "Frontiers in Earth Science"
    if "10.1214/" in d:
        return "Annals of Applied Statistics"
    return "其他期刊/预印本"


def _compact_cell_text(text: str, max_len: int = 145) -> str:
    clean = re.sub(r"\s+", " ", text).strip()
    clean = re.sub(r"\[(\d+(?:\s*[,–\-]\s*\d+)*)\]", r"(\1)", clean)
    if len(clean) <= max_len:
        return clean
    return clean[:max_len].rstrip() + "…"


def build_library_citation_graph(db: ScholarDB) -> dict[str, Any]:
    """Build in-library directed citation graph, journal breakdown, and per-doc section index once at startup."""
    papers = db.list_papers()
    paper_by_id = {p["doc_id"]: p for p in papers}

    sections_by_doc: dict[str, list[dict[str, Any]]] = {}
    searchable_chunks = 0
    with db.connection(write=False) as conn:
        sec_rows = conn.execute(
            """
            SELECT doc_id, section, COUNT(*) AS cnt, MIN(page_start) AS first_page
            FROM chunks
            WHERE weight > 0
            GROUP BY doc_id, section
            ORDER BY first_page ASC, section ASC;
            """
        ).fetchall()
        for r in sec_rows:
            cnt = int(r["cnt"])
            searchable_chunks += cnt
            sections_by_doc.setdefault(r["doc_id"], []).append(
                {
                    "section": r["section"],
                    "section_role": section_role_label(r["section"]),
                    "chunk_count": cnt,
                    "first_page": int(r["first_page"]),
                }
            )

        refs_rows = conn.execute(
            "SELECT doc_id, text FROM chunks WHERE section = 'References' ORDER BY doc_id, chunk_index ASC;"
        ).fetchall()
        refs_by_doc: dict[str, list[str]] = {}
        for r in refs_rows:
            refs_by_doc.setdefault(r["doc_id"], []).append(r["text"])

        preview_rows = conn.execute(
            """
            SELECT doc_id, text, section, chunk_index FROM chunks
            WHERE weight > 0 AND section IN ('Abstract', 'Front matter', 'Body', 'Methods')
            ORDER BY doc_id, CASE section WHEN 'Abstract' THEN 0 WHEN 'Front matter' THEN 1 ELSE 2 END, chunk_index ASC;
            """
        ).fetchall()
        preview_by_doc: dict[str, str] = {}
        for r in preview_rows:
            if r["doc_id"] not in preview_by_doc:
                preview_by_doc[r["doc_id"]] = re.sub(r"\s+", " ", r["text"]).strip()[:170]
        sc_cnt, msg_cnt = db.count_sessions_and_messages()

    edges_out: dict[str, list[str]] = {p["doc_id"]: [] for p in papers}
    edges_in: dict[str, list[str]] = {p["doc_id"]: [] for p in papers}
    edge_pairs: set[tuple[str, str]] = set()

    stored_citations = db.list_paper_citations() if hasattr(db, "list_paper_citations") else []
    if stored_citations:
        for row in stored_citations:
            src = str(row.get("src_doc_id") or "")
            dst = str(row.get("dst_doc_id") or "")
            if src in edges_out and dst in edges_in and src != dst and (src, dst) not in edge_pairs:
                edge_pairs.add((src, dst))
                edges_out[src].append(dst)
                edges_in[dst].append(src)
    else:
        for p in papers:
            doc_id = p["doc_id"]
            refs_text = "\n".join(refs_by_doc.get(doc_id, []))
            if not refs_text:
                continue
            num_map = parse_references(refs_text)
            entries = list(num_map.values()) if num_map else list(parse_author_year_references(refs_text).values())
            for txt in entries:
                dm = _REF_DOI_RE.search(txt)
                doi = dm.group(0).rstrip(".,;") if dm else None
                matched = _match_library_paper(txt, doi, papers, doc_id)
                if matched:
                    dst = matched["doc_id"]
                    if (doc_id, dst) not in edge_pairs:
                        edge_pairs.add((doc_id, dst))
                        edges_out[doc_id].append(dst)
                        edges_in[dst].append(doc_id)

    journal_counts: dict[str, int] = {}
    category_counts: dict[str, int] = {}
    papers_enriched: list[dict[str, Any]] = []
    for p in papers:
        journal = infer_journal(p.get("doi", ""), p.get("category", ""))
        journal_counts[journal] = journal_counts.get(journal, 0) + 1
        cat = p.get("category_label") or p.get("category", "")
        category_counts[cat] = category_counts.get(cat, 0) + 1
        enriched = dict(p)
        enriched["journal"] = journal
        enriched["cites_in_lib_count"] = len(edges_out.get(p["doc_id"], []))
        enriched["cited_by_count"] = len(edges_in.get(p["doc_id"], []))
        enriched["sections"] = sections_by_doc.get(p["doc_id"], [])
        enriched["abstract_preview"] = preview_by_doc.get(p["doc_id"], "")
        papers_enriched.append(enriched)

    stats = {
        "papers_count": len(papers),
        "total_pages": sum(int(p.get("page_count", 0)) for p in papers),
        "searchable_chunks": searchable_chunks,
        "dois_count": sum(1 for p in papers if (p.get("doi") or "").strip()),
        "citation_edges_count": len(edge_pairs),
        "sessions_count": sc_cnt,
        "messages_count": msg_cnt,
        "journal_counts": dict(sorted(journal_counts.items(), key=lambda kv: (-kv[1], kv[0]))),
        "category_counts": category_counts,
    }
    return {
        "stats": stats,
        "papers_enriched": papers_enriched,
        "paper_by_id": {p["doc_id"]: p for p in papers_enriched},
        "edges_out": edges_out,
        "edges_in": edges_in,
    }


def _mini_paper_ref(p: dict[str, Any]) -> dict[str, Any]:
    return {
        "doc_id": p["doc_id"],
        "short_label": p["short_label"],
        "title": p["title"],
        "year_label": p["year_label"],
        "journal": p.get("journal", ""),
        "doi": p.get("doi", ""),
    }


def get_paper_dossier(db: ScholarDB, graph: dict[str, Any], doc_id: str) -> dict[str, Any] | None:
    """Return enriched single-paper profile, section outline, abstract preview, and bidirectional library links."""
    paper = graph["paper_by_id"].get(doc_id)
    if paper is None:
        return None

    with db.connection(write=False) as conn:
        row = conn.execute(
            """
            SELECT text, page_start, section FROM chunks
            WHERE doc_id = ? AND weight > 0 AND section IN ('Abstract', 'Front matter')
            ORDER BY CASE section WHEN 'Abstract' THEN 0 ELSE 1 END, chunk_index ASC
            LIMIT 1;
            """,
            (doc_id,),
        ).fetchone()
    abstract_preview = ""
    if row:
        abstract_preview = re.sub(r"\s+", " ", row["text"]).strip()[:600]

    by_id = graph["paper_by_id"]
    cites_in_lib = sorted(
        [_mini_paper_ref(by_id[dst]) for dst in graph["edges_out"].get(doc_id, []) if dst in by_id],
        key=lambda x: x["short_label"],
    )
    cited_by_in_lib = sorted(
        [_mini_paper_ref(by_id[src]) for src in graph["edges_in"].get(doc_id, []) if src in by_id],
        key=lambda x: x["short_label"],
    )

    return {
        **paper,
        "abstract_preview": abstract_preview,
        "cites_in_lib": cites_in_lib,
        "cited_by_in_lib": cited_by_in_lib,
    }


def rebuild_matrix_exports(
    cols: list[dict[str, str]],
    rows: list[dict[str, Any]],
) -> tuple[str, str]:
    """Rebuild Markdown and CSV exports after structured summarization updates cell summaries/citations."""
    md_headers = ["文献", "期刊 / 分类"] + [c["label"] for c in cols]
    md_lines = [
        "| " + " | ".join(md_headers) + " |",
        "| " + " | ".join(":---" for _ in md_headers) + " |",
    ]
    csv_buf = io.StringIO()
    writer = csv.writer(csv_buf)
    writer.writerow(md_headers)

    for row in rows:
        meta_col = f"{row.get('journal', '')} · {row.get('category_label', '')}"
        md_row_vals = [row["short_label"], meta_col]
        csv_row_vals = [row["short_label"], meta_col]
        for col in cols:
            cell = (row.get("cells") or {}).get(col["key"]) or {}
            summary = str(cell.get("summary") or "当前切片未命中相关表述")
            cit = cell.get("citation")
            pg_lbl = cit.get("page_label") or f"PDF 第 {cit.get('page_num', 1)} 页" if cit else ""
            md_safe = summary.replace("|", "\\|")
            if pg_lbl:
                md_row_vals.append(f"{md_safe}（{pg_lbl}）")
                csv_row_vals.append(f"{summary} [{pg_lbl}]")
            else:
                md_row_vals.append(md_safe)
                csv_row_vals.append(summary)
        md_lines.append("| " + " | ".join(md_row_vals) + " |")
        writer.writerow(csv_row_vals)
    return "\n".join(md_lines), csv_buf.getvalue()


def extract_literature_matrix(
    db: ScholarDB,
    retriever: HybridAcademicRetriever,
    graph: dict[str, Any],
    *,
    doc_ids: list[str],
    columns: list[dict[str, str]] | None = None,
) -> dict[str, Any]:
    """Extract a Table-1 literature comparison matrix with per-cell candidate anchors for LLM distillation."""
    cols = columns if columns else DEFAULT_MATRIX_COLUMNS
    by_id = graph["paper_by_id"]
    valid_ids = [did for did in dict.fromkeys(doc_ids) if did in by_id]

    rows: list[dict[str, Any]] = []
    for did in valid_ids:
        paper = by_id[did]
        cells: dict[str, dict[str, Any]] = {}

        for col in cols:
            key = col["key"]
            q_text = col.get("query") or col["label"]
            res = retriever.retrieve(
                q_text,
                selected_doc_ids=[did],
                exclude_intro=True,
                top_k=2,
                score_threshold=0.01,
            )
            if not res.hits:
                res = retriever.retrieve(
                    q_text,
                    selected_doc_ids=[did],
                    exclude_intro=False,
                    top_k=2,
                    score_threshold=0.01,
                )
            if res.hits:
                payloads = build_citation_payload(res.hits[:2], db)
                primary = payloads[0]
                summary = _compact_cell_text(primary["text"], 145)
                cells[key] = {
                    "summary": summary,
                    "citation": primary,
                    "candidates": payloads,
                }
            else:
                cells[key] = {
                    "summary": "当前切片未命中相关表述",
                    "citation": None,
                    "candidates": [],
                }

        rows.append(
            {
                "doc_id": did,
                "short_label": paper["short_label"],
                "title": paper["title"],
                "journal": paper.get("journal", ""),
                "category_label": paper.get("category_label", ""),
                "doi": paper.get("doi", ""),
                "cells": cells,
            }
        )

    markdown, csv_text = rebuild_matrix_exports(cols, rows)
    return {
        "columns": cols,
        "rows": rows,
        "markdown": markdown,
        "csv_text": csv_text,
    }


def _split_draft_sentences(draft_text: str, max_sentences: int = 10) -> list[str]:
    cleaned = re.sub(r"[ \t]+", " ", draft_text or "").strip()
    raw_parts = _SENT_SPLIT_RE.split(cleaned)
    sentences: list[str] = []
    for part in raw_parts:
        s = part.strip()
        if len(s) >= 10:
            sentences.append(s)
        if len(sentences) >= max_sentences:
            break
    if not sentences and cleaned:
        sentences.append(cleaned)
    return sentences


def audit_draft_paragraph(
    db: ScholarDB,
    retriever: HybridAcademicRetriever,
    *,
    draft_text: str,
    exclude_intro: bool = False,
    max_sentences: int = 10,
) -> dict[str, Any]:
    """Audit a Chinese or English draft paragraph sentence-by-sentence for evidence & secondary-citation risk."""
    sentences = _split_draft_sentences(draft_text, max_sentences=max_sentences)
    audited: list[dict[str, Any]] = []
    counts = {"supported_own": 0, "secondary_cite_risk": 0, "weak_evidence": 0}
    top1_docs: set[str] = set()
    alt_candidates: dict[str, dict[str, Any]] = {}

    for idx, sent in enumerate(sentences, start=1):
        res = retriever.retrieve(
            sent,
            top_k=5,
            exclude_intro=exclude_intro,
            max_per_paper=2,
            score_threshold=0.05,
        )
        raw_hits = list(res.hits)
        sent_decimals = re.findall(r"\b\d+\.\d+\b", sent)
        if raw_hits and sent_decimals:
            top_doc = raw_hits[0].doc_id
            seen_ids = {h.chunk_id for h in raw_hits}
            for raw_c in retriever._chunks_by_doc.get(top_doc, []):
                if raw_c["chunk_id"] not in seen_ids and float(raw_c.get("weight", 1.0)) > 0.0:
                    if any(num in str(raw_c.get("text") or "") for num in sent_decimals):
                        raw_hits.insert(
                            0,
                            retriever._to_hit(raw_c, bm25_score=1.0, vector_score=0.9, rrf_score=0.03, rerank_score=0.95, final_score=max(0.92, raw_hits[0].final_score)),
                        )
                        break
        citations = build_citation_payload(raw_hits[:4], db)
        if not citations:
            status = "weak_evidence"
            verdict = "库内未检索到足够相关依据，建议核对原文或补充文献。"
        else:
            top = citations[0]
            top1_docs.add(top["doc_id"])
            if top.get("section") == "Introduction":
                status = "secondary_cite_risk"
                verdict = f"最高匹配段落来自「{top['short_label']}」的引言综述，请核实是否为二手转引，避免张冠李戴。"
            elif _has_inbody_secondary_risk(sent, top):
                status = "secondary_cite_risk"
                verdict = f"命中段落来自「{top['short_label']}」（{top['page_label']}），但该段属于对早期研究的文献引述（二手转引），建议核对原始出处。"
            elif float(top.get("final_score", 0.0)) >= 0.45:
                status = "supported_own"
                verdict = f"已匹配到「{top['short_label']}」正文（§{top.get('section', 'Body')} · {top['page_label']}）。"
            else:
                status = "weak_evidence"
                verdict = "命中相关性偏弱，建议结合原页截图核对或换用更具体的技术术语。"

            for alt in citations[1:]:
                did = alt["doc_id"]
                if did not in alt_candidates or float(alt.get("final_score", 0.0)) > alt_candidates[did]["score"]:
                    alt_candidates[did] = {
                        "doc_id": did,
                        "short_label": alt["short_label"],
                        "title": alt["title"],
                        "page_num": int(alt.get("page_start") or alt.get("page_num") or 1),
                        "page_label": alt["page_label"],
                        "section_role": alt.get("section_role", "正文"),
                        "text": alt.get("text", ""),
                        "score": float(alt.get("final_score", 0.0)),
                    }

        counts[status] += 1
        audited.append(
            {
                "index": idx,
                "sentence": sent,
                "status": status,
                "verdict": verdict,
                "citations": citations,
            }
        )

    recommended_extra = sorted(
        [v for did, v in alt_candidates.items() if did not in top1_docs],
        key=lambda x: -x["score"],
    )[:6]

    return {
        "summary": {
            "total_sentences": len(audited),
            **counts,
        },
        "sentences": audited,
        "recommended_extra_papers": recommended_extra,
    }
