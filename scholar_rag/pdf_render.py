"""Server-side single-page PDF PNG rendering with PyMuPDF text search highlighting and LRU cache."""

from __future__ import annotations

import io
import re
import threading
from collections import OrderedDict
from pathlib import Path

import pymupdf
from PIL import Image, ImageDraw


class PdfPageRenderer:
    """Renders exact physical PDF pages to PNG with translucent amber highlight boxes."""

    def __init__(
        self,
        corpus_dir: Path,
        *,
        extra_roots: list[Path] | None = None,
        max_cache_entries: int = 96,
    ) -> None:
        self.corpus_dir = Path(corpus_dir)
        self.extra_roots = [Path(p) for p in (extra_roots or [])]
        self.max_cache_entries = max_cache_entries
        self._cache: OrderedDict[tuple[str, int, str], bytes] = OrderedDict()
        self._lock = threading.Lock()

    def _resolve_pdf_path(self, rel_path: str) -> Path:
        for root in [self.corpus_dir, *self.extra_roots]:
            root_res = root.resolve()
            cand = (root_res / rel_path).resolve()
            if cand.is_relative_to(root_res) and cand.exists() and cand.is_file():
                return cand
        raise FileNotFoundError(f"PDF not found: {rel_path}")

    def _build_probe_candidates(self, highlight: str) -> list[str]:
        clean = re.sub(r"\s+", " ", highlight or "").strip()
        if not clean:
            return []
        candidates = [clean]
        words = clean.split(" ")
        if len(words) > 6:
            candidates.append(" ".join(words[:6]))
        if len(words) > 4:
            candidates.append(" ".join(words[:4]))
        # Chinese or no-space substring fallback
        if len(clean) > 12:
            candidates.append(clean[:12])
        return list(dict.fromkeys(c for c in candidates if len(c) >= 4))

    def render_page_png(
        self,
        *,
        rel_path: str,
        page_num: int,
        highlight: str = "",
        dpi: int = 150,
    ) -> bytes:
        cache_key = (rel_path, page_num, highlight[:80])
        with self._lock:
            if cache_key in self._cache:
                self._cache.move_to_end(cache_key)
                return self._cache[cache_key]

        pdf_path = self._resolve_pdf_path(rel_path)

        doc = pymupdf.open(str(pdf_path))
        try:
            if page_num < 1 or page_num > doc.page_count:
                raise ValueError(f"Page {page_num} out of bounds (1..{doc.page_count})")
            page = doc[page_num - 1]
            scale = dpi / 72.0
            mat = pymupdf.Matrix(scale, scale)
            pix = page.get_pixmap(matrix=mat, alpha=False)
            img = Image.frombytes("RGB", [pix.width, pix.height], pix.samples).convert("RGBA")

            rects: list[pymupdf.Rect] = []
            for probe in self._build_probe_candidates(highlight):
                found = page.search_for(probe)
                if found:
                    rects = found
                    break

            if rects:
                overlay = Image.new("RGBA", img.size, (0, 0, 0, 0))
                draw = ImageDraw.Draw(overlay)
                for r in rects:
                    x0 = max(0, int(r.x0 * scale) - 3)
                    y0 = max(0, int(r.y0 * scale) - 2)
                    x1 = min(img.width, int(r.x1 * scale) + 3)
                    y1 = min(img.height, int(r.y1 * scale) + 2)
                    draw.rectangle(
                        [x0, y0, x1, y1],
                        fill=(251, 191, 36, 95),
                        outline=(217, 119, 6, 200),
                        width=2,
                    )
                img = Image.alpha_composite(img, overlay)

            out_buf = io.BytesIO()
            img.convert("RGB").save(out_buf, format="PNG", optimize=True)
            png_bytes = out_buf.getvalue()
        finally:
            doc.close()

        with self._lock:
            self._cache[cache_key] = png_bytes
            if len(self._cache) > self.max_cache_entries:
                self._cache.popitem(last=False)
        return png_bytes

    def _build_multi_probes(self, text: str) -> list[str]:
        clean = re.sub(r"\s+", " ", (text or "").replace("\u00ad", "")).strip()
        if len(clean) < 4:
            return []
        # Split on both EN & ZH punctuation so halfwidth-vs-fullwidth mismatches never break search_for()
        clauses = [
            c.strip()
            for c in re.split(r"[,，。！？；;\.\!\?\(\)（）\[\]]+\s*", clean)
            if len(c.strip()) >= 6
        ]
        probes: list[str] = []
        source_parts = clauses[:8] if clauses else [clean]
        for part in source_parts:
            words = part.split(" ")
            if len(words) >= 6:
                probes.append(" ".join(words[:8]))
                if len(words) >= 16:
                    probes.append(" ".join(words[8:16]))
            elif len(part) >= 8:
                # For Chinese clauses with mixed ASCII tokens, prefer pure contiguous chunks
                probes.append(part[:12])
                if len(part) >= 22:
                    probes.append(part[10:22])
            else:
                probes.append(part)
        if not probes:
            probes = self._build_probe_candidates(clean)
        return list(dict.fromkeys(p.strip() for p in probes if len(p.strip()) >= 5))[:12]

    def find_highlight_boxes(
        self,
        *,
        rel_path: str,
        page_num: int,
        text: str,
    ) -> list[dict[str, float]]:
        """Locate cited passage lines on a physical PDF page and return normalized [0..1] rects."""
        probes = self._build_multi_probes(text)
        if not probes:
            return []
        pdf_path = self._resolve_pdf_path(rel_path)
        doc = pymupdf.open(str(pdf_path))
        try:
            if page_num < 1 or page_num > doc.page_count:
                return []
            page = doc[page_num - 1]
            w = float(page.rect.width or 1.0)
            h = float(page.rect.height or 1.0)
            seen: list[pymupdf.Rect] = []
            for probe in probes:
                found = page.search_for(probe)
                if not found and len(probe) > 10:
                    short_probe = " ".join(probe.split(" ")[:5]) if " " in probe else probe[:10]
                    if len(short_probe) >= 6:
                        found = page.search_for(short_probe)
                for r in found:
                    if not any(abs(r.y0 - s.y0) < 3.0 and abs(r.x0 - s.x0) < 6.0 for s in seen):
                        seen.append(r)
                    if len(seen) >= 40:
                        break
                if len(seen) >= 40:
                    break

            # Fallback sliding-window search for noisy CJK OCR or cross-line English spans
            if not seen:
                clean_full = re.sub(r"\s+", " ", (text or "").replace("\u00ad", "")).strip()
                fallback_probes: list[str] = []
                for zh_run in re.findall(r"[\u4e00-\u9fff]{6,}", clean_full):
                    for pos in range(0, max(1, len(zh_run) - 6), 4):
                        win = zh_run[pos : pos + 7]
                        if len(win) >= 6:
                            fallback_probes.append(win)
                        if len(fallback_probes) >= 12:
                            break
                    if len(fallback_probes) >= 12:
                        break
                if len(fallback_probes) < 12:
                    words = clean_full.split(" ")
                    for start in range(0, max(0, len(words) - 3), 5):
                        win = " ".join(words[start : start + 4]).strip()
                        if len(win) >= 12:
                            fallback_probes.append(win)
                        if len(fallback_probes) >= 16:
                            break
                for probe in fallback_probes:
                    for r in page.search_for(probe):
                        if not any(abs(r.y0 - s.y0) < 3.0 and abs(r.x0 - s.x0) < 6.0 for s in seen):
                            seen.append(r)
                        if len(seen) >= 24:
                            break
                    if len(seen) >= 24:
                        break

            # Exclude running header/footer rects if body rects are also present
            body_rects = [r for r in seen if (0.075 * h) <= float(r.y0) <= (0.925 * h)]
            if body_rects:
                seen = body_rects

            seen.sort(key=lambda r: (round(float(r.y0), 1), float(r.x0)))
            return [
                {
                    "x0": round(max(0.0, min(1.0, float(r.x0) / w)), 4),
                    "y0": round(max(0.0, min(1.0, float(r.y0) / h)), 4),
                    "x1": round(max(0.0, min(1.0, float(r.x1) / w)), 4),
                    "y1": round(max(0.0, min(1.0, float(r.y1) / h)), 4),
                }
                for r in seen
            ]
        finally:
            doc.close()
