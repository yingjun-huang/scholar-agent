"""Parent-Child academic chunker with header-repeated Markdown table splitting and formula-$ safety."""

from __future__ import annotations

import json
import re
from typing import Any

from scholar_rag.cleaning import clean_inline, detect_language, make_highlight_probe

_SENT_BOUND_RE = re.compile(r"(?<=[。！？.!?])\s+")


def split_markdown_table_safe(table_md: str, *, max_chars: int = 920) -> list[str]:
    """Split large Markdown tables strictly at row boundaries while repeating header + separator."""
    lines = [ln.rstrip() for ln in (table_md or "").splitlines() if ln.strip()]
    if len(lines) < 3 or sum(len(x) for x in lines) <= max_chars:
        return [table_md.strip()] if table_md.strip() else []

    sep_idx = -1
    for i, ln in enumerate(lines[:5]):
        if "|" in ln and set(ln.replace("|", "").replace(":", "").replace("-", "").strip()) <= {" "}:
            sep_idx = i
            break
    if sep_idx <= 0:
        # Not a standard GFM table: split line-by-line cleanly
        out: list[str] = []
        buf: list[str] = []
        cur_len = 0
        for ln in lines:
            if buf and cur_len + len(ln) > max_chars:
                out.append("\n".join(buf))
                buf, cur_len = [], 0
            buf.append(ln)
            cur_len += len(ln) + 1
        if buf:
            out.append("\n".join(buf))
        return out

    header_block = lines[: sep_idx + 1]
    header_len = sum(len(x) + 1 for x in header_block)
    body_rows = lines[sep_idx + 1 :]
    if not body_rows:
        return ["\n".join(header_block)]

    pieces: list[str] = []
    cur_rows: list[str] = []
    cur_len = header_len
    for row in body_rows:
        if cur_rows and cur_len + len(row) + 1 > max_chars:
            pieces.append("\n".join(header_block + cur_rows))
            cur_rows = []
            cur_len = header_len
        cur_rows.append(row)
        cur_len += len(row) + 1
    if cur_rows:
        pieces.append("\n".join(header_block + cur_rows))
    return pieces


def _has_unclosed_math(text: str) -> bool:
    """Return True if text currently leaves $$ or inline $ delimiters unbalanced."""
    if text.count("$$") % 2 == 1:
        return True
    stripped = text.replace("$$", "")
    # Ignore escaped \$
    stripped = re.sub(r"\\\$", "", stripped)
    return stripped.count("$") % 2 == 1


def _split_prose_with_overlap(text: str, *, max_chars: int, overlap: int) -> list[str]:
    clean = clean_inline(text)
    if len(clean) <= max_chars:
        return [clean] if clean else []

    sents = [s.strip() for s in _SENT_BOUND_RE.split(clean) if s.strip()]
    if len(sents) <= 1:
        # Hard word/char split with formula guard
        out: list[str] = []
        pos = 0
        n = len(clean)
        while pos < n:
            end = min(n, pos + max_chars)
            if end < n:
                sp = clean.rfind(" ", pos + int(max_chars * 0.55), end)
                if sp > pos:
                    end = sp
                cand = clean[pos:end].strip()
                while end < n and _has_unclosed_math(cand) and (end - pos) < int(max_chars * 1.35):
                    nxt_sp = clean.find(" ", end + 1)
                    end = nxt_sp if nxt_sp != -1 else n
                    cand = clean[pos:end].strip()
            piece = clean[pos:end].strip()
            if piece:
                out.append(piece)
            if end >= n:
                break
            pos = max(pos + 1, end - overlap)
        return out

    chunks: list[str] = []
    cur: list[str] = []
    cur_len = 0
    for sent in sents:
        if len(sent) > max_chars:
            if cur:
                chunks.append(" ".join(cur).strip())
                cur, cur_len = [], 0
            chunks.extend(_split_prose_with_overlap(sent, max_chars=max_chars, overlap=overlap))
            continue
        if cur and (cur_len + 1 + len(sent) > max_chars) and not _has_unclosed_math(" ".join(cur)):
            chunks.append(" ".join(cur).strip())
            # Sentence overlap
            tail = cur[-1] if overlap > 0 and len(cur[-1]) <= max(160, overlap * 2) else ""
            cur = [tail] if tail else []
            cur_len = len(tail)
        cur.append(sent)
        cur_len += (1 if cur_len else 0) + len(sent)
    if cur:
        chunks.append(" ".join(cur).strip())
    return chunks


def _merge_bboxes(blocks: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Merge per-block bboxes on the same page into coarse highlight rectangles."""
    by_page: dict[int, list[dict[str, float]]] = {}
    for b in blocks:
        for bx in b.get("bboxes") or []:
            pg = int(bx.get("page") or b.get("page_num") or 1)
            by_page.setdefault(pg, []).append(
                {
                    "page": pg,
                    "x0": float(bx["x0"]),
                    "y0": float(bx["y0"]),
                    "x1": float(bx["x1"]),
                    "y1": float(bx["y1"]),
                }
            )
    merged: list[dict[str, Any]] = []
    for pg in sorted(by_page):
        boxes = by_page[pg]
        for bx in boxes[:6]:
            merged.append(
                {
                    "page": pg,
                    "x0": round(bx["x0"], 4),
                    "y0": round(bx["y0"], 4),
                    "x1": round(bx["x1"], 4),
                    "y1": round(bx["y1"], 4),
                }
            )
    return merged


def build_parent_child_chunks(
    doc_id: str,
    blocks: list[dict[str, Any]],
    *,
    doc_lang: str,
    _rescuing: bool = False,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], int | None]:
    """Assemble Parent sections (1200-2000 chars) and Child chunks (320-620 chars + table-safe)."""
    if not blocks:
        return [], [], None

    refs_cutoff_page: int | None = None
    for b in blocks:
        if b.get("section") == "References":
            refs_cutoff_page = min(refs_cutoff_page, int(b["page_num"])) if refs_cutoff_page else int(b["page_num"])

    # Group contiguous blocks sharing (section, weight, asset_type=='table' isolation) into Parent buckets
    parents: list[dict[str, Any]] = []
    children: list[dict[str, Any]] = []

    parent_buf: list[dict[str, Any]] = []
    parent_chars = 0
    parent_max = 1400 if doc_lang == "zh" else 1850
    parent_seq = 0
    child_seq = 0

    def _flush_parent() -> None:
        nonlocal parent_buf, parent_chars, parent_seq, child_seq
        if not parent_buf:
            return
        sec = str(parent_buf[0].get("section") or "Body")
        w = float(parent_buf[0].get("weight", 1.0))
        pgs = [int(b.get("page_num") or 1) for b in parent_buf]
        pg_s, pg_e = min(pgs), max(pgs)
        p_text = "\n\n".join(str(b.get("text") or "").strip() for b in parent_buf if str(b.get("text") or "").strip())
        if len(p_text) < 30:
            parent_buf, parent_chars = [], 0
            return

        if sec == "References" or w <= 0.0:
            if sec == "References":
                # Store non-indexed Reference chunks cleanly
                ref_pieces = _split_prose_with_overlap(p_text, max_chars=1100, overlap=0)
                for rp in ref_pieces:
                    children.append(
                        {
                            "chunk_id": f"{doc_id}_p{pg_s:03d}_{child_seq:04d}",
                            "parent_id": "",
                            "page_num": pg_s,
                            "page_start": pg_s,
                            "page_end": pg_e,
                            "para_start": child_seq + 1,
                            "para_end": child_seq + 1,
                            "chunk_index": child_seq,
                            "language": detect_language(rp),
                            "section": "References",
                            "section_hint": "References",
                            "asset_type": "text",
                            "weight": 0.0,
                            "is_caption_or_table": False,
                            "text": rp,
                            "highlight_probe": "",
                            "bboxes": [],
                        }
                    )
                    child_seq += 1
            parent_buf, parent_chars = [], 0
            return

        parent_id = f"{doc_id}_par_{parent_seq:03d}"
        parent_seq += 1
        p_bboxes = _merge_bboxes(parent_buf)
        parents.append(
            {
                "parent_id": parent_id,
                "doc_id": doc_id,
                "section": sec,
                "page_start": pg_s,
                "page_end": pg_e,
                "asset_type": "table" if any(b.get("asset_type") == "table" for b in parent_buf) else "text",
                "text": p_text[:2400],
                "bboxes_json": json.dumps(p_bboxes, ensure_ascii=False),
            }
        )

        # Build children inside this parent: preserve tables intact/header-repeated; merge small prose fragments
        prose_acc: list[dict[str, Any]] = []
        prose_len = 0
        c_max = 360 if doc_lang == "zh" else 620
        c_overlap = 50 if doc_lang == "zh" else 80

        def _emit_child(txt: str, src_blocks: list[dict[str, Any]], *, asset_type: str = "text", is_cap_tbl: bool = False) -> None:
            nonlocal child_seq
            clean_t = txt.strip()
            if len(clean_t) < 40:
                return
            b_pgs = [int(sb.get("page_num") or pg_s) for sb in src_blocks]
            c_bboxes = _merge_bboxes(src_blocks)
            children.append(
                {
                    "chunk_id": f"{doc_id}_p{min(b_pgs):03d}_{child_seq:04d}",
                    "parent_id": parent_id,
                    "page_num": min(b_pgs),
                    "page_start": min(b_pgs),
                    "page_end": max(b_pgs),
                    "para_start": child_seq + 1,
                    "para_end": child_seq + 1,
                    "chunk_index": child_seq,
                    "language": detect_language(clean_t),
                    "section": sec,
                    "section_hint": sec,
                    "asset_type": asset_type,
                    "weight": w,
                    "is_caption_or_table": is_cap_tbl,
                    "text": clean_t,
                    "highlight_probe": make_highlight_probe(clean_t),
                    "bboxes": c_bboxes,
                }
            )
            child_seq += 1

        def _flush_prose_acc() -> None:
            nonlocal prose_acc, prose_len
            if not prose_acc:
                return
            joined = " ".join(str(b.get("text") or "").strip() for b in prose_acc)
            if len(clean_inline(joined)) < 40:
                prose_acc, prose_len = [], 0
                return
            if len(joined) > c_max:
                pieces = _split_prose_with_overlap(joined, max_chars=c_max, overlap=c_overlap)
                # Merge trailing runt <80 chars back into previous piece
                if len(pieces) >= 2 and len(pieces[-1]) < 80:
                    pieces[-2] = f"{pieces[-2]} {pieces[-1]}".strip()
                    pieces.pop()
                for pc in pieces:
                    _emit_child(pc, prose_acc, asset_type="text", is_cap_tbl=any(b.get("is_caption") for b in prose_acc))
            else:
                _emit_child(joined, prose_acc, asset_type="text", is_cap_tbl=any(b.get("is_caption") for b in prose_acc))
            prose_acc, prose_len = [], 0

        for b in parent_buf:
            btxt = str(b.get("text") or "").strip()
            if not btxt:
                continue
            if b.get("asset_type") == "table":
                _flush_prose_acc()
                for t_piece in split_markdown_table_safe(btxt, max_chars=920):
                    _emit_child(t_piece, [b], asset_type="table", is_cap_tbl=True)
                continue
            b_lim = 360 if detect_language(btxt) == "zh" else 620
            if prose_acc and (prose_len + 1 + len(btxt) > b_lim) and prose_len >= 120:
                _flush_prose_acc()
            prose_acc.append(b)
            prose_len += (1 if prose_len else 0) + len(btxt)
        _flush_prose_acc()

        # Fold last tiny <80-char child into sibling within same parent if possible
        if len(children) >= 2 and children[-1]["parent_id"] == parent_id and len(children[-1]["text"]) < 80 and children[-2]["parent_id"] == parent_id:
            if children[-1]["asset_type"] == "text" and children[-2]["asset_type"] == "text":
                children[-2]["text"] = f"{children[-2]['text']} {children[-1]['text']}".strip()
                children[-2]["page_end"] = max(children[-2]["page_end"], children[-1]["page_end"])
                children[-2]["bboxes"] = (children[-2]["bboxes"] + children[-1]["bboxes"])[:8]
                children.pop()
                child_seq -= 1

        parent_buf, parent_chars = [], 0

    for b in blocks:
        bsec = str(b.get("section") or "Body")
        bw = float(b.get("weight", 1.0))
        btxt = str(b.get("text") or "").strip()
        if not btxt:
            continue
        if parent_buf:
            prev_sec = str(parent_buf[0].get("section") or "Body")
            prev_w = float(parent_buf[0].get("weight", 1.0))
            if bsec != prev_sec or (bw == 0.0) != (prev_w == 0.0) or (parent_chars + len(btxt) > parent_max and parent_chars >= 650):
                _flush_parent()
        parent_buf.append(b)
        parent_chars += len(btxt) + 2
    _flush_parent()

    # Rescue fallback if 0 searchable chunks (guarded against infinite recursion on empty/short blocks)
    if not _rescuing and not any(float(c.get("weight", 0.0)) > 0.0 for c in children):
        has_valid_block = False
        for b in blocks:
            b["weight"] = 1.0
            if b.get("section") == "References":
                b["section"] = "Body"
            if len(str(b.get("text") or "").strip()) >= 30:
                has_valid_block = True
        if has_valid_block:
            return build_parent_child_chunks(doc_id, blocks, doc_lang=doc_lang, _rescuing=True)

    return parents, children, refs_cutoff_page
