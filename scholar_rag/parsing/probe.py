"""Fast PyMuPDF document health probe: detects scanned pages, broken Cmap glyphs, and OCR noise."""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path

import pymupdf

_PUA_RE = re.compile(r"[\uE000-\uF8FF\U000F0000-\U000FFFFD\U00100000-\U0010FFFD\ufffd]")
_GID_RE = re.compile(r"/gid\d{4,6}")
_GARBLED_RUN_RE = re.compile(r"[■]\S{1,12}|\d+\^\d{3,}|[■□▪▫]{2,}")


@dataclass
class PdfProbeReport:
    pdf_path: Path
    page_count: int
    scanned_pages: list[int] = field(default_factory=list)
    cmap_corrupted_pages: list[int] = field(default_factory=list)
    cmap_suspect_score: float = 0.0
    total_images: int = 0
    page_sizes: list[tuple[float, float]] = field(default_factory=list)


def page_ocr_corruption_score(text: str) -> tuple[float, int]:
    """Measure ratio and hit count of replacement chars, /gid leaks, ■ glyphs, and garbled OCR runs."""
    raw = text or ""
    non_ws = re.sub(r"\s+", "", raw)
    if len(non_ws) < 20:
        return 0.0, 0
    gid = len(_GID_RE.findall(raw))
    garbled = len(_GARBLED_RUN_RE.findall(raw))
    repl_chars = raw.count("\ufffd") + raw.count("■")
    raw_hits = gid + garbled + repl_chars
    weighted = gid * 5 + garbled * 4 + repl_chars * 3
    return round(min(1.0, weighted / max(1, len(non_ws))), 4), raw_hits


def probe_pdf_health(pdf_path: Path) -> PdfProbeReport:
    """Scan all pages in <100ms to determine which pages need RapidOCR repair or image extraction."""
    doc = pymupdf.open(str(pdf_path))
    scanned: list[int] = []
    corrupted: list[int] = []
    total_images = 0
    sizes: list[tuple[float, float]] = []
    scores: list[float] = []
    try:
        page_count = doc.page_count
        for i in range(page_count):
            page = doc[i]
            sizes.append((float(page.rect.width or 595.0), float(page.rect.height or 842.0)))
            txt = unicodedata.normalize("NFKC", page.get_text("text") or "").strip()
            imgs = page.get_images(full=False)
            total_images += len(imgs)
            non_ws_len = len(re.sub(r"\s+", "", txt))
            if non_ws_len < 45 and len(imgs) >= 1:
                scanned.append(i + 1)
                scores.append(0.5)
                continue
            sc, hits = page_ocr_corruption_score(txt)
            scores.append(sc)
            if hits >= 2 and sc >= 0.004:
                corrupted.append(i + 1)
    finally:
        doc.close()

    avg_score = round(sum(scores) / max(1, len(scores)), 4)
    return PdfProbeReport(
        pdf_path=pdf_path,
        page_count=page_count,
        scanned_pages=scanned,
        cmap_corrupted_pages=corrupted,
        cmap_suspect_score=avg_score,
        total_images=total_images,
        page_sizes=sizes,
    )
