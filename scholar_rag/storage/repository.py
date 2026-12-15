"""SQLite v3 repository managing papers, parents, chunks, FTS5, assets, profiles, jobs, traces, and sessions."""

from __future__ import annotations

import json
import sqlite3
import threading
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

import numpy as np

from scholar_rag.storage.fts import ensure_fts_populated, search_fts5, upsert_doc_fts
from scholar_rag.storage.schema import ensure_schema


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class ScholarRepository:
    """Thread-safe SQLite WAL repository preserving stable paper_id across re-ingestion."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._write_lock = threading.Lock()
        self.init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), timeout=30.0, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys=ON;")
        return conn

    @contextmanager
    def connection(self, write: bool = False) -> Iterator[sqlite3.Connection]:
        if write:
            with self._write_lock:
                conn = self._connect()
                try:
                    yield conn
                    conn.commit()
                except Exception:
                    conn.rollback()
                    raise
                finally:
                    conn.close()
        else:
            conn = self._connect()
            try:
                yield conn
            finally:
                conn.close()

    def init_schema(self) -> None:
        with self.connection(write=True) as conn:
            ensure_schema(conn, db_path=self.db_path)
            ensure_fts_populated(conn)

    def clear_corpus(self) -> None:
        with self.connection(write=True) as conn:
            conn.execute("DELETE FROM chunks_fts;")
            conn.execute("DELETE FROM chunks;")
            conn.execute("DELETE FROM parents;")
            conn.execute("DELETE FROM paper_assets;")
            conn.execute("DELETE FROM paper_profiles;")
            conn.execute("DELETE FROM paper_citations;")
            conn.execute("DELETE FROM identifiers;")
            conn.execute("DELETE FROM papers;")

    def _next_paper_id(self, conn: sqlite3.Connection, doc_id: str) -> int:
        existing = conn.execute(
            "SELECT COALESCE(paper_id, rowid) FROM papers WHERE doc_id = ?;", (doc_id,)
        ).fetchone()
        if existing and existing[0]:
            return int(existing[0])
        row = conn.execute("SELECT COALESCE(MAX(COALESCE(paper_id, rowid)), 0) FROM papers;").fetchone()
        return int(row[0]) + 1

    def upsert_paper_and_chunks(
        self,
        paper: dict[str, Any],
        chunks: list[dict[str, Any]],
        *,
        parents: list[dict[str, Any]] | None = None,
        assets: list[dict[str, Any]] | None = None,
        profile: dict[str, Any] | None = None,
    ) -> int:
        searchable = [c for c in chunks if float(c.get("weight", 1.0)) > 0.0]
        doc_id = paper["doc_id"]
        now = paper.get("created_at") or utc_now_iso()
        with self.connection(write=True) as conn:
            pid = int(paper.get("paper_id") or self._next_paper_id(conn, doc_id))
            # Clear child records cleanly without deleting/shifting paper_id in papers
            conn.execute("DELETE FROM chunks_fts WHERE doc_id = ?;", (doc_id,))
            conn.execute("DELETE FROM chunks WHERE doc_id = ?;", (doc_id,))
            conn.execute("DELETE FROM parents WHERE doc_id = ?;", (doc_id,))
            if assets is not None:
                conn.execute("DELETE FROM paper_assets WHERE doc_id = ?;", (doc_id,))

            conn.execute(
                """
                INSERT INTO papers (
                    doc_id, paper_id, filename, rel_path, category, category_label, title, authors,
                    year, year_label, short_label, doi, language, page_count, chunk_count,
                    caption_chunk_count, refs_count, refs_truncated, refs_cutoff_page,
                    ocr_noise_ratio, parser_version, file_size_bytes, sha256, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(doc_id) DO UPDATE SET
                    paper_id = COALESCE(papers.paper_id, excluded.paper_id),
                    filename = excluded.filename,
                    rel_path = excluded.rel_path,
                    category = excluded.category,
                    category_label = excluded.category_label,
                    title = excluded.title,
                    authors = excluded.authors,
                    year = excluded.year,
                    year_label = excluded.year_label,
                    short_label = excluded.short_label,
                    doi = excluded.doi,
                    language = excluded.language,
                    page_count = excluded.page_count,
                    chunk_count = excluded.chunk_count,
                    caption_chunk_count = excluded.caption_chunk_count,
                    refs_count = excluded.refs_count,
                    refs_truncated = excluded.refs_truncated,
                    refs_cutoff_page = excluded.refs_cutoff_page,
                    ocr_noise_ratio = excluded.ocr_noise_ratio,
                    parser_version = excluded.parser_version,
                    file_size_bytes = excluded.file_size_bytes,
                    sha256 = excluded.sha256;
                """,
                (
                    doc_id,
                    pid,
                    paper["filename"],
                    paper["rel_path"],
                    paper["category"],
                    paper["category_label"],
                    paper["title"],
                    paper["authors"],
                    paper.get("year"),
                    paper["year_label"],
                    paper["short_label"],
                    paper.get("doi", ""),
                    paper["language"],
                    int(paper["page_count"]),
                    len(searchable),
                    sum(1 for c in searchable if c.get("is_caption_or_table")),
                    int(paper.get("refs_count", 0)),
                    1 if paper.get("refs_truncated") else 0,
                    paper.get("refs_cutoff_page"),
                    float(paper.get("ocr_noise_ratio", 0.0)),
                    str(paper.get("parser_version") or "v3_docling"),
                    int(paper["file_size_bytes"]),
                    paper["sha256"],
                    now,
                ),
            )

            # Register deterministic aliases (sha256 & DOI) in identifiers
            conn.execute("DELETE FROM identifiers WHERE doc_id = ?;", (doc_id,))
            conn.execute(
                "INSERT OR IGNORE INTO identifiers (doc_id, id_type, id_value) VALUES (?, 'sha256', ?);",
                (doc_id, paper["sha256"]),
            )
            if (paper.get("doi") or "").strip():
                conn.execute(
                    "INSERT OR IGNORE INTO identifiers (doc_id, id_type, id_value) VALUES (?, 'doi', ?);",
                    (doc_id, str(paper["doi"]).strip().lower()),
                )

            if parents:
                conn.executemany(
                    """
                    INSERT OR REPLACE INTO parents (
                        parent_id, doc_id, section, page_start, page_end, asset_type, text, bboxes_json
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?);
                    """,
                    [
                        (
                            p["parent_id"],
                            doc_id,
                            str(p.get("section") or "Body"),
                            int(p.get("page_start") or 1),
                            int(p.get("page_end") or p.get("page_start") or 1),
                            str(p.get("asset_type") or "text"),
                            str(p.get("text") or ""),
                            json.dumps(p.get("bboxes") or [], ensure_ascii=False)
                            if not isinstance(p.get("bboxes_json"), str)
                            else p["bboxes_json"],
                        )
                        for p in parents
                    ],
                )

            conn.executemany(
                """
                INSERT INTO chunks (
                    chunk_id, doc_id, parent_id, page_num, page_start, page_end, para_start, para_end,
                    chunk_index, language, section, section_hint, asset_type, weight, is_caption_or_table,
                    text, highlight_probe, bboxes_json, char_count, embedding
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
                """,
                [
                    (
                        c["chunk_id"],
                        doc_id,
                        str(c.get("parent_id") or ""),
                        int(c["page_num"]),
                        int(c.get("page_start", c["page_num"])),
                        int(c.get("page_end", c["page_num"])),
                        int(c.get("para_start", 0)),
                        int(c.get("para_end", 0)),
                        int(c["chunk_index"]),
                        c["language"],
                        c.get("section", "Body"),
                        c.get("section_hint", c.get("section", "")),
                        str(c.get("asset_type") or ("table" if c.get("is_caption_or_table") else "text")),
                        float(c.get("weight", 1.0)),
                        1 if c.get("is_caption_or_table") else 0,
                        c["text"],
                        c.get("highlight_probe", ""),
                        json.dumps(c.get("bboxes") or [], ensure_ascii=False)
                        if not isinstance(c.get("bboxes_json"), str)
                        else c["bboxes_json"],
                        len(c["text"]),
                        np.asarray(c["embedding"], dtype=np.float32).tobytes()
                        if c.get("embedding") is not None and len(c["embedding"]) > 0
                        else b"",
                    )
                    for c in chunks
                ],
            )
            upsert_doc_fts(conn, doc_id, chunks, paper)

            if assets:
                conn.executemany(
                    """
                    INSERT OR REPLACE INTO paper_assets (
                        asset_id, doc_id, asset_type, label, caption, page_num,
                        bbox_json, file_path, markdown_content, vlm_summary, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
                    """,
                    [
                        (
                            a["asset_id"],
                            doc_id,
                            a["asset_type"],
                            a.get("label", ""),
                            a.get("caption", ""),
                            int(a.get("page_num") or 1),
                            json.dumps(a.get("bbox") or {}, ensure_ascii=False)
                            if not isinstance(a.get("bbox_json"), str)
                            else a["bbox_json"],
                            str(a.get("file_path") or ""),
                            str(a.get("markdown_content") or ""),
                            str(a.get("vlm_summary") or ""),
                            now,
                        )
                        for a in assets
                    ],
                )

            if profile is not None:
                self._write_profile_conn(conn, doc_id, profile, now)
        return pid

    def _write_profile_conn(self, conn: sqlite3.Connection, doc_id: str, profile: dict[str, Any], now: str) -> None:
        conn.execute(
            """
            INSERT INTO paper_profiles (
                doc_id, domain, paper_type, research_problem, data_sources_json,
                methods_tags_json, datasets_regions_json, eval_metrics_json,
                key_findings, limitations, bilingual_keywords_json, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(doc_id) DO UPDATE SET
                domain = excluded.domain,
                paper_type = excluded.paper_type,
                research_problem = excluded.research_problem,
                data_sources_json = excluded.data_sources_json,
                methods_tags_json = excluded.methods_tags_json,
                datasets_regions_json = excluded.datasets_regions_json,
                eval_metrics_json = excluded.eval_metrics_json,
                key_findings = excluded.key_findings,
                limitations = excluded.limitations,
                bilingual_keywords_json = excluded.bilingual_keywords_json,
                updated_at = excluded.updated_at;
            """,
            (
                doc_id,
                str(profile.get("domain") or ""),
                str(profile.get("paper_type") or "empirical"),
                str(profile.get("research_problem") or ""),
                json.dumps(profile.get("data_sources") or [], ensure_ascii=False),
                json.dumps(profile.get("methods_tags") or [], ensure_ascii=False),
                json.dumps(profile.get("datasets_regions") or profile.get("datasets_and_regions") or [], ensure_ascii=False),
                json.dumps(profile.get("eval_metrics") or [], ensure_ascii=False),
                str(profile.get("key_findings") or ""),
                str(profile.get("limitations") or ""),
                json.dumps(profile.get("bilingual_keywords") or [], ensure_ascii=False),
                now,
            ),
        )

    def upsert_paper_profile(self, doc_id: str, profile: dict[str, Any]) -> None:
        with self.connection(write=True) as conn:
            self._write_profile_conn(conn, doc_id, profile, utc_now_iso())

    def list_paper_profiles(self) -> dict[str, dict[str, Any]]:
        with self.connection(write=False) as conn:
            rows = conn.execute("SELECT * FROM paper_profiles;").fetchall()
        out: dict[str, dict[str, Any]] = {}
        for r in rows:
            out[r["doc_id"]] = {
                "doc_id": r["doc_id"],
                "domain": r["domain"],
                "paper_type": r["paper_type"],
                "research_problem": r["research_problem"],
                "data_sources": json.loads(r["data_sources_json"] or "[]"),
                "methods_tags": json.loads(r["methods_tags_json"] or "[]"),
                "datasets_and_regions": json.loads(r["datasets_regions_json"] or "[]"),
                "eval_metrics": json.loads(r["eval_metrics_json"] or "[]"),
                "key_findings": r["key_findings"],
                "limitations": r["limitations"],
                "bilingual_keywords": json.loads(r["bilingual_keywords_json"] or "[]"),
                "updated_at": r["updated_at"],
            }
        return out

    def get_paper_assets(self, doc_id: str, asset_type: str | None = None) -> list[dict[str, Any]]:
        with self.connection(write=False) as conn:
            if asset_type:
                rows = conn.execute(
                    "SELECT * FROM paper_assets WHERE doc_id = ? AND asset_type = ? ORDER BY page_num, asset_id;",
                    (doc_id, asset_type),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM paper_assets WHERE doc_id = ? ORDER BY page_num, asset_id;",
                    (doc_id,),
                ).fetchall()
        out: list[dict[str, Any]] = []
        for r in rows:
            d = dict(r)
            try:
                d["bbox"] = json.loads(d.get("bbox_json") or "{}")
            except Exception:
                d["bbox"] = {}
            out.append(d)
        return out

    def get_asset(self, asset_id: str) -> dict[str, Any] | None:
        with self.connection(write=False) as conn:
            row = conn.execute("SELECT * FROM paper_assets WHERE asset_id = ?;", (asset_id,)).fetchone()
            return dict(row) if row else None

    def update_asset_vlm_summary(self, asset_id: str, summary: str) -> None:
        with self.connection(write=True) as conn:
            conn.execute("UPDATE paper_assets SET vlm_summary = ? WHERE asset_id = ?;", (summary, asset_id))

    def get_parents_map(self, parent_ids: list[str]) -> dict[str, dict[str, Any]]:
        clean_ids = [p for p in dict.fromkeys(parent_ids) if p]
        if not clean_ids:
            return {}
        placeholders = ",".join("?" for _ in clean_ids)
        with self.connection(write=False) as conn:
            rows = conn.execute(
                f"SELECT * FROM parents WHERE parent_id IN ({placeholders});",
                clean_ids,
            ).fetchall()
        return {r["parent_id"]: dict(r) for r in rows}

    def get_chunk_bboxes(self, doc_id: str, page_num: int, *, chunk_id: str | None = None, text: str = "") -> list[dict[str, float]]:
        with self.connection(write=False) as conn:
            if chunk_id:
                row = conn.execute(
                    "SELECT bboxes_json FROM chunks WHERE chunk_id = ? AND doc_id = ?;",
                    (chunk_id, doc_id),
                ).fetchone()
                if row and row["bboxes_json"]:
                    boxes = json.loads(row["bboxes_json"])
                    page_boxes = [b for b in boxes if int(b.get("page", page_num)) == page_num]
                    if page_boxes:
                        return [
                            {"x0": float(b["x0"]), "y0": float(b["y0"]), "x1": float(b["x1"]), "y1": float(b["y1"])}
                            for b in page_boxes
                        ]
            if text.strip():
                probe = text.strip()[:48]
                rows = conn.execute(
                    "SELECT text, bboxes_json FROM chunks WHERE doc_id = ? AND page_start <= ? AND page_end >= ? AND bboxes_json != '[]';",
                    (doc_id, page_num, page_num),
                ).fetchall()
                for r in rows:
                    if probe[:28] in str(r["text"]):
                        boxes = json.loads(r["bboxes_json"] or "[]")
                        page_boxes = [b for b in boxes if int(b.get("page", page_num)) == page_num]
                        if page_boxes:
                            return [
                                {"x0": float(b["x0"]), "y0": float(b["y0"]), "x1": float(b["x1"]), "y1": float(b["y1"])}
                                for b in page_boxes
                            ]
        return []

    def upsert_paper_citations(self, edges: list[dict[str, str]]) -> None:
        if not edges:
            return
        with self.connection(write=True) as conn:
            conn.executemany(
                """
                INSERT OR REPLACE INTO paper_citations (src_doc_id, dst_doc_id, raw_ref, match_type)
                VALUES (?, ?, ?, ?);
                """,
                [(e["src_doc_id"], e["dst_doc_id"], e.get("raw_ref", ""), e.get("match_type", "author_year")) for e in edges],
            )

    def list_paper_citations(self) -> list[dict[str, str]]:
        with self.connection(write=False) as conn:
            rows = conn.execute("SELECT * FROM paper_citations;").fetchall()
            return [dict(r) for r in rows]

    def search_fts(
        self,
        query: str,
        *,
        allowed_doc_ids: set[str] | None = None,
        exclude_intro: bool = False,
        limit: int = 36,
    ) -> dict[str, float]:
        with self.connection(write=False) as conn:
            return search_fts5(conn, query, allowed_doc_ids=allowed_doc_ids, exclude_intro=exclude_intro, limit=limit)

    def list_papers(
        self,
        category: str | None = None,
        search: str | None = None,
    ) -> list[dict[str, Any]]:
        sql = "SELECT COALESCE(paper_id, rowid) AS id, * FROM papers"
        clauses: list[str] = []
        params: list[Any] = []
        if category and category != "all":
            clauses.append("category = ?")
            params.append(category)
        if search and search.strip():
            like = f"%{search.strip()}%"
            clauses.append(
                "(title LIKE ? OR authors LIKE ? OR short_label LIKE ? OR filename LIKE ? OR doi LIKE ?)"
            )
            params.extend([like, like, like, like, like])
        if clauses:
            sql += " WHERE " + " AND ".join(clauses)
        sql += " ORDER BY COALESCE(year, 0) DESC, short_label ASC"
        with self.connection(write=False) as conn:
            rows = conn.execute(sql, params).fetchall()
            return [dict(r) for r in rows]

    def list_paper_summaries(self) -> list[dict[str, Any]]:
        with self.connection(write=False) as conn:
            rows = conn.execute(
                "SELECT COALESCE(paper_id, rowid) AS paper_id, doc_id, title, authors, year, year_label, short_label, doi FROM papers;"
            ).fetchall()
            return [dict(r) for r in rows]

    def get_paper(self, doc_id: str) -> dict[str, Any] | None:
        with self.connection(write=False) as conn:
            row = conn.execute("SELECT COALESCE(paper_id, rowid) AS id, * FROM papers WHERE doc_id = ?;", (doc_id,)).fetchone()
            return dict(row) if row else None

    def get_paper_by_int_id(self, paper_id: int) -> dict[str, Any] | None:
        with self.connection(write=False) as conn:
            row = conn.execute(
                "SELECT COALESCE(paper_id, rowid) AS id, * FROM papers WHERE paper_id = ? OR rowid = ?;",
                (paper_id, paper_id),
            ).fetchone()
            return dict(row) if row else None

    def get_paper_by_sha256(self, sha256: str) -> dict[str, Any] | None:
        with self.connection(write=False) as conn:
            row = conn.execute("SELECT COALESCE(paper_id, rowid) AS id, * FROM papers WHERE sha256 = ?;", (sha256,)).fetchone()
            return dict(row) if row else None

    def delete_paper(self, doc_id: str) -> bool:
        with self.connection(write=True) as conn:
            conn.execute("DELETE FROM chunks_fts WHERE doc_id = ?;", (doc_id,))
            cur = conn.execute("DELETE FROM papers WHERE doc_id = ?;", (doc_id,))
            return cur.rowcount > 0

    def count_sessions_and_messages(self) -> tuple[int, int]:
        with self.connection(write=False) as conn:
            sc = int(conn.execute("SELECT COUNT(*) FROM sessions;").fetchone()[0])
            mc = int(conn.execute("SELECT COUNT(*) FROM messages;").fetchone()[0])
            return sc, mc

    def get_doc_references(self, doc_id: str) -> str:
        with self.connection(write=False) as conn:
            rows = conn.execute(
                "SELECT text FROM chunks WHERE doc_id = ? AND section = 'References' ORDER BY chunk_index ASC;",
                (doc_id,),
            ).fetchall()
            return "\n".join(r["text"] for r in rows)

    def load_all_chunks_with_papers(self) -> tuple[list[dict[str, Any]], np.ndarray]:
        with self.connection(write=False) as conn:
            rows = conn.execute(
                """
                SELECT
                    c.chunk_id, c.doc_id, c.parent_id, c.page_num, c.page_start, c.page_end,
                    c.para_start, c.para_end, c.chunk_index, c.language,
                    c.section, c.section_hint, c.asset_type, c.weight, c.is_caption_or_table,
                    c.text, c.highlight_probe, c.bboxes_json, c.char_count, c.embedding,
                    COALESCE(p.paper_id, p.rowid) AS paper_id,
                    p.filename, p.rel_path, p.category, p.category_label, p.title,
                    p.authors, p.year, p.year_label, p.short_label, p.doi
                FROM chunks c
                JOIN papers p ON c.doc_id = p.doc_id
                WHERE c.weight > 0.0
                ORDER BY c.doc_id, c.chunk_index;
                """
            ).fetchall()

        records: list[dict[str, Any]] = []
        vectors: list[np.ndarray] = []
        for r in rows:
            d = dict(r)
            raw_emb = d.pop("embedding")
            if not raw_emb:
                continue
            vec = np.frombuffer(raw_emb, dtype=np.float32).copy()
            vectors.append(vec)
            records.append(d)

        if not vectors:
            return [], np.zeros((0, 1024), dtype=np.float32)
        return records, np.vstack(vectors)

    # ── Ingest Jobs & Agent Traces ──

    def create_ingest_job(self, job: dict[str, Any]) -> None:
        now = utc_now_iso()
        with self.connection(write=True) as conn:
            conn.execute(
                """
                INSERT INTO ingest_jobs (job_id, filename, category, file_path, status, stage, progress, doc_id, paper_id, error, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
                """,
                (
                    job["job_id"],
                    job["filename"],
                    job.get("category", "用户上传"),
                    job.get("file_path", ""),
                    job.get("status", "QUEUED"),
                    job.get("stage", "QUEUED"),
                    int(job.get("progress", 0)),
                    job.get("doc_id", ""),
                    job.get("paper_id"),
                    job.get("error", ""),
                    now,
                    now,
                ),
            )

    def update_ingest_job(self, job_id: str, **fields: Any) -> None:
        if not fields:
            return
        fields["updated_at"] = utc_now_iso()
        sets = ", ".join(f"{k} = ?" for k in fields)
        vals = list(fields.values()) + [job_id]
        with self.connection(write=True) as conn:
            conn.execute(f"UPDATE ingest_jobs SET {sets} WHERE job_id = ?;", vals)

    def get_ingest_job(self, job_id: str) -> dict[str, Any] | None:
        with self.connection(write=False) as conn:
            row = conn.execute("SELECT * FROM ingest_jobs WHERE job_id = ?;", (job_id,)).fetchone()
            return dict(row) if row else None

    def list_ingest_jobs(self, limit: int = 30) -> list[dict[str, Any]]:
        with self.connection(write=False) as conn:
            rows = conn.execute("SELECT * FROM ingest_jobs ORDER BY created_at DESC LIMIT ?;", (limit,)).fetchall()
            return [dict(r) for r in rows]

    def list_orphan_ingest_jobs(self) -> list[dict[str, Any]]:
        with self.connection(write=False) as conn:
            rows = conn.execute(
                "SELECT * FROM ingest_jobs WHERE status IN ('QUEUED', 'RUNNING') ORDER BY created_at ASC;"
            ).fetchall()
            return [dict(r) for r in rows]

    def save_agent_trace(self, trace: dict[str, Any]) -> None:
        with self.connection(write=True) as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO agent_traces (
                    trace_id, session_id, query, intent, ranking_pressure,
                    tool_calls_json, retrieved_chunk_ids_json, cited_chunk_ids_json,
                    latency_json, prompt_tokens, completion_tokens, cache_hit_tokens,
                    estimated_cost_cny, faithfulness_status, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
                """,
                (
                    trace["trace_id"],
                    trace.get("session_id"),
                    trace.get("query", ""),
                    trace.get("intent", ""),
                    trace.get("ranking_pressure", "none"),
                    json.dumps(trace.get("tool_calls") or [], ensure_ascii=False),
                    json.dumps(trace.get("retrieved_chunk_ids") or [], ensure_ascii=False),
                    json.dumps(trace.get("cited_chunk_ids") or [], ensure_ascii=False),
                    json.dumps(trace.get("latency_ms") or {}, ensure_ascii=False),
                    int(trace.get("prompt_tokens") or 0),
                    int(trace.get("completion_tokens") or 0),
                    int(trace.get("cache_hit_tokens") or 0),
                    float(trace.get("estimated_cost_cny") or 0.0),
                    str(trace.get("faithfulness_status") or "skipped"),
                    trace.get("created_at") or utc_now_iso(),
                ),
            )

    def list_agent_traces(self, limit: int = 30) -> list[dict[str, Any]]:
        with self.connection(write=False) as conn:
            rows = conn.execute("SELECT * FROM agent_traces ORDER BY created_at DESC LIMIT ?;", (limit,)).fetchall()
        out = []
        for r in rows:
            d = dict(r)
            for src, dst in (
                ("tool_calls_json", "tool_calls"),
                ("retrieved_chunk_ids_json", "retrieved_chunk_ids"),
                ("cited_chunk_ids_json", "cited_chunk_ids"),
                ("latency_json", "latency_ms"),
            ):
                d[dst] = json.loads(d.pop(src) or ("{}" if dst == "latency_ms" else "[]"))
            out.append(d)
        return out

    def summarize_traces(self) -> dict[str, Any]:
        with self.connection(write=False) as conn:
            rows = conn.execute(
                "SELECT latency_json, prompt_tokens, completion_tokens, cache_hit_tokens, estimated_cost_cny FROM agent_traces;"
            ).fetchall()
        if not rows:
            return {"count": 0, "p50_ms": 0.0, "p95_ms": 0.0, "cache_hit_rate": 0.0, "total_cost_cny": 0.0}
        totals = sorted(float(json.loads(r["latency_json"] or "{}").get("total_ms", 0.0)) for r in rows)
        p_tok = sum(int(r["prompt_tokens"] or 0) for r in rows)
        h_tok = sum(int(r["cache_hit_tokens"] or 0) for r in rows)
        cost = sum(float(r["estimated_cost_cny"] or 0.0) for r in rows)
        p50 = totals[len(totals) // 2]
        p95 = totals[min(len(totals) - 1, int(len(totals) * 0.95))]
        return {
            "count": len(rows),
            "p50_ms": round(p50, 1),
            "p95_ms": round(p95, 1),
            "cache_hit_rate": round(h_tok / p_tok, 4) if p_tok > 0 else 0.0,
            "total_cost_cny": round(cost, 4),
        }

    # ── Legacy v1 Session / Message / Feedback Compatibility ──

    def ensure_session(self, session_id: str | None = None, title: str = "新科研会话") -> str:
        sid = session_id or f"sess_{uuid.uuid4().hex[:12]}"
        now = utc_now_iso()
        with self.connection(write=True) as conn:
            existing = conn.execute("SELECT session_id FROM sessions WHERE session_id = ?;", (sid,)).fetchone()
            if existing is None:
                conn.execute(
                    "INSERT INTO sessions (session_id, title, created_at, updated_at) VALUES (?, ?, ?, ?);",
                    (sid, title[:80], now, now),
                )
            else:
                conn.execute("UPDATE sessions SET updated_at = ? WHERE session_id = ?;", (now, sid))
        return sid

    def list_sessions(self, limit: int = 30) -> list[dict[str, Any]]:
        with self.connection(write=False) as conn:
            rows = conn.execute("SELECT * FROM sessions ORDER BY updated_at DESC LIMIT ?;", (limit,)).fetchall()
            return [dict(r) for r in rows]

    def save_message(self, msg: dict[str, Any]) -> dict[str, Any]:
        message_id = msg.get("message_id") or f"msg_{uuid.uuid4().hex[:12]}"
        now = msg.get("created_at") or utc_now_iso()
        self.ensure_session(msg["session_id"], title=msg["query_text"][:40] or "科研提问")
        with self.connection(write=True) as conn:
            conn.execute(
                """
                INSERT INTO messages (
                    message_id, session_id, role, query_text, state, answer_md,
                    comparability_json, citations_json, clarify_options_json, scope_json,
                    table_warning, exportable, validation_warnings_json, llm_mode,
                    latency_ms, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
                """,
                (
                    message_id,
                    msg["session_id"],
                    msg.get("role", "assistant"),
                    msg["query_text"],
                    msg["state"],
                    msg["answer_md"],
                    json.dumps(msg.get("comparability") or {}, ensure_ascii=False),
                    json.dumps(msg.get("citations") or [], ensure_ascii=False),
                    json.dumps(msg.get("clarify_options") or [], ensure_ascii=False),
                    json.dumps(msg.get("scope") or {}, ensure_ascii=False),
                    1 if msg.get("table_warning") else 0,
                    1 if msg.get("exportable") else 0,
                    json.dumps(msg.get("validation_warnings") or [], ensure_ascii=False),
                    msg.get("llm_mode", "offline_mock"),
                    int(msg.get("latency_ms", 0)),
                    now,
                ),
            )
            conn.execute("UPDATE sessions SET updated_at = ? WHERE session_id = ?;", (now, msg["session_id"]))
        return self.get_message(message_id) or {}

    @staticmethod
    def _hydrate_message(row: sqlite3.Row) -> dict[str, Any]:
        d = dict(row)
        d["comparability"] = json.loads(d.pop("comparability_json") or "{}")
        d["citations"] = json.loads(d.pop("citations_json") or "[]")
        d["clarify_options"] = json.loads(d.pop("clarify_options_json") or "[]")
        d["scope"] = json.loads(d.pop("scope_json") or "{}")
        d["validation_warnings"] = json.loads(d.pop("validation_warnings_json") or "[]")
        d["table_warning"] = bool(d["table_warning"])
        d["exportable"] = bool(d["exportable"])
        return d

    def get_message(self, message_id: str) -> dict[str, Any] | None:
        with self.connection(write=False) as conn:
            row = conn.execute("SELECT * FROM messages WHERE message_id = ?;", (message_id,)).fetchone()
            return self._hydrate_message(row) if row else None

    def get_session_messages(self, session_id: str) -> list[dict[str, Any]]:
        with self.connection(write=False) as conn:
            rows = conn.execute(
                "SELECT * FROM messages WHERE session_id = ? ORDER BY created_at ASC;", (session_id,)
            ).fetchall()
            return [self._hydrate_message(r) for r in rows]

    def save_feedback(self, item: dict[str, Any]) -> dict[str, Any]:
        fid = f"fb_{uuid.uuid4().hex[:10]}"
        now = utc_now_iso()
        with self.connection(write=True) as conn:
            conn.execute(
                """
                INSERT INTO feedback (
                    feedback_id, message_id, rating, reason_tag, comment,
                    tester_id, task_id, verify_seconds, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?);
                """,
                (
                    fid,
                    item["message_id"],
                    item["rating"],
                    item.get("reason_tag", ""),
                    item.get("comment", ""),
                    item.get("tester_id", "anonymous"),
                    item.get("task_id", ""),
                    item.get("verify_seconds"),
                    now,
                ),
            )
            row = conn.execute("SELECT * FROM feedback WHERE feedback_id = ?;", (fid,)).fetchone()
            return dict(row)

    def list_feedback(self) -> list[dict[str, Any]]:
        with self.connection(write=False) as conn:
            rows = conn.execute(
                """
                SELECT f.*, m.query_text, m.state
                FROM feedback f LEFT JOIN messages m ON f.message_id = m.message_id
                ORDER BY f.created_at DESC;
                """
            ).fetchall()
            return [dict(r) for r in rows]
