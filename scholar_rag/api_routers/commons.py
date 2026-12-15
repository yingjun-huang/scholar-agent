"""Shared Pydantic schemas, auxiliary table DDL, and stable paper_id mappers."""

from __future__ import annotations

import email.parser
import email.policy
import hashlib
import json
import re
import sqlite3
import threading
import unicodedata
from typing import Any

from fastapi import HTTPException
from pydantic import BaseModel, Field, field_validator

from scholar_rag.db import ScholarDB, utc_now_iso
from scholar_rag.pipeline import section_role_label
from scholar_rag.retrieval import RetrievalHit
from scholar_rag.workbench import infer_journal

PA_AUX_SCHEMA_SQL = """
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


class PaperUpdatePayload(BaseModel):
    title: str = Field(..., min_length=1, max_length=500)
    authors: str | None = None
    doi: str | None = None
    sourceUrl: str | None = None
    publishedAt: str | None = None
    summary: str | None = None
    notes: str | None = None
    tags: list[str] = Field(default_factory=list)


class PaperImportPayload(BaseModel):
    urlOrDoi: str = Field(..., min_length=1, max_length=1000)


class BatchImportPayload(BaseModel):
    urlsOrDois: list[str] = Field(default_factory=list, max_length=20)


class SemanticSearchPayload(BaseModel):
    query: str = Field(..., min_length=1, max_length=2000)
    paperId: int | None = None
    limit: int = Field(default=8, ge=1, le=30)
    excludeIntro: bool = False

    @field_validator("query")
    @classmethod
    def _non_empty_query(cls, v: str) -> str:
        s = v.strip()
        if not s:
            raise ValueError("检索问题不能为空白字符")
        return s


class ChatSessionCreatePayload(BaseModel):
    title: str | None = None
    scope: str = "library"
    paperId: int | None = None


class TraceableChatPayload(BaseModel):
    message: str = Field(..., min_length=1, max_length=4000)
    paperId: int | None = None
    scope: str = "library"
    sessionId: int | None = None
    excludeIntro: bool = False
    category: str = "all"
    surveyMode: bool = False
    workingPaperIds: list[int] = Field(default_factory=list)

    @field_validator("message")
    @classmethod
    def _non_empty_message(cls, v: str) -> str:
        s = v.strip()
        if not s:
            raise ValueError("提问内容不能为空白字符")
        return s


class FallbackChatPayload(BaseModel):
    message: str = Field(..., min_length=1, max_length=4000)
    paperId: int | None = None
    sessionId: int | None = None
    excludeIntro: bool = False

    @field_validator("message")
    @classmethod
    def _non_empty_message(cls, v: str) -> str:
        s = v.strip()
        if not s:
            raise ValueError("提问内容不能为空白字符")
        return s


class ChatFeedbackPayload(BaseModel):
    sessionId: int | None = None
    messageId: str = Field(..., min_length=1, max_length=120)
    rating: str = Field(..., pattern="^(up|down)$")
    reasonTag: str = Field(default="", max_length=120)
    comment: str = Field(default="", max_length=1000)


class WritingPayload(BaseModel):
    topic: str = Field(default="海冰遥感研究综述", max_length=1000)
    paperIds: list[int] = Field(default_factory=list)
    scope: str = "library"
    writingType: str = "literature-review"
    language: str = "zh"
    length: str = "standard"
    citationStyle: str = "gbt7714"
    outline: str | None = None
    draft: str | None = None
    excludeIntro: bool = False
    references: list[dict[str, Any]] | None = None
    evidence: list[dict[str, Any]] | None = None


class HtmlExportPayload(BaseModel):
    query: str = Field(..., min_length=1, max_length=2000)
    answer: str = Field(..., min_length=1, max_length=30000)
    evidence: list[dict[str, Any]] = Field(default_factory=list)
    scopeLabel: str = "当前文献库"
    scopedPaperCount: int = 0
    latencyMs: int = 0
    warnings: list[str] = Field(default_factory=list)
    createdAt: str = ""


class MatrixCompatPayload(BaseModel):
    paperIds: list[int] = Field(..., min_length=2, max_length=12)
    columns: list[dict[str, str]] = Field(default_factory=list)


class AuditCompatPayload(BaseModel):
    draftText: str = Field(..., min_length=10, max_length=4000)
    excludeIntro: bool = False
    maxSentences: int = Field(default=10, ge=1, le=20)


class AuditDeepCheckCitation(BaseModel):
    paperId: int | None = None
    shortLabel: str = ""
    pageNum: int = 1
    sectionRole: str = ""
    text: str = ""


class AuditDeepCheckSentence(BaseModel):
    index: int
    sentence: str
    citations: list[AuditDeepCheckCitation] = Field(default_factory=list)


class AuditDeepCheckPayload(BaseModel):
    sentences: list[AuditDeepCheckSentence] = Field(..., min_length=1, max_length=20)


class WritingVersionSavePayload(BaseModel):
    topic: str = Field(..., min_length=1, max_length=500)
    outline: str = ""
    draft: str = ""
    references: list[dict[str, Any]] = Field(default_factory=list)


def _clean_nfkc(text: str | None) -> str:
    return re.sub(r"\s+", " ", unicodedata.normalize("NFKC", text or "")).strip()


def _stable_chunk_int_id(chunk_id: str) -> int:
    digest = hashlib.sha1(chunk_id.encode("utf-8")).hexdigest()[:8]
    return int(digest, 16) & 0x7FFFFFFF


def _parse_multipart_file(content_type: str, body: bytes) -> tuple[str, bytes]:
    if not content_type or "multipart/form-data" not in content_type.lower():
        raise HTTPException(status_code=400, detail="请求头必须是 multipart/form-data")
    raw_msg = f"Content-Type: {content_type}\r\nMIME-Version: 1.0\r\n\r\n".encode("latin-1") + body
    msg = email.parser.BytesParser(policy=email.policy.default).parsebytes(raw_msg)
    if not msg.is_multipart():
        raise HTTPException(status_code=400, detail="无效的 multipart 上传内容")
    for part in msg.iter_parts():
        filename = part.get_filename()
        if filename is not None:
            payload = part.get_payload(decode=True)
            return filename, (payload if payload is not None else b"")
    raise HTTPException(status_code=400, detail="未在上传请求中找到文件字段")


_PA_SCHEMA_LOCK = threading.Lock()
_PA_SCHEMA_INIT_KEYS: set[tuple[str, int]] = set()


def ensure_pa_schema(db: ScholarDB) -> None:
    key = (str(db.db_path.resolve()), id(db))
    if key in _PA_SCHEMA_INIT_KEYS:
        return
    with _PA_SCHEMA_LOCK:
        if key in _PA_SCHEMA_INIT_KEYS:
            return
        with db.connection(write=True) as conn:
            conn.executescript(PA_AUX_SCHEMA_SQL)
            for col_sql in (
                "ALTER TABLE pa_chat_messages ADD COLUMN steps_json TEXT;",
                "ALTER TABLE pa_memories ADD COLUMN reason TEXT NOT NULL DEFAULT '';",
                "ALTER TABLE pa_memories ADD COLUMN embedding BLOB;",
                "ALTER TABLE pa_chat_feedback ADD COLUMN trace_id TEXT NOT NULL DEFAULT '';",
            ):
                try:
                    conn.execute(col_sql)
                except sqlite3.OperationalError:
                    pass
        _PA_SCHEMA_INIT_KEYS.add(key)


def _enrich_graph_lookup(runtime: Any) -> dict[str, dict[str, Any]]:
    graph = getattr(runtime, "library_graph", None) or {}
    return graph.get("paper_by_id") or {}


_ABS_MARKER_RE = re.compile(r"(?:^|\b)(?:Abstract|ABSTRACT)\s*[.:：\-\—]*\s*|摘\s*要\s*[：:\s]*")
_AFFIL_NOISE_RE = re.compile(
    r"(?:School of |Department of |University|Institute of |Correspondence|@|Received\s*:|Accepted\s*:|Published\s*:|Copyright|Key Laboratory)",
    re.IGNORECASE,
)


def _extract_clean_abstract_text(chunks: list[dict[str, Any]], fallback_title: str = "") -> str:
    candidates: list[tuple[int, int, str]] = []
    for idx, c in enumerate(chunks[:12]):
        txt = _clean_nfkc(c.get("text"))
        if len(txt) < 35:
            continue
        if "...." in txt or "目 录" in txt or "TABLE OF CONTENTS" in txt.upper():
            continue
        sec = c.get("section") or ""
        m_abs = _ABS_MARKER_RE.search(txt)
        if m_abs:
            after = txt[m_abs.end():].strip()
            if len(after) >= 45 and not _AFFIL_NOISE_RE.search(after[:140]):
                candidates.append((0, idx, after))
                continue
        if _AFFIL_NOISE_RE.search(txt[:160]):
            candidates.append((5, idx, txt))
            continue
        if sec == "Abstract":
            candidates.append((1, idx, txt))
            continue
        if fallback_title and txt.lower().startswith(fallback_title[:28].lower()):
            candidates.append((4, idx, txt))
            continue
        if sec in {"Introduction", "Methods", "Body"}:
            candidates.append((2, idx, txt))
        else:
            candidates.append((3, idx, txt))
    if not candidates:
        return ""
    candidates.sort(key=lambda x: (x[0], x[1]))
    best = _ABS_MARKER_RE.sub("", candidates[0][2]).strip()
    return (best[:235].rstrip() + "…") if len(best) > 235 else best


def _build_clean_abstract_map(db: ScholarDB, titles_by_doc: dict[str, str]) -> dict[str, str]:
    by_doc: dict[str, list[dict[str, Any]]] = {}
    with db.connection(write=False) as conn:
        rows = conn.execute(
            "SELECT doc_id, section, text FROM chunks WHERE weight > 0 AND chunk_index <= 12 ORDER BY doc_id, chunk_index ASC;"
        ).fetchall()
    for r in rows:
        by_doc.setdefault(r["doc_id"], []).append({"section": r["section"], "text": r["text"]})
    return {
        did: _extract_clean_abstract_text(chunk_list, titles_by_doc.get(did, ""))
        for did, chunk_list in by_doc.items()
    }


def _row_to_paper_item(
    row: dict[str, Any],
    meta: dict[str, Any] | None,
    graph_entry: dict[str, Any] | None,
    *,
    clean_abstract: str | None = None,
    include_detail: bool = False,
) -> dict[str, Any]:
    doi = meta["custom_doi"] if (meta and meta.get("custom_doi") is not None) else (row.get("doi") or "")
    doi_clean = doi.strip() or None
    cat_label = row.get("category_label") or row.get("category") or ""
    journal = infer_journal(row.get("doi") or "", row.get("category") or "")
    default_tags: list[str] = []
    for t in (cat_label, journal):
        if not t or t == "其他期刊/预印本":
            continue
        if cat_label == "学位论文" and t == "中文学位论文":
            continue
        if t not in default_tags:
            default_tags.append(t)
    if not default_tags and cat_label:
        default_tags = [cat_label]

    if meta and meta.get("tags_json"):
        try:
            tags = [str(x) for x in json.loads(meta["tags_json"])]
        except Exception:
            tags = default_tags
    else:
        tags = default_tags

    title = _clean_nfkc(
        meta["custom_title"] if (meta and meta.get("custom_title")) else row.get("title") or row.get("filename")
    )
    authors = (
        meta["custom_authors"]
        if (meta and meta.get("custom_authors") is not None)
        else (row.get("authors") or None)
    )
    if authors == "未知作者":
        authors = None

    raw_summary = None
    if meta and meta.get("summary") is not None:
        raw_summary = meta["summary"]
    elif clean_abstract:
        raw_summary = clean_abstract
    elif graph_entry and graph_entry.get("abstract_preview"):
        raw_summary = _clean_nfkc(graph_entry["abstract_preview"])

    source_url = (
        meta["source_url"]
        if (meta and meta.get("source_url") is not None)
        else (f"https://doi.org/{doi_clean}" if doi_clean else None)
    )
    published_at = (
        meta["published_at"]
        if (meta and meta.get("published_at") is not None)
        else (str(row["year"]) if row.get("year") else None)
    )

    item: dict[str, Any] = {
        "id": int(row["id"]),
        "docId": row["doc_id"],
        "title": title,
        "authors": authors,
        "filename": row["filename"],
        "status": "READY",
        "summary": raw_summary,
        "tags": tags,
        "doi": doi_clean,
        "sourceUrl": source_url,
        "publishedAt": published_at,
        "createdAt": row["created_at"],
    }
    if include_detail:
        item["pageCount"] = int(row.get("page_count") or 0)
        item["notes"] = meta.get("notes") if meta else None
    return item


def _load_all_papers_mapped(
    runtime: Any,
    *,
    include_detail: bool = False,
) -> tuple[list[dict[str, Any]], dict[int, dict[str, Any]], dict[str, int]]:
    db: ScholarDB = runtime.db
    ensure_pa_schema(db)
    with db.connection(write=False) as conn:
        paper_rows = [
            dict(r)
            for r in conn.execute(
                "SELECT COALESCE(paper_id, rowid) AS id, * FROM papers ORDER BY COALESCE(year, 0) DESC, short_label ASC;"
            ).fetchall()
        ]
        meta_rows = {
            r["doc_id"]: dict(r)
            for r in conn.execute("SELECT * FROM pa_paper_meta;").fetchall()
        }

    graph_lookup = _enrich_graph_lookup(runtime)
    titles_by_doc = {r["doc_id"]: _clean_nfkc(r.get("title") or "") for r in paper_rows}
    clean_abstracts = _build_clean_abstract_map(db, titles_by_doc)
    items: list[dict[str, Any]] = []
    by_int_id: dict[int, dict[str, Any]] = {}
    doc_to_int: dict[str, int] = {}
    for row in paper_rows:
        pid = int(row["id"])
        did = row["doc_id"]
        doc_to_int[did] = pid
        by_int_id[pid] = row
        items.append(
            _row_to_paper_item(
                row,
                meta_rows.get(did),
                graph_lookup.get(did),
                clean_abstract=clean_abstracts.get(did),
                include_detail=include_detail,
            )
        )
    return items, by_int_id, doc_to_int


def _get_paper_row_by_int_id(db: ScholarDB, paper_id: int) -> tuple[dict[str, Any], dict[str, Any] | None]:
    ensure_pa_schema(db)
    row_d = db.get_paper_by_int_id(paper_id)
    if row_d is None:
        raise HTTPException(status_code=404, detail=f"文献 #{paper_id} 不存在")
    with db.connection(write=False) as conn:
        meta_row = conn.execute("SELECT * FROM pa_paper_meta WHERE doc_id = ?;", (row_d["doc_id"],)).fetchone()
    return row_d, (dict(meta_row) if meta_row else None)


def _hydrate_single_paper_item(rt: Any, paper_id: int) -> dict[str, Any]:
    row_d, meta = _get_paper_row_by_int_id(rt.db, paper_id)
    did = row_d["doc_id"]
    with rt.db.connection(write=False) as conn:
        c_rows = [
            {"section": r["section"], "text": r["text"]}
            for r in conn.execute(
                "SELECT section, text FROM chunks WHERE doc_id = ? AND weight > 0 AND chunk_index <= 12 ORDER BY chunk_index ASC;",
                (did,),
            ).fetchall()
        ]
    clean_abs = _extract_clean_abstract_text(c_rows, _clean_nfkc(row_d.get("title") or ""))
    return _row_to_paper_item(
        row_d,
        meta,
        _enrich_graph_lookup(rt).get(did),
        clean_abstract=clean_abs,
        include_detail=True,
    )


def _hits_to_evidence_chunks(
    hits: list[RetrievalHit],
    doc_to_int: dict[str, int],
) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for idx, h in enumerate(hits):
        pid = doc_to_int.get(h.doc_id, 0)
        sim = float(h.final_score if h.final_score > 0 else h.rerank_score or 0.5)
        sim = max(0.0, min(0.999, sim))
        title_clean = _clean_nfkc(h.title)
        out.append(
            {
                "chunkId": _stable_chunk_int_id(h.chunk_id) + idx,
                "rawChunkId": h.chunk_id,
                "paperId": pid,
                "paperTitle": f"{title_clean} · PDF 第 {h.page_start} 页",
                "chunkIndex": max(0, int(h.page_start) - 1),
                "pageNum": int(h.page_start),
                "section": h.section,
                "sectionRole": section_role_label(h.section),
                "highlightProbe": h.highlight_probe,
                "content": h.text,
                "similarity": round(sim, 4),
            }
        )
    return out


def _citations_to_evidence_chunks(
    citations: list[dict[str, Any]],
    doc_to_int: dict[str, int],
) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for idx, c in enumerate(citations):
        pid = doc_to_int.get(c.get("doc_id", ""), 0)
        sim = float(c.get("final_score") or c.get("rerank_score") or 0.5)
        sim = max(0.0, min(0.999, sim))
        title_clean = _clean_nfkc(c.get("title") or c.get("short_label") or "")
        pg = int(c.get("page_start") or c.get("page_num") or 1)
        sec = str(c.get("section") or "Body")
        raw_cid = str(c.get("chunk_id") or f"{pid}_{idx}")
        out.append(
            {
                "citeIndex": idx + 1,
                "chunkId": _stable_chunk_int_id(raw_cid),
                "rawChunkId": raw_cid,
                "paperId": pid,
                "paperTitle": f"{title_clean} · PDF 第 {pg} 页",
                "chunkIndex": max(0, pg - 1),
                "pageNum": pg,
                "section": sec,
                "sectionRole": str(c.get("section_role") or section_role_label(sec)),
                "highlightProbe": str(c.get("highlight_probe") or ""),
                "content": str(c.get("text") or ""),
                "similarity": round(sim, 4),
            }
        )
    return out


def _format_ref_entry(idx: int, row: dict[str, Any], style: str) -> str:
    authors = (row.get("authors") or "Unknown").strip()
    if authors == "未知作者":
        authors = "Unknown"
    year = str(row.get("year") or "n.d.")
    title = _clean_nfkc(row.get("title") or row.get("filename"))
    journal = infer_journal(row.get("doi") or "", row.get("category") or "")
    doi = (row.get("doi") or "").strip()
    if style in {"apa", "ieee"}:
        authors = re.sub(r"\s*和\s*", " & " if style == "apa" else " and ", authors)
        authors = re.sub(r"(?<=[A-Za-z])\s*等\b|\s+等$", " et al.", authors)
    if style == "apa":
        doi_part = f" https://doi.org/{doi}" if doi else ""
        return f"{authors} ({year}). {title}. {journal}.{doi_part}"
    if style == "ieee":
        doi_part = f", doi: {doi}" if doi else ""
        return f"[{idx}] {authors}, \"{title},\" {journal}, {year}{doi_part}."
    doi_part = f" DOI: {doi}." if doi else ""
    doc_type = "D" if (row.get("category") == "学位论文" or journal == "中文学位论文") else "J"
    return f"[{idx}] {authors}. {title}[{doc_type}]. {journal}, {year}.{doi_part}"


def _format_bibtex_entry(row: dict[str, Any]) -> tuple[str, str]:
    authors = (row.get("authors") or "Unknown").strip()
    if authors == "未知作者":
        authors = "Unknown"
    year = str(row.get("year") or "n.d.")
    title = _clean_nfkc(row.get("title") or row.get("filename"))
    journal = infer_journal(row.get("doi") or "", row.get("category") or "")
    doi = (row.get("doi") or "").strip()
    first_tok = re.sub(r"[^A-Za-z0-9]", "", (authors.split(",")[0] or authors.split(" ")[0] or "ref")) or "ref"
    cit_key = f"{first_tok.lower()}{year}"
    entry_type = "phdthesis" if (row.get("category") == "学位论文" or journal == "中文学位论文") else "article"
    lines = [
        f"@{entry_type}{{{cit_key},",
        f"  author = {{{authors}}},",
        f"  title = {{{title}}},",
        f"  year = {{{year}}},",
        f"  {'school' if entry_type == 'phdthesis' else 'journal'} = {{{journal}}},",
    ]
    if doi:
        lines.append(f"  doi = {{{doi}}},")
    lines.append("}")
    return cit_key, "\n".join(lines)
