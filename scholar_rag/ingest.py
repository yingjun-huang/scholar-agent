"""dsh-kb-rag-grade PDF ingestion: DOI/XMP extraction, largest-font title, cross-page chunking, GPU embedding."""

from __future__ import annotations

import hashlib
import json
import re
from collections import Counter
from pathlib import Path
from typing import Any, Callable

import pymupdf

from scholar_rag.cleaning import (
    chunk_document_pages,
    clean_academic_text,
    detect_language,
    parse_references,
)
from scholar_rag.db import ScholarDB, utc_now_iso
from scholar_rag.embeddings import EmbedderProtocol

CATEGORY_LABELS = {
    "01_Core_RemoteSensing_and_Imagery": "遥感影像",
    "02_Theoretical_and_Numerical_Models": "理论与数值模式",
    "学位论文": "学位论文",
    "用户上传": "用户上传",
}

_FILENAME_YEAR_RE = re.compile(r"^(?P<authors>.+?)\s*-\s*(?P<year>(?:19|20)\d{2})\s*-\s*(?P<title>.+)$")
_FILENAME_NOYEAR_RE = re.compile(r"^(?P<authors>[^-]+?)\s*-\s*(?P<title>.+)$")
_FIRST_AUTHOR_RE = re.compile(r"^([^\s等,，;；]+)")
_DOI_RE = re.compile(r"(10\.\d{4,9}/[-._;()/:A-Za-z0-9]+)")
_JUNK_TITLE_RE = re.compile(r"(?:\.indd|\.pdf|Microsoft Word|untitled|document)", re.I)


def _extract_largest_font_title(page: pymupdf.Page) -> str:
    try:
        info = page.get_text("dict") or {}
    except Exception:
        return ""
    best_size = 0.0
    lines_by_size: list[tuple[float, str]] = []
    for b in info.get("blocks", []):
        if b.get("type") != 0:
            continue
        for ln in b.get("lines", []):
            spans = ln.get("spans", [])
            txt = "".join(s.get("text", "") for s in spans).strip()
            if len(txt) < 6 or _JUNK_TITLE_RE.search(txt):
                continue
            max_sz = max((float(s.get("size", 0.0)) for s in spans), default=0.0)
            if max_sz > best_size:
                best_size = max_sz
            lines_by_size.append((max_sz, txt))
    if best_size < 11.0:
        return ""
    title_parts = [t for sz, t in lines_by_size if sz >= best_size * 0.92 and not t.startswith(("http", "doi:"))]
    joined = " ".join(title_parts[:3]).strip()
    return joined[:180] if len(joined) >= 10 else ""


_BAD_ZH_AUTHORS = {
    "导师", "指导教师", "指导老师", "指导", "姓名", "专业", "学院", "学校",
    "学位", "论文", "日期", "教授", "副教授", "研究员", "博士", "硕士", "题目",
}


def parse_paper_metadata(
    pdf_path: Path,
    category: str,
    first_page_text: str,
    *,
    pdf_meta: dict[str, str] | None = None,
    xmp_xml: str = "",
    largest_title: str = "",
) -> dict[str, Any]:
    """Cascade metadata extraction modeled on dsh-kb-rag.extract_meta."""
    stem = pdf_path.stem.strip()
    authors = "未知作者"
    year: int | None = None
    title = ""
    doi = ""

    m = _FILENAME_YEAR_RE.match(stem)
    if m:
        authors = m.group("authors").strip()
        year = int(m.group("year"))
        title = m.group("title").strip()
    else:
        m2 = _FILENAME_NOYEAR_RE.match(stem)
        if m2:
            authors = m2.group("authors").strip()
            title = m2.group("title").strip()
        else:
            title = stem

    # Title cascade: filename truncated title -> PDF metadata -> largest font page 1 -> stem
    meta_title = (pdf_meta or {}).get("title", "").strip()
    if meta_title and len(meta_title) >= 12 and not _JUNK_TITLE_RE.search(meta_title):
        if len(meta_title) > len(title):
            title = meta_title
    elif largest_title and len(largest_title) > len(title):
        title = largest_title

    # Cover-page fallback for Chinese theses without author/year in filename
    if category == "学位论文" and first_page_text:
        if authors == "未知作者":
            am = re.search(r"(?:作者姓名|作[ \t]*者|研究生|申[ \t]*请[ \t]*人)[ \t]*[:：]?[ \t]*([\u4e00-\u9fff]{2,4})", first_page_text)
            if am and am.group(1) not in _BAD_ZH_AUTHORS:
                authors = am.group(1)
        if year is None:
            ym_zh = re.search(r"(?:答辩日期|提交日期|学位授予日期|年\s*份|20\d{2}\s*年)[^\n]{0,20}((?:19|20)\d{2})", first_page_text)
            if not ym_zh:
                ym_zh = re.search(r"(20[0-3]\d)\s*年\s*[0-9一二三四五六七八九十]{1,2}\s*月", first_page_text)
            if ym_zh:
                cand = int(ym_zh.group(1))
                if 2000 <= cand <= 2035:
                    year = cand

    if year is None and first_page_text:
        ym = re.search(
            r"(?:©|Published|Received|Accepted|Volume|The Cryosphere|Geophys\. Res\.)[^\n]{0,40}\b((?:19|20)\d{2})\b",
            first_page_text,
            re.I,
        )
        if ym:
            cand = int(ym.group(1))
            if 1980 <= cand <= 2035:
                year = cand

    # DOI cascade: page 1 text (before References) -> XMP metadata
    scope = first_page_text or ""
    ref_cut = re.search(r"\breferences\b|\bbibliography\b", scope, re.I)
    if ref_cut:
        scope = scope[: ref_cut.start()]
    md = re.search(r"doi\s*[:：]\s*(10\.\d{4,9}/[-._;()/:A-Za-z0-9]+)", scope, re.I) or _DOI_RE.search(scope)
    if md:
        doi = md.group(1).rstrip(".,;)")
    elif xmp_xml:
        mx = _DOI_RE.search(xmp_xml)
        if mx:
            doi = mx.group(1).rstrip(".,;)")

    year_label = str(year) if year is not None else "年份未知"
    am_first = _FIRST_AUTHOR_RE.match(authors)
    first_author = am_first.group(1) if am_first else authors
    if "等" in authors and not first_author.endswith("等"):
        author_short = f"{first_author} 等"
    elif "和" in authors:
        author_short = authors
    else:
        author_short = first_author

    return {
        "authors": authors,
        "year": year,
        "year_label": year_label,
        "title": title,
        "doi": doi,
        "author_short": author_short,
        "category": category,
        "category_label": CATEGORY_LABELS.get(category, category),
    }


def assign_disambiguated_short_labels(papers: list[dict[str, Any]]) -> None:
    """Disambiguate colliding author+year labels like Hwang 2017a / 2017b and Stern 2018a / 2018b."""
    groups: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for p in papers:
        key = (p["author_short"], p["year_label"])
        groups.setdefault(key, []).append(p)

    for (author_short, year_label), items in groups.items():
        if len(items) == 1:
            p = items[0]
            stem = Path(p["filename"]).stem if p.get("filename") else p["title"]
            if author_short == "未知作者":
                p["short_label"] = stem
            elif year_label == "年份未知":
                short_title = stem[:16] + ("…" if len(stem) > 16 else "")
                p["short_label"] = f"{author_short} ({short_title})"
            else:
                p["short_label"] = f"{author_short} ({year_label})"
        else:
            items.sort(key=lambda x: x["filename"])
            for idx, p in enumerate(items):
                suffix = chr(ord("a") + idx)
                stem = Path(p["filename"]).stem if p.get("filename") else p["title"]
                if author_short == "未知作者":
                    p["short_label"] = stem
                elif year_label == "年份未知":
                    p["short_label"] = f"{author_short} ({stem[:14]}…)"
                else:
                    p["short_label"] = f"{author_short} ({year_label}{suffix})"


def extract_single_pdf(pdf_path: Path, corpus_root: Path) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Extract clean cross-page paragraphs, sections, weights, and weight=0 References from one PDF."""
    rel_path = pdf_path.relative_to(corpus_root).as_posix()
    category = pdf_path.parent.name if pdf_path.parent != corpus_root else "其他"
    raw_bytes = pdf_path.read_bytes()
    sha256 = hashlib.sha256(raw_bytes).hexdigest()
    doc_id = f"doc_{sha256[:12]}"

    doc = pymupdf.open(str(pdf_path))
    try:
        page_count = doc.page_count
        pdf_meta = doc.metadata or {}
        try:
            xmp_xml = doc.get_xml_metadata() or ""
        except Exception:
            xmp_xml = ""

        largest_title = _extract_largest_font_title(doc[0]) if page_count > 0 else ""
        pages_blocks: list[tuple[int, list[str]]] = []
        noise_ratios: list[float] = []
        first_page_text = ""

        for idx in range(page_count):
            page = doc[idx]
            page_h = float(page.rect.height or 800.0)
            blocks = page.get_text("blocks") or []
            kept_blocks: list[str] = []
            for b in blocks:
                if len(b) < 7 or int(b[6]) != 0:
                    continue
                y0, y1, btxt = float(b[1]), float(b[3]), str(b[4] or "").strip()
                if not btxt:
                    continue
                is_edge = (y1 < page_h * 0.085) or (y0 > page_h * 0.915)
                if is_edge and (
                    (
                        len(btxt) <= 110
                        and (("\n" not in btxt) or len(btxt) <= 55 or re.match(r"^[-\s\d]+$", btxt))
                    )
                    or (
                        len(btxt) <= 320
                        and re.search(
                            r"(?:Authorized\s+licensed\s+use|IEEE\s+permission|This\s+article\s+has\s+been\s+accepted|Downloaded\s+from|Terms\s+and\s+Conditions|Digital\s+Object\s+Identifier)",
                            btxt,
                            re.I,
                        )
                    )
                ):
                    continue
                cleaned_blk, noise = clean_academic_text(btxt)
                if cleaned_blk:
                    kept_blocks.append(cleaned_blk)
                    noise_ratios.append(noise)

            if idx == 0:
                first_page_text = "\n\n".join(kept_blocks)
            pages_blocks.append((idx + 1, kept_blocks))
    finally:
        doc.close()

    sample_text = "\n".join(
        "\n".join(blks) for _, blks in pages_blocks[:3]
    )
    doc_lang = detect_language(sample_text)
    meta = parse_paper_metadata(
        pdf_path,
        category,
        first_page_text,
        pdf_meta=pdf_meta,
        xmp_xml=xmp_xml,
        largest_title=largest_title,
    )

    chunks, refs_cutoff_page = chunk_document_pages(pages_blocks, doc_lang=doc_lang)
    for seq, ch in enumerate(chunks):
        ch["chunk_id"] = f"{doc_id}_p{ch['page_num']:03d}_{seq:04d}"
        ch["chunk_index"] = seq

    refs_text = "\n".join(c["text"] for c in chunks if c["section"] == "References")
    refs_parsed = parse_references(refs_text)

    avg_noise = round(sum(noise_ratios) / max(1, len(noise_ratios)), 4)
    paper = {
        "doc_id": doc_id,
        "filename": pdf_path.name,
        "rel_path": rel_path,
        "category": category,
        "category_label": meta["category_label"],
        "title": meta["title"],
        "authors": meta["authors"],
        "author_short": meta["author_short"],
        "year": meta["year"],
        "year_label": meta["year_label"],
        "short_label": "",
        "doi": meta["doi"],
        "language": doc_lang,
        "page_count": page_count,
        "refs_count": len(refs_parsed),
        "refs_truncated": refs_cutoff_page is not None,
        "refs_cutoff_page": refs_cutoff_page,
        "ocr_noise_ratio": avg_noise,
        "file_size_bytes": len(raw_bytes),
        "sha256": sha256,
        "created_at": utc_now_iso(),
    }
    return paper, chunks


def ingest_corpus(
    *,
    corpus_dir: Path,
    db: ScholarDB,
    embedder: EmbedderProtocol,
    report_path: Path | None = None,
    limit: int | None = None,
    batch_size: int = 32,
) -> dict[str, Any]:
    """Ingest all PDFs into SQLite with global length-sorted BGE-M3 ONNX encoding."""
    pdf_files = sorted(corpus_dir.rglob("*.pdf"))
    if limit is not None:
        pdf_files = pdf_files[:limit]

    extracted: list[tuple[dict[str, Any], list[dict[str, Any]]]] = []
    seen_hashes: set[str] = set()
    skipped_dups: list[str] = []
    errors: list[dict[str, str]] = []

    for pdf_path in pdf_files:
        try:
            paper, chunks = extract_single_pdf(pdf_path, corpus_dir)
            if paper["sha256"] in seen_hashes:
                skipped_dups.append(paper["rel_path"])
                continue
            seen_hashes.add(paper["sha256"])
            extracted.append((paper, chunks))
        except Exception as exc:
            errors.append({"file": str(pdf_path), "error": str(exc)})

    papers_only = [p for p, _ in extracted]
    assign_disambiguated_short_labels(papers_only)

    db.clear_corpus()

    all_texts_to_encode: list[str] = []
    chunk_refs: list[dict[str, Any]] = []
    max_chunk_chars = 0

    for paper, chunks in extracted:
        for c in chunks:
            if float(c.get("weight", 1.0)) <= 0.0:
                c["embedding"] = None  # References are excluded from vector retrieval
                continue
            text_for_vec = f"{paper['short_label']} | {c['section']} | {c['text']}"
            all_texts_to_encode.append(text_for_vec)
            chunk_refs.append(c)
            max_chunk_chars = max(max_chunk_chars, len(c["text"]))

    if all_texts_to_encode:
        all_vecs = embedder.encode_texts(all_texts_to_encode, batch_size=batch_size)
        for c, vec in zip(chunk_refs, all_vecs):
            c["embedding"] = vec

    total_pages = 0
    total_searchable = 0
    total_ref_chunks = 0
    total_caption_chunks = 0
    no_refs_files: list[str] = []
    noisy_ocr_files: list[dict[str, Any]] = []
    year_unknown_files: list[str] = []
    dois_extracted = 0

    for paper, chunks in extracted:
        db.upsert_paper_and_chunks(paper, chunks)
        total_pages += paper["page_count"]
        searchable = [c for c in chunks if c["weight"] > 0.0]
        total_searchable += len(searchable)
        total_ref_chunks += len(chunks) - len(searchable)
        total_caption_chunks += sum(1 for c in searchable if c["is_caption_or_table"])
        if paper["doi"]:
            dois_extracted += 1
        if not paper["refs_truncated"]:
            no_refs_files.append(paper["rel_path"])
        if paper["ocr_noise_ratio"] >= 0.015:
            noisy_ocr_files.append({"file": paper["rel_path"], "noise_ratio": paper["ocr_noise_ratio"]})
        if paper["year"] is None:
            year_unknown_files.append(paper["rel_path"])

    cat_counts = dict(Counter(p["category"] for p in papers_only))
    lang_counts = dict(Counter(p["language"] for p in papers_only))

    report = {
        "generated_at": utc_now_iso(),
        "corpus_dir": str(corpus_dir),
        "papers_indexed": len(papers_only),
        "skipped_duplicates": skipped_dups,
        "errors": errors,
        "total_pages": total_pages,
        "searchable_chunks": total_searchable,
        "references_chunks": total_ref_chunks,
        "caption_or_table_chunks": total_caption_chunks,
        "max_chunk_chars": max_chunk_chars,
        "dois_extracted": dois_extracted,
        "category_counts": cat_counts,
        "language_counts": lang_counts,
        "refs_not_detected_count": len(no_refs_files),
        "refs_not_detected_files": no_refs_files,
        "noisy_ocr_files": noisy_ocr_files,
        "year_unknown_files": year_unknown_files,
        "sample_papers": [
            {
                "short_label": p["short_label"],
                "year_label": p["year_label"],
                "doi": p["doi"],
                "refs_count": p["refs_count"],
                "pages": p["page_count"],
            }
            for p in papers_only[:15]
        ],
    }
    if report_path is not None:
        report_path.parent.mkdir(parents=True, exist_ok=True)
        report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return report


def ingest_uploaded_pdf(
    pdf_path: Path,
    uploads_root: Path,
    db: ScholarDB,
    embedder: EmbedderProtocol,
    *,
    category: str = "用户上传",
    assets_dir: Path | None = None,
    use_docling: bool = False,
    on_stage: Callable[[str], None] | None = None,
) -> dict[str, Any]:
    """Process one uploaded PDF through multimodal PARSING -> CHUNKING -> EMBEDDING -> INDEXING into SQLite."""
    from scholar_rag.parsing.docling_parser import extract_document

    if on_stage:
        on_stage("PARSING")
    eff_assets = assets_dir or (uploads_root.parent / "assets")
    extracted = extract_document(
        pdf_path,
        uploads_root,
        assets_dir=eff_assets,
        use_docling=use_docling,
        extract_figures=True,
    )
    paper = extracted["paper"]
    parents = extracted["parents"]
    chunks = extracted["chunks"]
    assets = extracted["assets"]
    profile = extracted["profile"]

    paper["category"] = category
    paper["category_label"] = CATEGORY_LABELS.get(category, category)

    if on_stage:
        on_stage("CHUNKING")
    searchable = [c for c in chunks if float(c.get("weight", 1.0)) > 0.0]
    if not searchable:
        raise ValueError("PDF 未提取到有效文本切片（可能为纯扫描件或空文档）")

    assign_disambiguated_short_labels([paper])
    existing_labels = {p["short_label"] for p in db.list_paper_summaries() if p["doc_id"] != paper["doc_id"]}
    if paper["short_label"] in existing_labels:
        paper["short_label"] = f"{paper['short_label']} (上传)"

    if on_stage:
        on_stage("EMBEDDING")
    texts_to_encode = [
        f"[{paper['short_label']} | {c['section']} | {c.get('asset_type', 'text')}] {c['text']}"
        for c in searchable
    ]
    vecs = embedder.encode_texts(texts_to_encode, batch_size=16)
    for c, vec in zip(searchable, vecs):
        c["embedding"] = vec
    for c in chunks:
        if float(c.get("weight", 1.0)) <= 0.0:
            c["embedding"] = None

    if on_stage:
        on_stage("INDEXING")
    db.upsert_paper_and_chunks(
        paper,
        chunks,
        parents=parents,
        assets=assets,
        profile=profile,
    )
    try:
        from scholar_rag.parsing.metadata import extract_citation_edges

        ref_text = "\n".join(c["text"] for c in chunks if c.get("section") == "References")
        if ref_text and hasattr(db, "upsert_paper_citations"):
            all_papers = db.list_papers()
            edges = extract_citation_edges(all_papers, {paper["doc_id"]: ref_text})
            if edges:
                db.upsert_paper_citations(edges)
    except Exception:
        pass
    return db.get_paper(paper["doc_id"]) or paper
