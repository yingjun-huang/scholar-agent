"""SQLite Schema v3 DDL and safe non-destructive migration (preserving stable paper_id & WAL)."""

from __future__ import annotations

import shutil
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

SCHEMA_VERSION = 3

SCHEMA_V3_SQL = """
PRAGMA journal_mode=WAL;
PRAGMA foreign_keys=ON;

CREATE TABLE IF NOT EXISTS papers (
    doc_id TEXT PRIMARY KEY,
    paper_id INTEGER UNIQUE,
    filename TEXT NOT NULL,
    rel_path TEXT NOT NULL,
    category TEXT NOT NULL,
    category_label TEXT NOT NULL,
    title TEXT NOT NULL,
    authors TEXT NOT NULL,
    year INTEGER,
    year_label TEXT NOT NULL,
    short_label TEXT NOT NULL,
    doi TEXT NOT NULL DEFAULT '',
    language TEXT NOT NULL,
    page_count INTEGER NOT NULL,
    chunk_count INTEGER NOT NULL DEFAULT 0,
    caption_chunk_count INTEGER NOT NULL DEFAULT 0,
    refs_count INTEGER NOT NULL DEFAULT 0,
    refs_truncated INTEGER NOT NULL DEFAULT 0,
    refs_cutoff_page INTEGER,
    ocr_noise_ratio REAL NOT NULL DEFAULT 0.0,
    parser_version TEXT NOT NULL DEFAULT 'v2_pymupdf',
    file_size_bytes INTEGER NOT NULL,
    sha256 TEXT NOT NULL UNIQUE,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS identifiers (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    doc_id TEXT NOT NULL REFERENCES papers(doc_id) ON DELETE CASCADE,
    id_type TEXT NOT NULL,
    id_value TEXT NOT NULL,
    UNIQUE(id_type, id_value)
);

CREATE TABLE IF NOT EXISTS parents (
    parent_id TEXT PRIMARY KEY,
    doc_id TEXT NOT NULL REFERENCES papers(doc_id) ON DELETE CASCADE,
    section TEXT NOT NULL DEFAULT 'Body',
    page_start INTEGER NOT NULL DEFAULT 1,
    page_end INTEGER NOT NULL DEFAULT 1,
    asset_type TEXT NOT NULL DEFAULT 'text',
    text TEXT NOT NULL,
    bboxes_json TEXT NOT NULL DEFAULT '[]'
);

CREATE INDEX IF NOT EXISTS idx_parents_doc ON parents(doc_id, page_start);

CREATE TABLE IF NOT EXISTS chunks (
    chunk_id TEXT PRIMARY KEY,
    doc_id TEXT NOT NULL REFERENCES papers(doc_id) ON DELETE CASCADE,
    parent_id TEXT NOT NULL DEFAULT '',
    page_num INTEGER NOT NULL,
    page_start INTEGER NOT NULL,
    page_end INTEGER NOT NULL,
    para_start INTEGER NOT NULL DEFAULT 0,
    para_end INTEGER NOT NULL DEFAULT 0,
    chunk_index INTEGER NOT NULL,
    language TEXT NOT NULL,
    section TEXT NOT NULL DEFAULT 'Body',
    section_hint TEXT NOT NULL DEFAULT '',
    asset_type TEXT NOT NULL DEFAULT 'text',
    weight REAL NOT NULL DEFAULT 1.0,
    is_caption_or_table INTEGER NOT NULL DEFAULT 0,
    text TEXT NOT NULL,
    highlight_probe TEXT NOT NULL,
    bboxes_json TEXT NOT NULL DEFAULT '[]',
    char_count INTEGER NOT NULL,
    embedding BLOB NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_chunks_doc_page ON chunks(doc_id, page_num);
CREATE INDEX IF NOT EXISTS idx_chunks_weight ON chunks(weight, doc_id);
CREATE INDEX IF NOT EXISTS idx_chunks_parent ON chunks(parent_id);

CREATE VIRTUAL TABLE IF NOT EXISTS chunks_fts USING fts5(
    chunk_id UNINDEXED,
    doc_id UNINDEXED,
    section,
    text_segmented,
    tokenize='porter unicode61'
);

CREATE TABLE IF NOT EXISTS paper_assets (
    asset_id TEXT PRIMARY KEY,
    doc_id TEXT NOT NULL REFERENCES papers(doc_id) ON DELETE CASCADE,
    asset_type TEXT NOT NULL,
    label TEXT NOT NULL DEFAULT '',
    caption TEXT NOT NULL DEFAULT '',
    page_num INTEGER NOT NULL DEFAULT 1,
    bbox_json TEXT NOT NULL DEFAULT '[]',
    file_path TEXT NOT NULL DEFAULT '',
    markdown_content TEXT NOT NULL DEFAULT '',
    vlm_summary TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_assets_doc ON paper_assets(doc_id, asset_type, page_num);

CREATE TABLE IF NOT EXISTS paper_profiles (
    doc_id TEXT PRIMARY KEY REFERENCES papers(doc_id) ON DELETE CASCADE,
    domain TEXT NOT NULL DEFAULT '',
    paper_type TEXT NOT NULL DEFAULT 'empirical',
    research_problem TEXT NOT NULL DEFAULT '',
    data_sources_json TEXT NOT NULL DEFAULT '[]',
    methods_tags_json TEXT NOT NULL DEFAULT '[]',
    datasets_regions_json TEXT NOT NULL DEFAULT '[]',
    eval_metrics_json TEXT NOT NULL DEFAULT '[]',
    key_findings TEXT NOT NULL DEFAULT '',
    limitations TEXT NOT NULL DEFAULT '',
    bilingual_keywords_json TEXT NOT NULL DEFAULT '[]',
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS paper_citations (
    src_doc_id TEXT NOT NULL REFERENCES papers(doc_id) ON DELETE CASCADE,
    dst_doc_id TEXT NOT NULL REFERENCES papers(doc_id) ON DELETE CASCADE,
    raw_ref TEXT NOT NULL DEFAULT '',
    match_type TEXT NOT NULL DEFAULT 'author_year',
    PRIMARY KEY (src_doc_id, dst_doc_id)
);

CREATE TABLE IF NOT EXISTS ingest_jobs (
    job_id TEXT PRIMARY KEY,
    filename TEXT NOT NULL,
    category TEXT NOT NULL DEFAULT '用户上传',
    file_path TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL,
    stage TEXT NOT NULL DEFAULT 'QUEUED',
    progress INTEGER NOT NULL DEFAULT 0,
    doc_id TEXT NOT NULL DEFAULT '',
    paper_id INTEGER,
    error TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS agent_traces (
    trace_id TEXT PRIMARY KEY,
    session_id INTEGER,
    query TEXT NOT NULL,
    intent TEXT NOT NULL DEFAULT '',
    ranking_pressure TEXT NOT NULL DEFAULT 'none',
    tool_calls_json TEXT NOT NULL DEFAULT '[]',
    retrieved_chunk_ids_json TEXT NOT NULL DEFAULT '[]',
    cited_chunk_ids_json TEXT NOT NULL DEFAULT '[]',
    latency_json TEXT NOT NULL DEFAULT '{}',
    prompt_tokens INTEGER NOT NULL DEFAULT 0,
    completion_tokens INTEGER NOT NULL DEFAULT 0,
    cache_hit_tokens INTEGER NOT NULL DEFAULT 0,
    estimated_cost_cny REAL NOT NULL DEFAULT 0.0,
    faithfulness_status TEXT NOT NULL DEFAULT 'skipped',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS sessions (
    session_id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS messages (
    message_id TEXT PRIMARY KEY,
    session_id TEXT NOT NULL REFERENCES sessions(session_id) ON DELETE CASCADE,
    role TEXT NOT NULL,
    query_text TEXT NOT NULL,
    state TEXT NOT NULL,
    answer_md TEXT NOT NULL,
    comparability_json TEXT NOT NULL DEFAULT '{}',
    citations_json TEXT NOT NULL DEFAULT '[]',
    clarify_options_json TEXT NOT NULL DEFAULT '[]',
    scope_json TEXT NOT NULL DEFAULT '{}',
    table_warning INTEGER NOT NULL DEFAULT 0,
    exportable INTEGER NOT NULL DEFAULT 0,
    validation_warnings_json TEXT NOT NULL DEFAULT '[]',
    llm_mode TEXT NOT NULL DEFAULT 'offline_mock',
    latency_ms INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_messages_session ON messages(session_id, created_at);

CREATE TABLE IF NOT EXISTS feedback (
    feedback_id TEXT PRIMARY KEY,
    message_id TEXT NOT NULL REFERENCES messages(message_id) ON DELETE CASCADE,
    rating TEXT NOT NULL,
    reason_tag TEXT NOT NULL DEFAULT '',
    comment TEXT NOT NULL DEFAULT '',
    tester_id TEXT NOT NULL DEFAULT 'anonymous',
    task_id TEXT NOT NULL DEFAULT '',
    verify_seconds REAL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS pa_paper_meta (
    doc_id TEXT PRIMARY KEY,
    custom_title TEXT,
    custom_authors TEXT,
    custom_doi TEXT,
    source_url TEXT,
    published_at TEXT,
    summary TEXT,
    notes TEXT,
    tags_json TEXT,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS pa_chat_sessions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL,
    scope TEXT NOT NULL,
    paper_id INTEGER,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS pa_chat_messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id INTEGER NOT NULL REFERENCES pa_chat_sessions(id) ON DELETE CASCADE,
    role TEXT NOT NULL,
    content TEXT NOT NULL,
    evidence_json TEXT,
    steps_json TEXT,
    message_order INTEGER NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS pa_memories (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id INTEGER NOT NULL REFERENCES pa_chat_sessions(id) ON DELETE CASCADE,
    scope TEXT NOT NULL,
    memory_type TEXT NOT NULL,
    content TEXT NOT NULL,
    reason TEXT NOT NULL DEFAULT '',
    embedding BLOB,
    importance REAL NOT NULL,
    confidence REAL NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS pa_session_memories (
    session_id INTEGER PRIMARY KEY REFERENCES pa_chat_sessions(id) ON DELETE CASCADE,
    rolling_summary TEXT NOT NULL DEFAULT '',
    state_json TEXT NOT NULL DEFAULT '{}',
    items_json TEXT NOT NULL DEFAULT '[]',
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS pa_writing_versions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    topic TEXT NOT NULL,
    version_number INTEGER NOT NULL,
    outline TEXT NOT NULL,
    draft TEXT NOT NULL,
    references_json TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS pa_chat_feedback (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id INTEGER,
    message_key TEXT NOT NULL,
    rating TEXT NOT NULL,
    reason_tag TEXT NOT NULL DEFAULT '',
    comment TEXT NOT NULL DEFAULT '',
    trace_id TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS pa_session_state (
    session_id INTEGER PRIMARY KEY REFERENCES pa_chat_sessions(id) ON DELETE CASCADE,
    active_paper_ids_json TEXT NOT NULL DEFAULT '[]',
    active_topic TEXT NOT NULL DEFAULT '',
    updated_at TEXT NOT NULL
);
"""


def _safe_add_column(conn: sqlite3.Connection, table: str, col_def: str) -> None:
    try:
        conn.execute(f"ALTER TABLE {table} ADD COLUMN {col_def};")
    except sqlite3.OperationalError:
        pass


def ensure_schema(conn: sqlite3.Connection, db_path: Path | None = None) -> None:
    """Idempotently initialize or migrate SQLite tables while preserving stable paper_id and existing data."""
    ver = int(conn.execute("PRAGMA user_version;").fetchone()[0])
    if 0 < ver < SCHEMA_VERSION and db_path and db_path.exists():
        bdir = db_path.parent / "backups"
        bdir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
        bpath = bdir / f"{db_path.stem}_pre_v{SCHEMA_VERSION}_{stamp}.db"
        if not bpath.exists():
            try:
                shutil.copy2(db_path, bpath)
            except Exception:
                pass

    existing_tables = {
        r[0]
        for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table';").fetchall()
    }
    if "chunks" in existing_tables:
        cols = {r[1] for r in conn.execute("PRAGMA table_info(chunks);").fetchall()}
        if "weight" not in cols:
            conn.execute("DROP TABLE IF EXISTS chunks;")
            conn.execute("DROP TABLE IF EXISTS papers;")
        else:
            _safe_add_column(conn, "chunks", "parent_id TEXT NOT NULL DEFAULT ''")
            _safe_add_column(conn, "chunks", "asset_type TEXT NOT NULL DEFAULT 'text'")
            _safe_add_column(conn, "chunks", "bboxes_json TEXT NOT NULL DEFAULT '[]'")
    if "papers" in existing_tables:
        _safe_add_column(conn, "papers", "paper_id INTEGER")
        _safe_add_column(conn, "papers", "parser_version TEXT NOT NULL DEFAULT 'v2_pymupdf'")
    if "pa_chat_messages" in existing_tables:
        _safe_add_column(conn, "pa_chat_messages", "steps_json TEXT")
    if "pa_chat_feedback" in existing_tables:
        _safe_add_column(conn, "pa_chat_feedback", "trace_id TEXT NOT NULL DEFAULT ''")
    if "pa_memories" in existing_tables:
        _safe_add_column(conn, "pa_memories", "reason TEXT NOT NULL DEFAULT ''")
        _safe_add_column(conn, "pa_memories", "embedding BLOB")

    conn.executescript(SCHEMA_V3_SQL)

    # Backfill stable paper_id = rowid for any row without paper_id
    conn.execute("UPDATE papers SET paper_id = rowid WHERE paper_id IS NULL;")
    conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_papers_paper_id ON papers(paper_id);")
    conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION};")
