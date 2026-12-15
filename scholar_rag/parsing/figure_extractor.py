"""Caption-driven 300 DPI PDF figure cropper & table asset recorder."""

from __future__ import annotations

import hashlib
import re
from pathlib import Path
from typing import Any

import pymupdf

_FIG_CAPTION_RE = re.compile(
    r"^\s*(?:Fig(?:ure)?\.?\s*\d+(?:\.\d+)*|图\s*\d+(?:[.\-]\d+)*)\b",
    re.IGNORECASE,
)


def _norm_rect(rect: pymupdf.Rect, w: float, h: float) -> dict[str, float]:
    w = max(1.0, float(w))
    h = max(1.0, float(h))
    return {
        "x0": round(max(0.0, min(1.0, rect.x0 / w)), 4),
        "y0": round(max(0.0, min(1.0, rect.y0 / h)), 4),
        "x1": round(max(0.0, min(1.0, rect.x1 / w)), 4),
        "y1": round(max(0.0, min(1.0, rect.y1 / h)), 4),
    }


def extract_figures_from_pdf(
    pdf_path: Path,
    doc_id: str,
    assets_dir: Path,
    *,
    dpi: int = 300,
    max_per_doc: int = 24,
) -> list[dict[str, Any]]:
    """Crop caption-anchored figures (images + vector drawings) at 300 DPI into assets_dir/doc_id/."""
    out_assets: list[dict[str, Any]] = []
    doc_assets_dir = Path(assets_dir) / doc_id
    doc = pymupdf.open(str(pdf_path))
    seq = 0
    try:
        for pg_idx in range(doc.page_count):
            if len(out_assets) >= max_per_doc:
                break
            page = doc[pg_idx]
            pw = float(page.rect.width or 595.0)
            ph = float(page.rect.height or 842.0)

            blocks = page.get_text("blocks") or []
            caption_blocks: list[tuple[pymupdf.Rect, str]] = []
            for b in blocks:
                if len(b) < 7 or int(b[6]) != 0:
                    continue
                btxt = re.sub(r"\s+", " ", str(b[4] or "")).strip()
                if not btxt or len(btxt) > 900:
                    continue
                if "...." in btxt:
                    continue
                if _FIG_CAPTION_RE.match(btxt):
                    caption_blocks.append((pymupdf.Rect(b[0], b[1], b[2], b[3]), btxt))

            if not caption_blocks:
                continue

            # Gather visual bounding boxes on page (raster images + sizeable vector drawing rects)
            visual_rects: list[pymupdf.Rect] = []
            try:
                for info in page.get_image_info(xrefs=False):
                    bbox = info.get("bbox")
                    if bbox:
                        r = pymupdf.Rect(bbox)
                        if r.width >= 36 and r.height >= 36 and r.get_area() < pw * ph * 0.92:
                            visual_rects.append(r)
            except Exception:
                pass
            try:
                for dr in page.get_drawings():
                    r = dr.get("rect")
                    if r and r.width >= 48 and r.height >= 32 and r.get_area() < pw * ph * 0.85:
                        visual_rects.append(pymupdf.Rect(r))
            except Exception:
                pass

            caption_blocks.sort(key=lambda item: (item[0].y0, item[0].x0))
            for c_idx, (c_rect, c_text) in enumerate(caption_blocks):
                if len(out_assets) >= max_per_doc:
                    break
                # Define search band directly above caption (or whole column above previous caption)
                prev_cap_bottom = (
                    max((r.y1 for r, _ in caption_blocks[:c_idx] if abs(r.x0 - c_rect.x0) < pw * 0.45), default=ph * 0.05)
                )
                band_x0 = max(0.0, c_rect.x0 - pw * 0.12)
                band_x1 = min(pw, c_rect.x1 + pw * 0.12)
                if c_rect.width < pw * 0.5 and (band_x1 - band_x0) < pw * 0.42:
                    band_x1 = min(pw, band_x0 + pw * 0.45)

                hits = [
                    vr
                    for vr in visual_rects
                    if vr.y1 <= c_rect.y0 + 18
                    and vr.y0 >= max(0.0, prev_cap_bottom - 10)
                    and vr.x1 >= band_x0
                    and vr.x0 <= band_x1
                ]
                if not hits:
                    # Try full width above caption if figure spans both columns
                    hits = [
                        vr
                        for vr in visual_rects
                        if vr.y1 <= c_rect.y0 + 18 and vr.y0 >= max(0.0, prev_cap_bottom - 10)
                    ]
                if not hits:
                    continue

                union = pymupdf.Rect(hits[0])
                for vr in hits[1:]:
                    union.include_rect(vr)
                if union.width < 50 or union.height < 40:
                    continue

                crop = pymupdf.Rect(
                    max(0.0, union.x0 - 8),
                    max(0.0, union.y0 - 8),
                    min(pw, union.x1 + 8),
                    min(ph, max(union.y1 + 6, c_rect.y1 + 4)),
                )
                if crop.height < 55 or crop.width < 60:
                    continue

                seq += 1
                m_lbl = _FIG_CAPTION_RE.match(c_text)
                lbl = m_lbl.group(0).strip() if m_lbl else f"Fig. {seq}"
                asset_id = f"{doc_id}_fig_{seq:02d}"
                doc_assets_dir.mkdir(parents=True, exist_ok=True)
                out_png = doc_assets_dir / f"fig_{seq:02d}_p{pg_idx + 1}.png"
                mat = pymupdf.Matrix(dpi / 72.0, dpi / 72.0)
                pix = page.get_pixmap(matrix=mat, clip=crop, alpha=False)
                pix.save(str(out_png))

                out_assets.append(
                    {
                        "asset_id": asset_id,
                        "doc_id": doc_id,
                        "asset_type": "figure",
                        "label": lbl,
                        "caption": c_text[:700],
                        "page_num": pg_idx + 1,
                        "bbox": _norm_rect(crop, pw, ph),
                        "file_path": str(out_png),
                        "markdown_content": "",
                        "vlm_summary": "",
                    }
                )
    finally:
        doc.close()
    return out_assets
