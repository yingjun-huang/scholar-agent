"""Multimodal v3 PDF extractor: Probe -> Docling/PyMuPDF2D Tables + BBox + RapidOCR -> Parent-Child + Assets."""

from __future__ import annotations

import hashlib
import logging
import re
import threading
import unicodedata
from pathlib import Path
from typing import Any

import pymupdf

from scholar_rag.cleaning import (
    clean_academic_text,
    clean_inline,
    detect_language,
    match_section_prefix,
    parse_references,
)
from scholar_rag.db import utc_now_iso
from scholar_rag.ingest import (
    _extract_largest_font_title,
    assign_disambiguated_short_labels,
    parse_paper_metadata,
)
from scholar_rag.parsing.chunker import build_parent_child_chunks
from scholar_rag.parsing.figure_extractor import extract_figures_from_pdf
from scholar_rag.parsing.metadata import compile_paper_profile_offline
from scholar_rag.parsing.probe import PdfProbeReport, probe_pdf_health
from scholar_rag.providers.gpu_guard import IdleResourceReleaser, release_cuda_cache

logger = logging.getLogger(__name__)

# Curated high-precision dictionary for PyMuPDF missing-space artifacts (zero false splits)
_GLUED_WORD_REPLACEMENTS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"\binthe\b", re.I), "in the"),
    (re.compile(r"\bofthe\b", re.I), "of the"),
    (re.compile(r"\btothe\b", re.I), "to the"),
    (re.compile(r"\bforthe\b", re.I), "for the"),
    (re.compile(r"\bbythe\b", re.I), "by the"),
    (re.compile(r"\bonthe\b", re.I), "on the"),
    (re.compile(r"\bwiththe\b", re.I), "with the"),
    (re.compile(r"\bandthe\b", re.I), "and the"),
    (re.compile(r"\bfromthe\b", re.I), "from the"),
    (re.compile(r"\batthe\b", re.I), "at the"),
    (re.compile(r"\basthe\b", re.I), "as the"),
    (re.compile(r"\bisthe\b", re.I), "is the"),
    (re.compile(r"\bthatthe\b", re.I), "that the"),
    (re.compile(r"\bwhichthe\b", re.I), "which the"),
    (re.compile(r"\btothese\b", re.I), "to these"),
    (re.compile(r"\btounderstand\b", re.I), "to understand"),
    (re.compile(r"\btodiscuss\b", re.I), "to discuss"),
    (re.compile(r"\btoexamine\b", re.I), "to examine"),
    (re.compile(r"\btodetermine\b", re.I), "to determine"),
    (re.compile(r"\btomodel\b", re.I), "to model"),
    (re.compile(r"\btocalculate\b", re.I), "to calculate"),
    (re.compile(r"\btocompare\b", re.I), "to compare"),
    (re.compile(r"\btoreduce\b", re.I), "to reduce"),
    (re.compile(r"\btocapture\b", re.I), "to capture"),
    (re.compile(r"\bareactive\b", re.I), "are active"),
    (re.compile(r"\banoverall\b", re.I), "an overall"),
    (re.compile(r"\balsodiscussed\b", re.I), "also discussed"),
    (re.compile(r"\bthenmodified\b", re.I), "then modified"),
    (re.compile(r"\bafew\b", re.I), "a few"),
    (re.compile(r"\blongerterm\b", re.I), "longer term"),
    (re.compile(r"\bfloesand\b", re.I), "floes and"),
    (re.compile(r"\bandother\b", re.I), "and other"),
    (re.compile(r"\busedto\b", re.I), "used to"),
    (re.compile(r"\bdueto\b", re.I), "due to"),
    (re.compile(r"\bcanbe\b", re.I), "can be"),
    (re.compile(r"\bmayalso\b", re.I), "may also"),
    (re.compile(r"\busingthis\b", re.I), "using this"),
    (re.compile(r"\bunderthe\b", re.I), "under the"),
    (re.compile(r"\bthenext\b", re.I), "the next"),
    (re.compile(r"\barein\b", re.I), "are in"),
    (re.compile(r"\bsharpchange\b", re.I), "sharp change"),
    (re.compile(r"\balsoyields\b", re.I), "also yields"),
    (re.compile(r"\btooceanic\b", re.I), "to oceanic"),
    (re.compile(r"\blargerfloes\b", re.I), "larger floes"),
    (re.compile(r"\bhigherperimeter\b", re.I), "higher perimeter"),
    (re.compile(r"\bthoseoflarger\b", re.I), "those of larger"),
    (re.compile(r"\bleadingtoa\b", re.I), "leading to a"),
    (re.compile(r"\bthesestudies\b", re.I), "these studies"),
    (re.compile(r"\busingthe\b", re.I), "using the"),
    (re.compile(r"\btoapproximately\b", re.I), "to approximately"),
    (re.compile(r"\bfinalprediction\b", re.I), "final prediction"),
    (re.compile(r"\bwasconfigured\b", re.I), "was configured"),
    (re.compile(r"\biceconcentration\b", re.I), "ice concentration"),
    (re.compile(r"\bseaice\b", re.I), "sea ice"),
    (re.compile(r"\bfloesize\b", re.I), "floe size"),
]

_EXTRA_BOILERPLATE_RE = re.compile(
    r"(?:Downloaded\s+from\s+https?://[^\s]*|"
    r"Elementa:\s*Science\s+of\s+the\s+Anthropocene[^\n]*|"
    r"©\s*\d{4}\s*The\s+Author\(s\)[^\n]*|"
    r"Contents\s+lists\s+available\s+at\s+ScienceDirect[^\n]*|"
    r"journal\s+homepage:\s*www\.elsevier\.com[^\n]*|"
    r"若有不实之处[^\n]*承担相关法律责任[^\n]*|"
    r"本人郑重声明[^\n]*|"
    r"学位论文原创性声明[^\n]*|"
    r"学位论文版权使用授权书[^\n]*)",
    re.IGNORECASE,
)

_FIG_TOC_HEADER_RE = re.compile(r"^\s*(?:插图目录|表格目录|图清单|表清单|目\s*录|List\s+of\s+(?:Figures|Tables))\s*$", re.I)
_FIG_TOC_LINE_RE = re.compile(r"^(?:图|表|Fig\.?|Table)\s*\d+(?:[.\-]\d+)*\s+.{3,90}\s+\d{1,3}\s*$", re.I)
_EXTRA_SECTION_RE: list[tuple[re.Pattern[str], str, float]] = [
    (re.compile(r"^(?:\d+(?:\.\d+)*\s+)?(?:observations?|field\s+observations?|satellite\s+data|data\s+and\s+methods?|study\s+region|study\s+site|methodology|theory|theoretical\s+background)\b", re.I), "Methods", 1.2),
    (re.compile(r"^(?:[IVX]+\.\s+)?(?:experimental\s+results?|accuracy\s+assessment|quantitative\s+evaluation|model\s+validation|sensitivity\s+analysis)\b", re.I), "Results", 1.0),
    (re.compile(r"^(?:[IVX]+\.\s+)?(?:introduction|background)\b", re.I), "Introduction", 1.0),
    (re.compile(r"^(?:[IVX]+\.\s+)?(?:conclusions?|summary\s+and\s+conclusions?|concluding\s+remarks)\b", re.I), "Conclusion", 1.0),
    (re.compile(r"^(?:\d+(?:\.\d+)*\s+)?(?:references|literature\s+cited|bibliography|参考文献)\b", re.I), "References", 0.0),
]

_THESIS_AUTHOR_RE = re.compile(r"(?:作\s*者\s*姓\s*名|研\s*究\s*生|学\s*位\s*申\s*请\s*人|作者)\s*[:：]\s*([\u4e00-\u9fff]{2,4})")
_THESIS_YEAR_RE = re.compile(r"(?:答辩日期|提交日期|完成时间|年\s*月)\s*[:：]?\s*((?:19|20)\d{2})\s*[年\-/.]")
_CN_YEAR_MAP = {"〇": "0", "零": "0", "O": "0", "一": "1", "二": "2", "三": "3", "四": "4", "五": "5", "六": "6", "七": "7", "八": "8", "九": "9"}

_RAPIDOCR_LOCK = threading.Lock()
_RAPIDOCR_ENGINE: Any = None


def _get_rapidocr() -> Any | None:
    global _RAPIDOCR_ENGINE
    with _RAPIDOCR_LOCK:
        if _RAPIDOCR_ENGINE is not None:
            return _RAPIDOCR_ENGINE
        try:
            from rapidocr_onnxruntime import RapidOCR

            _RAPIDOCR_ENGINE = RapidOCR()
            return _RAPIDOCR_ENGINE
        except Exception as exc:
            logger.warning("RapidOCR unavailable: %s", exc)
            return None


def _build_docling_converter() -> Any | None:
    try:
        from docling.datamodel.base_models import InputFormat
        from docling.datamodel.pipeline_options import PdfPipelineOptions, TableFormerMode
        from docling.document_converter import DocumentConverter, PdfFormatOption

        opts = PdfPipelineOptions(do_ocr=False, do_table_structure=True)
        opts.table_structure_options.mode = TableFormerMode.ACCURATE
        return DocumentConverter(
            format_options={InputFormat.PDF: PdfFormatOption(pipeline_options=opts)}
        )
    except Exception as exc:
        logger.info("Docling converter unavailable, using PyMuPDF structured extractor: %s", exc)
        return None


_DOCLING_LOCK = threading.Lock()
_DOCLING_CONV: Any = None


def _unload_docling() -> None:
    global _DOCLING_CONV
    with _DOCLING_LOCK:
        _DOCLING_CONV = None


_DOCLING_RELEASER = IdleResourceReleaser(ttl_seconds=60.0, unload_fn=_unload_docling)


def _get_docling_converter() -> Any | None:
    global _DOCLING_CONV
    with _DOCLING_LOCK:
        if _DOCLING_CONV is None:
            _DOCLING_CONV = _build_docling_converter()
        if _DOCLING_CONV is not None:
            _DOCLING_RELEASER.touch()
        return _DOCLING_CONV


def fix_glued_words(text: str) -> str:
    out = _EXTRA_BOILERPLATE_RE.sub("", text or "")
    out = out.replace("■", " ")
    for pat, repl in _GLUED_WORD_REPLACEMENTS:
        def _keep_case(m: re.Match[str], r: str = repl) -> str:
            w = m.group(0)
            return (r[0].upper() + r[1:]) if w and w[0].isupper() else r
        out = pat.sub(_keep_case, out)
    # Fix punctuation missing spaces in English ("study.However" -> "study. However") without breaking URLs/decimals
    out = re.sub(r"([a-z]{3,})([.;:])([A-Z][a-z]{2,})", r"\1\2 \3", out)
    return out


def _norm_rect_dict(rect: pymupdf.Rect, pw: float, ph: float, page_num: int) -> dict[str, Any]:
    pw = max(1.0, float(pw))
    ph = max(1.0, float(ph))
    return {
        "page": page_num,
        "x0": round(max(0.0, min(1.0, rect.x0 / pw)), 4),
        "y0": round(max(0.0, min(1.0, rect.y0 / ph)), 4),
        "x1": round(max(0.0, min(1.0, rect.x1 / pw)), 4),
        "y1": round(max(0.0, min(1.0, rect.y1 / ph)), 4),
    }


def _rows_to_markdown_table(rows: list[list[Any]]) -> str:
    clean_rows: list[list[str]] = []
    for r in rows:
        cells = [re.sub(r"\s+", " ", str(c or "").replace("|", "/")).strip() for c in r]
        if any(cells):
            clean_rows.append(cells)
    if len(clean_rows) < 2:
        return ""
    ncol = max(len(r) for r in clean_rows)
    if ncol < 2:
        return ""
    non_empty = sum(1 for r in clean_rows for c in r if c)
    if non_empty / max(1, len(clean_rows) * ncol) < 0.35:
        return ""
    # Reject false table hits that are actually two-column prose paragraphs
    long_cells = sum(1 for r in clean_rows for c in r if len(c) > 85 or len(c.split()) > 14)
    if long_cells >= max(2, len(clean_rows)):
        return ""
    avg_len = sum(len(c) for r in clean_rows for c in r if c) / max(1, non_empty)
    if avg_len > 75:
        return ""

    padded = [r + [""] * (ncol - len(r)) for r in clean_rows]
    lines = [
        "| " + " | ".join(padded[0]) + " |",
        "| " + " | ".join(["---"] * ncol) + " |",
    ]
    for r in padded[1:]:
        lines.append("| " + " | ".join(r) + " |")
    return "\n".join(lines)


def _extract_page_spans_with_superscripts(page: pymupdf.Page, median_size: float) -> list[dict[str, Any]]:
    """Extract text blocks from PyMuPDF dict, preserving superscript [1,2] markers and bold/heading cues."""
    d = page.get_text("dict") or {}
    pw = float(page.rect.width or 595.0)
    ph = float(page.rect.height or 842.0)
    blocks_out: list[dict[str, Any]] = []

    for blk in d.get("blocks") or []:
        if int(blk.get("type", 0)) != 0:
            continue
        bx0, by0, bx1, by1 = blk.get("bbox") or (0.0, 0.0, 0.0, 0.0)
        rect = pymupdf.Rect(bx0, by0, bx1, by1)
        lines = blk.get("lines") or []
        line_texts: list[str] = []
        max_font = 0.0
        bold_chars = 0
        total_chars = 0

        for ln in lines:
            span_parts: list[str] = []
            for sp in ln.get("spans") or []:
                stxt = str(sp.get("text") or "")
                if not stxt:
                    continue
                sz = float(sp.get("size") or median_size)
                flags = int(sp.get("flags") or 0)
                is_sup = bool(flags & 1)
                clean_s = stxt.strip()
                max_font = max(max_font, sz)
                total_chars += len(clean_s)
                if flags & 16:
                    bold_chars += len(clean_s)
                if is_sup and re.fullmatch(r"[\d,\-\[\]–]+", clean_s) and len(clean_s) <= 8:
                    tag = clean_s if clean_s.startswith("[") else f"[{clean_s}]"
                    span_parts.append(tag)
                else:
                    span_parts.append(stxt)
            joined_ln = "".join(span_parts).strip()
            if joined_ln:
                line_texts.append(joined_ln)

        raw_txt = "\n".join(line_texts).strip()
        if not raw_txt:
            continue

        # Edge running headers / footers / publisher strips
        is_edge = (by1 < ph * 0.085) or (by0 > ph * 0.915)
        if is_edge and (
            (len(raw_txt) <= 110 and (("\n" not in raw_txt) or len(raw_txt) <= 55 or re.match(r"^[-\s\d]+$", raw_txt)))
            or (
                len(raw_txt) <= 340
                and re.search(
                    r"(?:Authorized\s+licensed\s+use|IEEE\s+permission|This\s+article\s+has\s+been\s+accepted|"
                    r"Downloaded\s+from|Terms\s+and\s+Conditions|Digital\s+Object\s+Identifier|online\.ucpress\.edu)",
                    raw_txt,
                    re.I,
                )
            )
        ):
            continue

        is_bold = (bold_chars / max(1, total_chars)) >= 0.65
        is_heading_font = (max_font >= median_size * 1.07) or (is_bold and len(raw_txt) <= 90)
        blocks_out.append(
            {
                "rect": rect,
                "raw_text": raw_txt,
                "is_heading_like": is_heading_font,
                "pw": pw,
                "ph": ph,
            }
        )
    return blocks_out


def _ocr_page_with_rapidocr(page: pymupdf.Page, page_num: int) -> list[dict[str, Any]]:
    ocr = _get_rapidocr()
    if ocr is None:
        return []
    pw = float(page.rect.width or 595.0)
    ph = float(page.rect.height or 842.0)
    dpi = 150
    scale = dpi / 72.0
    pix = page.get_pixmap(matrix=pymupdf.Matrix(scale, scale), alpha=False)
    res, _ = ocr(pix.tobytes("png"))
    if not res:
        return []
    blocks: list[dict[str, Any]] = []
    cur_lines: list[str] = []
    cur_rect: pymupdf.Rect | None = None
    for item in res:
        poly, txt, conf = item[0], str(item[1] or "").strip(), float(item[2] or 0.0)
        if not txt or conf < 0.35:
            continue
        xs = [float(p[0]) / scale for p in poly]
        ys = [float(p[1]) / scale for p in poly]
        r = pymupdf.Rect(min(xs), min(ys), max(xs), max(ys))
        if cur_rect is not None and (r.y0 - cur_rect.y1) > 18:
            blocks.append(
                {
                    "rect": cur_rect,
                    "raw_text": "\n".join(cur_lines),
                    "is_heading_like": len("\n".join(cur_lines)) <= 60,
                    "pw": pw,
                    "ph": ph,
                }
            )
            cur_lines = []
            cur_rect = None
        cur_lines.append(txt)
        cur_rect = pymupdf.Rect(r) if cur_rect is None else cur_rect.include_rect(r)
    if cur_lines and cur_rect is not None:
        blocks.append(
            {
                "rect": cur_rect,
                "raw_text": "\n".join(cur_lines),
                "is_heading_like": len("\n".join(cur_lines)) <= 60,
                "pw": pw,
                "ph": ph,
            }
        )
    return blocks


def _classify_heading(
    line: str,
    is_heading_like: bool,
    *,
    cur_section: str = "Front matter",
) -> tuple[str, float, str] | None:
    s = (line or "").strip()
    m_inline = re.match(r"^(?:Abstract|Plain\s+Language\s+Summary|摘\s*要|内容摘要)\s*(?:[:：\-\—.]\s*|\s*$)", s, re.I)
    if m_inline:
        return "Abstract", 1.5, s[m_inline.end() :].strip()
    m_intro = re.match(r"^(?:1|I)\s*[\n.]?\s*Introduction\b\s*[:：\-\—.]?\s*", s, re.I)
    if m_intro:
        return "Introduction", 1.0, s[m_intro.end() :].strip()
    hit = match_section_prefix(s, allow_long=False)
    if hit is not None:
        return hit
    if is_heading_like and len(s) <= 90:
        for pat, sec, w in _EXTRA_SECTION_RE:
            m = pat.match(s)
            if m:
                return sec, w, s[m.end() :].strip()
        # Any top-level section >= 2 forces exit from Introduction/Front matter
        m_num = re.match(r"^(?:[2-9](?:\.\d+)?|(?:II|III|IV|V|VI)\.|第[二三四五六七]章)\s+(.+)$", s)
        if m_num and cur_section in {"Introduction", "Front matter", "Abstract"}:
            tail = m_num.group(1)
            low = tail.lower()
            if any(k in low for k in ("result", "experim", "valid", "evaluat", "accura", "sensitiv", "comparison", "结果", "实验", "精度")):
                return "Results", 1.0, ""
            if any(k in low for k in ("discuss", "limitation", "讨论")):
                return "Discussion", 1.0, ""
            if any(k in low for k in ("conclu", "summary", "结论", "总结")):
                return "Conclusion", 1.0, ""
            if any(k in low for k in ("method", "model", "data", "observ", "algorithm", "approach", "framework", "theory", "setup", "方法", "模型", "数据", "算法")):
                return "Methods", 1.2, ""
            return "Body", 1.0, ""
    return None


def _is_pure_front_header(text: str) -> bool:
    """Return True if a Front matter block is pure journal/author/email/license metadata rather than research prose."""
    t = (text or "").strip()
    if not t:
        return True
    if re.match(r"^(?:Abstract|Plain\s+Language\s+Summary|摘\s*要)\b", t, re.I):
        return False
    low = t.lower()
    if len(t) < 780 and re.search(
        r"(?:e-?mail|correspondence|corresponding\s+author|received:|accepted:|published:|"
        r"creative\s+commons|cc\s+attribution|licence|license|royalsocietypublishing|"
        r"cite\s+this\s+article|electronic\s+supplementary|1department\s+of|2department\s+of|dipartimento|"
        r"department\s+of|university\s+of|institute\s+of|school\s+of|the\s+cryosphere,\s*\d+|doi:\s*10\.|"
        r"©\s*author|ieee\s+transactions|ieee\s+journal|journal\s+of\s+geophysical|accepted\s+\d{4}|"
        r"edited\s+by:|reviewed\s+by:|keywords?:)",
        low,
    ):
        return True
    return False


def _looks_like_fake_prose_table(md: str) -> bool:
    """Reject Markdown tables whose cells are dominated by multi-clause prose sentences."""
    lines = [ln for ln in (md or "").splitlines() if ln.strip().startswith("|")]
    if len(lines) < 3:
        return True
    cells = []
    for i, ln in enumerate(lines):
        if i == 1 and set(ln.replace("|", "").replace("-", "").replace(":", "").strip()) <= {" "}:
            continue
        parts = [p.strip() for p in ln.strip("|").split("|") if p.strip()]
        cells.extend(parts)
    if not cells:
        return True
    sentence_cells = sum(1 for c in cells if len(c) > 120 or (len(c) > 70 and re.search(r"[.;!?]\s+[A-Z]", c)))
    return sentence_cells >= max(2, len(cells) // 2)


def _find_page_table_caption(
    raw_page_blocks: list[dict[str, Any]],
    table_rect: pymupdf.Rect,
    pg_num: int,
    table_idx: int,
) -> tuple[str, str]:
    """Scan page text blocks for the closest Table I / Table 1 / 表 1 caption."""
    best: tuple[float, str, str] | None = None
    pat = re.compile(r"^((?:Table|TAB(?:LE)?\.?)\s*[IVX\d]+[A-Za-z0-9.\-]*|表\s*\d+(?:[.\-]\d+)?)\s*[:：.\-]?\s*(.*)$", re.I)
    for blk in raw_page_blocks:
        txt = re.sub(r"\s+", " ", (blk.get("raw_text") or "")).strip()
        m = pat.match(txt)
        if not m:
            continue
        r: pymupdf.Rect = blk["rect"]
        dist = min(abs(r.y1 - table_rect.y0), abs(r.y0 - table_rect.y1), abs(r.y0 - table_rect.y0))
        label = re.sub(r"\s+", " ", m.group(1)).strip()
        full_cap = txt[:220]
        if best is None or dist < best[0]:
            best = (dist, label, full_cap)
    if best is not None:
        return best[1], best[2]
    return f"Table (p.{pg_num}.{table_idx})", f"PDF 第 {pg_num} 页提取表格"


def _is_toc_page(blocks: list[dict[str, Any]]) -> bool:
    texts = [b["raw_text"].strip() for b in blocks]
    if any(_FIG_TOC_HEADER_RE.match(t.splitlines()[0].strip()) for t in texts if t):
        toc_lines = sum(1 for t in texts for ln in t.splitlines() if "..." in ln or _FIG_TOC_LINE_RE.match(ln.strip()))
        if toc_lines >= 3:
            return True
    fig_toc_hits = sum(1 for t in texts for ln in t.splitlines() if _FIG_TOC_LINE_RE.match(ln.strip()))
    return fig_toc_hits >= 5


def _patch_thesis_metadata(meta: dict[str, Any], cover_pages_text: str, category: str) -> None:
    """Recover missing author/year on Chinese degree theses from title/cover page."""
    if meta["authors"] == "未知作者":
        m_auth = _THESIS_AUTHOR_RE.search(cover_pages_text)
        if m_auth:
            auth = m_auth.group(1).strip()
            meta["authors"] = auth
            meta["author_short"] = auth
    if meta["year"] is None:
        m_yr = _THESIS_YEAR_RE.search(cover_pages_text)
        if m_yr:
            cand = int(m_yr.group(1))
            if 1990 <= cand <= 2035:
                meta["year"] = cand
                meta["year_label"] = str(cand)
        else:
            m_cn = re.search(r"二[〇零O][一二][〇零一二三四五六七八九]\s*年", cover_pages_text)
            if m_cn:
                digits = "".join(_CN_YEAR_MAP.get(ch, ch) for ch in m_cn.group(0) if ch in _CN_YEAR_MAP)
                if len(digits) == 4 and digits.isdigit():
                    meta["year"] = int(digits)
                    meta["year_label"] = digits
    if category == "学位论文" and not meta.get("category_label"):
        meta["category_label"] = "学位论文"


def _docling_table_extract(pdf_path: Path, doc_id: str) -> dict[int, list[dict[str, Any]]]:
    """Optional Docling TableFormer pass for complex tables; fails gracefully offline or on unsupported layouts."""
    conv = _get_docling_converter()
    if conv is None:
        return {}
    by_page: dict[int, list[dict[str, Any]]] = {}
    try:
        res = conv.convert(str(pdf_path))
        docling_doc = getattr(res, "document", None)
        if docling_doc is None:
            return {}
        pages_meta = getattr(docling_doc, "pages", {}) or {}
        for t_idx, tbl in enumerate(getattr(docling_doc, "tables", []) or []):
            try:
                md = tbl.export_to_markdown(doc=docling_doc)
            except Exception:
                continue
            if not md or md.count("|") < 4:
                continue
            pg_no = 1
            norm_box = {"x0": 0.08, "y0": 0.15, "x1": 0.92, "y1": 0.85}
            prov = getattr(tbl, "prov", None) or []
            if prov:
                p0 = prov[0]
                pg_no = int(getattr(p0, "page_no", 1) or 1)
                bbox = getattr(p0, "bbox", None)
                pinfo = pages_meta.get(pg_no)
                pw = float(getattr(getattr(pinfo, "size", None), "width", 595.0) or 595.0)
                ph = float(getattr(getattr(pinfo, "size", None), "height", 842.0) or 842.0)
                if bbox is not None:
                    # Docling BoundingBox may use BOTTOMLEFT origin
                    try:
                        tl = bbox.to_top_left_origin(page_height=ph)
                        norm_box = {
                            "page": pg_no,
                            "x0": round(max(0.0, min(1.0, tl.l / pw)), 4),
                            "y0": round(max(0.0, min(1.0, tl.t / ph)), 4),
                            "x1": round(max(0.0, min(1.0, tl.r / pw)), 4),
                            "y1": round(max(0.0, min(1.0, tl.b / ph)), 4),
                        }
                    except Exception:
                        pass
            by_page.setdefault(pg_no, []).append(
                {
                    "asset_id": f"{doc_id}_tbl_{pg_no:02d}_{t_idx + 1:02d}",
                    "page_num": pg_no,
                    "markdown": md,
                    "bbox": norm_box,
                }
            )
    except Exception as exc:
        logger.debug("Docling pass skipped for %s: %s", pdf_path.name, exc)
        return {}
    return by_page


def extract_document(
    pdf_path: Path,
    corpus_root: Path,
    *,
    assets_dir: Path | None = None,
    use_docling: bool = False,
    extract_figures: bool = True,
) -> dict[str, Any]:
    """Run multimodal PDF extraction returning paper, parents, chunks, assets, and profile."""
    rel_path = pdf_path.relative_to(corpus_root).as_posix()
    category = pdf_path.parent.name if pdf_path.parent != corpus_root else "其他"
    raw_bytes = pdf_path.read_bytes()
    sha256 = hashlib.sha256(raw_bytes).hexdigest()
    doc_id = f"doc_{sha256[:12]}"

    probe: PdfProbeReport = probe_pdf_health(pdf_path)
    docling_tables = _docling_table_extract(pdf_path, doc_id) if use_docling else {}

    doc = pymupdf.open(str(pdf_path))
    parsed_blocks: list[dict[str, Any]] = []
    table_assets: list[dict[str, Any]] = []
    noise_ratios: list[float] = []
    first_page_text = ""
    cover_pages_text = ""

    try:
        pdf_meta = doc.metadata or {}
        try:
            xmp_xml = doc.get_xml_metadata() or ""
        except Exception:
            xmp_xml = ""
        largest_title = _extract_largest_font_title(doc[0]) if doc.page_count > 0 else ""

        # Compute global median body font size across pages 1..5
        font_sizes: list[float] = []
        for pi in range(min(5, doc.page_count)):
            d0 = doc[pi].get_text("dict") or {}
            for b in d0.get("blocks") or []:
                for ln in b.get("lines") or []:
                    for sp in ln.get("spans") or []:
                        if len(str(sp.get("text") or "").strip()) >= 15:
                            font_sizes.append(float(sp.get("size") or 10.0))
        median_size = sorted(font_sizes)[len(font_sizes) // 2] if font_sizes else 10.0

        cur_section = "Front matter"
        cur_weight = 1.0
        seen_body_section = False

        for pg_idx in range(doc.page_count):
            pg_num = pg_idx + 1
            page = doc[pg_idx]
            pw = float(page.rect.width or 595.0)
            ph = float(page.rect.height or 842.0)

            needs_ocr = (pg_num in probe.scanned_pages) or (pg_num in probe.cmap_corrupted_pages)
            raw_page_blocks = _ocr_page_with_rapidocr(page, pg_num) if needs_ocr else []
            if not raw_page_blocks:
                raw_page_blocks = _extract_page_spans_with_superscripts(page, median_size)

            if _is_toc_page(raw_page_blocks):
                continue

            # Extract structured 2D tables ONLY on pages mentioning a Table / 表 or having horizontal table rules
            page_table_rects: list[pymupdf.Rect] = []
            pg_tables: list[dict[str, Any]] = list(docling_tables.get(pg_num, []))
            page_txt_probe = " ".join(b["raw_text"] for b in raw_page_blocks)
            has_table_cue = bool(re.search(r"(?:\b(?:Table|TAB(?:LE)?\.?)\s*[IVX\d]+|表\s*\d+(?:[.\-]\d+)?)", page_txt_probe))
            if not pg_tables and has_table_cue:
                try:
                    if len(page.get_drawings()) < 450:
                        tf = page.find_tables()
                    else:
                        tf = None
                    for ti, tbl in enumerate(getattr(tf, "tables", []) or []):
                        md = _rows_to_markdown_table(tbl.extract() or [])
                        if not md:
                            continue
                        t_rect = pymupdf.Rect(tbl.bbox)
                        page_table_rects.append(t_rect)
                        nb = _norm_rect_dict(t_rect, pw, ph, pg_num)
                        pg_tables.append(
                            {
                                "asset_id": f"{doc_id}_tbl_{pg_num:02d}_{ti + 1:02d}",
                                "page_num": pg_num,
                                "markdown": md,
                                "bbox": nb,
                            }
                        )
                except Exception:
                    pass
            else:
                for dt in pg_tables:
                    bx = dt["bbox"]
                    page_table_rects.append(
                        pymupdf.Rect(bx["x0"] * pw, bx["y0"] * ph, bx["x1"] * pw, bx["y1"] * ph)
                    )

            for ti, pt in enumerate(pg_tables, start=1):
                if _looks_like_fake_prose_table(pt["markdown"]):
                    continue
                t_bx = pt.get("bbox") or {}
                t_rect_px = pymupdf.Rect(
                    float(t_bx.get("x0", 0.0)) * pw,
                    float(t_bx.get("y0", 0.0)) * ph,
                    float(t_bx.get("x1", 1.0)) * pw,
                    float(t_bx.get("y1", 1.0)) * ph,
                )
                cap_label, cap_text = _find_page_table_caption(raw_page_blocks, t_rect_px, pg_num, ti)
                table_assets.append(
                    {
                        "asset_id": pt["asset_id"],
                        "doc_id": doc_id,
                        "asset_type": "table",
                        "label": cap_label,
                        "caption": cap_text,
                        "page_num": pg_num,
                        "bbox": pt["bbox"],
                        "file_path": "",
                        "markdown_content": pt["markdown"],
                        "vlm_summary": "",
                    }
                )
                tbl_sec = "Body" if (not seen_body_section and pg_num >= 2) or cur_section in {"Front matter", "Introduction"} and pg_num > max(3, int(doc.page_count * 0.30)) else cur_section
                parsed_blocks.append(
                    {
                        "page_num": pg_num,
                        "section": tbl_sec,
                        "weight": 1.0 if cur_weight > 0.0 else cur_weight,
                        "asset_type": "table",
                        "is_caption": True,
                        "text": f"[Table Caption: {cap_text}]\n{pt['markdown']}",
                        "bboxes": [pt["bbox"]],
                    }
                )

            page_kept_texts: list[str] = []
            for blk in raw_page_blocks:
                rect: pymupdf.Rect = blk["rect"]
                # Skip prose blocks physically inside an already-extracted Markdown table
                if any(rect.intersects(tr) and (rect & tr).get_area() >= rect.get_area() * 0.55 for tr in page_table_rects):
                    continue

                cleaned, noise = clean_academic_text(blk["raw_text"])
                if not cleaned:
                    continue
                cleaned = fix_glued_words(cleaned).strip()
                if not cleaned:
                    continue
                if _FIG_TOC_LINE_RE.match(cleaned):
                    continue
                noise_ratios.append(noise)
                page_kept_texts.append(cleaned)

                first_ln = cleaned.splitlines()[0].strip()
                hit = _classify_heading(first_ln, blk["is_heading_like"], cur_section=cur_section)
                if hit is not None:
                    cur_section, cur_weight, rest_h = hit
                    if cur_section in {"Introduction", "Methods", "Results", "Discussion", "Conclusion", "Body"}:
                        seen_body_section = True
                    body_after = (rest_h + "\n" + "\n".join(cleaned.splitlines()[1:])).strip() if rest_h else "\n".join(cleaned.splitlines()[1:]).strip()
                    if not body_after:
                        continue
                    cleaned = body_after
                elif cur_section == "Front matter" and (pg_num >= 3 or (pg_num == 2 and len(cleaned) >= 180 and not _is_pure_front_header(cleaned))):
                    # Rescue papers without explicit 'Introduction' heading (e.g. short Letters / AGU unnumbered openings)
                    cur_section = "Introduction" if pg_num <= 2 else "Body"
                    cur_weight = 1.0
                    seen_body_section = True
                elif cur_section == "Abstract" and (pg_num >= 4 or (detect_language(cleaned) == "en" and pg_num >= 2 and len(cleaned) > 350)):
                    cur_section = "Introduction"
                    cur_weight = 1.0
                    seen_body_section = True
                elif cur_section == "Introduction" and pg_num > max(3, int(doc.page_count * 0.30)):
                    cur_section = "Body"
                    cur_weight = 1.0

                # Heuristic catch for unheaded References on last 35% pages
                if pg_num >= max(2, int(doc.page_count * 0.65)) and cur_section != "References":
                    year_hits = len(re.findall(r"\b(?:19|20)\d{2}\b", cleaned))
                    doi_hits = len(re.findall(r"10\.\d{4,9}/", cleaned))
                    if (year_hits >= 4 and ("," in cleaned or "(" in cleaned)) or doi_hits >= 2:
                        if cur_section in {"Body", "Conclusion", "Discussion", "Results"} and re.search(r"^\s*(?:\[\d+\]|\d+\.|[A-Z][a-z]+,\s*[A-Z]\.)", cleaned):
                            cur_section, cur_weight = "References", 0.0

                eff_weight = 0.0 if (cur_section == "Front matter" and pg_num <= 2 and _is_pure_front_header(cleaned)) else cur_weight
                is_cap = bool(re.match(r"^\s*(?:fig(?:ure)?\.?\s*\d+|table\.?\s*\d+|图\s*\d+|表\s*\d+)", cleaned, re.I))
                parsed_blocks.append(
                    {
                        "page_num": pg_num,
                        "section": cur_section,
                        "weight": eff_weight,
                        "asset_type": "text",
                        "is_caption": is_cap,
                        "text": cleaned,
                        "bboxes": [_norm_rect_dict(rect, pw, ph, pg_num)],
                    }
                )

            if pg_idx == 0:
                first_page_text = "\n\n".join(page_kept_texts)
            if pg_idx < 3:
                cover_pages_text += "\n" + "\n".join(page_kept_texts)
    finally:
        doc.close()

    sample_text = "\n".join(b["text"] for b in parsed_blocks[:12])
    doc_lang = detect_language(sample_text)
    meta = parse_paper_metadata(
        pdf_path,
        category,
        first_page_text,
        pdf_meta=pdf_meta,
        xmp_xml=xmp_xml,
        largest_title=largest_title,
    )
    if category == "学位论文" or doc_lang == "zh":
        _patch_thesis_metadata(meta, cover_pages_text, category)

    parents, chunks, refs_cutoff_page = build_parent_child_chunks(doc_id, parsed_blocks, doc_lang=doc_lang)
    refs_text = "\n".join(c["text"] for c in chunks if c["section"] == "References")
    refs_parsed = parse_references(refs_text)

    figure_assets: list[dict[str, Any]] = []
    if extract_figures and assets_dir is not None:
        try:
            figure_assets = extract_figures_from_pdf(pdf_path, doc_id, assets_dir)
        except Exception as exc:
            logger.warning("Figure extraction warning for %s: %s", pdf_path.name, exc)

    all_assets = figure_assets + table_assets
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
        "page_count": probe.page_count,
        "refs_count": len(refs_parsed),
        "refs_truncated": refs_cutoff_page is not None,
        "refs_cutoff_page": refs_cutoff_page,
        "ocr_noise_ratio": max(avg_noise, probe.cmap_suspect_score),
        "parser_version": "v3_docling_hybrid" if use_docling and docling_tables else "v3_pymupdf_rapidocr",
        "file_size_bytes": len(raw_bytes),
        "sha256": sha256,
        "created_at": utc_now_iso(),
    }
    assign_disambiguated_short_labels([paper])
    profile = compile_paper_profile_offline(paper, chunks)

    return {
        "paper": paper,
        "parents": parents,
        "chunks": chunks,
        "assets": all_assets,
        "profile": profile,
        "refs_text": refs_text,
        "probe": probe,
    }
