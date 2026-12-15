"""Persistent SQLite FTS5 incremental sparse search index (replaces full-corpus BM25 rebuilds)."""

from __future__ import annotations

import re
import sqlite3
from typing import Any

import jieba

_ZH_RE = re.compile(r"[\u4e00-\u9fff]+")
_EN_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9\-_.]*")
_STOPWORDS = {
    "the", "and", "for", "with", "that", "this", "from", "are", "was", "were",
    "have", "has", "been", "which", "where", "when", "what", "into", "using",
    "based", "study", "paper", "figure", "table", "的", "了", "在", "是", "和",
    "与", "及", "对", "基于", "通过", "进行", "研究", "分析", "方法", "表明",
}


def segment_for_fts(text: str) -> str:
    """Segment bilingual text into space-delimited FTS5 tokens preserving technical acronyms."""
    tokens: list[str] = []
    for m in _EN_RE.finditer(text or ""):
        tok = m.group(0).lower().strip("._-")
        if len(tok) >= 2 and tok not in _STOPWORDS:
            tokens.append(tok)
    for seg in _ZH_RE.findall(text or ""):
        for w in jieba.cut_for_search(seg):
            w = w.strip()
            if len(w) >= 2 and w not in _STOPWORDS:
                tokens.append(w)
    return " ".join(tokens)


def build_fts_query(query: str) -> str:
    """Convert raw user query into a safe OR-joined FTS5 MATCH expression."""
    toks = segment_for_fts(query).split()
    uniq: list[str] = []
    seen: set[str] = set()
    for t in toks:
        safe = re.sub(r'["\*\(\):^]', "", t).strip()
        if safe and safe not in seen:
            seen.add(safe)
            uniq.append(f'"{safe}"')
        if len(uniq) >= 14:
            break
    return " OR ".join(uniq)


def upsert_doc_fts(conn: sqlite3.Connection, doc_id: str, chunks: list[dict[str, Any]], paper_meta: dict[str, Any]) -> None:
    """Incrementally replace FTS5 entries for a single document (no global corpus rebuild)."""
    conn.execute("DELETE FROM chunks_fts WHERE doc_id = ?;", (doc_id,))
    header_prefix = f"{paper_meta.get('short_label', '')} {paper_meta.get('title', '')}"
    rows = []
    for c in chunks:
        if float(c.get("weight", 1.0)) <= 0.0:
            continue
        seg = segment_for_fts(f"{header_prefix} {c.get('section', '')} {c.get('text', '')}")
        rows.append((c["chunk_id"], doc_id, str(c.get("section") or "Body"), seg))
    if rows:
        conn.executemany(
            "INSERT INTO chunks_fts (chunk_id, doc_id, section, text_segmented) VALUES (?, ?, ?, ?);",
            rows,
        )


def ensure_fts_populated(conn: sqlite3.Connection) -> int:
    """One-time backfill if chunks_fts is empty while chunks has searchable rows."""
    fts_cnt = int(conn.execute("SELECT COUNT(*) FROM chunks_fts;").fetchone()[0])
    if fts_cnt > 0:
        return fts_cnt
    rows = conn.execute(
        """
        SELECT c.chunk_id, c.doc_id, c.section, c.text, p.short_label, p.title
        FROM chunks c JOIN papers p ON c.doc_id = p.doc_id
        WHERE c.weight > 0.0;
        """
    ).fetchall()
    if not rows:
        return 0
    batch = [
        (
            r["chunk_id"],
            r["doc_id"],
            str(r["section"] or "Body"),
            segment_for_fts(f"{r['short_label']} {r['title']} {r['section']} {r['text']}"),
        )
        for r in rows
    ]
    conn.executemany(
        "INSERT INTO chunks_fts (chunk_id, doc_id, section, text_segmented) VALUES (?, ?, ?, ?);",
        batch,
    )
    return len(batch)


def search_fts5(
    conn: sqlite3.Connection,
    query: str,
    *,
    allowed_doc_ids: set[str] | None = None,
    exclude_intro: bool = False,
    limit: int = 36,
) -> dict[str, float]:
    """Run FTS5 bm25() query returning chunk_id -> normalized [0..1] relevance score."""
    match_expr = build_fts_query(query)
    if not match_expr:
        return {}
    fetch_limit = max(limit * 4, 80) if (allowed_doc_ids is not None or exclude_intro) else limit
    try:
        rows = conn.execute(
            """
            SELECT chunk_id, doc_id, section, bm25(chunks_fts) AS rank_score
            FROM chunks_fts
            WHERE chunks_fts MATCH ?
            ORDER BY rank_score ASC
            LIMIT ?;
            """,
            (match_expr, fetch_limit),
        ).fetchall()
    except sqlite3.OperationalError:
        return {}

    raw_scores: list[tuple[str, float]] = []
    for r in rows:
        if allowed_doc_ids is not None and r["doc_id"] not in allowed_doc_ids:
            continue
        if exclude_intro and r["section"] == "Introduction":
            continue
        # SQLite FTS5 bm25() returns negative numbers where more negative = better match
        pos_score = max(0.0, -float(r["rank_score"]))
        raw_scores.append((str(r["chunk_id"]), pos_score))
        if len(raw_scores) >= limit:
            break

    if not raw_scores:
        return {}
    max_s = max(s for _, s in raw_scores) or 1.0
    return {cid: round(s / max_s, 6) for cid, s in raw_scores}
