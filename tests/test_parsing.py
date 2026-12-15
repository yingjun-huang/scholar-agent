"""Tests for ScholarAgent multimodal parsing: Probe, Table Header Repeat, Formula Safety, Glued Words, Parent-Child & Assets."""

from __future__ import annotations

from pathlib import Path

import pymupdf

from scholar_rag.parsing.chunker import _has_unclosed_math, build_parent_child_chunks, split_markdown_table_safe
from scholar_rag.parsing.docling_parser import extract_document, fix_glued_words
from scholar_rag.parsing.probe import page_ocr_corruption_score, probe_pdf_health


def test_split_markdown_table_safe_repeats_headers():
    md = (
        "| Model | Sensor | mIoU (%) | F1 (%) |\n"
        "| --- | --- | --- | --- |\n"
        + "\n".join(
            f"| Method-{i} | Sentinel-1 SAR IW 10m | {80 + i * 0.5:.2f} | {85 + i * 0.4:.2f} |"
            for i in range(25)
        )
    )
    pieces = split_markdown_table_safe(md, max_chars=420)
    assert len(pieces) >= 2
    for piece in pieces:
        lines = piece.splitlines()
        assert lines[0].startswith("| Model | Sensor |")
        assert lines[1].startswith("| --- |")
        # No broken row inside a piece
        for ln in lines[2:]:
            assert ln.startswith("| Method-") and ln.endswith("|")


def test_formula_balance_and_glued_word_repair():
    assert _has_unclosed_math("Power law $P(x) = C x^{-\\alpha}") is True
    assert _has_unclosed_math("Power law $P(x) = C x^{-\\alpha}$ holds.") is False
    assert _has_unclosed_math("Equation $$\\alpha = 2.1") is True

    repaired = fix_glued_words("Inthe study ofthe Arctic, usingthis method iceconcentration is 98.9%.")
    assert "In the" in repaired
    assert "of the" in repaired
    assert "using this" in repaired
    assert "ice concentration" in repaired

    assert page_ocr_corruption_score("原■像4^997133.7045 :65.2 ■■■")[0] >= 0.025
    assert page_ocr_corruption_score("Clean academic paragraph describing Sentinel-1 SAR imagery.")[0] == 0.0


def test_parent_child_chunks_and_extract_document_on_pdf(tmp_path: Path):
    corpus_dir = tmp_path / "corpus"
    pdf_path = corpus_dir / "01_Core" / "Tester - 2026 - Sample FSD.pdf"
    pdf_path.parent.mkdir(parents=True, exist_ok=True)

    doc = pymupdf.open()
    p1 = doc.new_page()
    p1.insert_text((72, 72), "Sample Floe Segmentation Using SAR", fontsize=16)
    p1.insert_text((72, 110), "Abstract: This study evaluates FloeD2-Net on Sentinel-1 SAR imagery across the marginal ice zone.")
    p1.insert_text((72, 160), "1. Introduction")
    p1.insert_text((72, 185), "Sea ice floe size distribution (FSD) controls lateral melting in polar ocean models.")
    p2 = doc.new_page()
    p2.insert_text((72, 72), "2. Methods and Results")
    p2.insert_text((72, 100), "Usingthis network, accuracy reaches 97.57% with formula $F(d) \\propto d^{-\\alpha}$ across 8403 images.")
    p2.insert_text((72, 145), "Fig. 1. Overview of the proposed SAR segmentation architecture.")
    # Draw vector box above caption so figure_extractor captures fig asset
    p2.draw_rect(pymupdf.Rect(72, 160, 260, 230))
    p2.insert_text((72, 248), "Fig. 2. Architecture diagram showing multi-scale feature pyramid.")
    p2.insert_text((72, 300), "References\n[1] Yang et al. (2026) FloeD2-Net. IEEE TGRS 10.1109/TGRS.2026.1")
    doc.save(str(pdf_path))
    doc.close()

    probe = probe_pdf_health(pdf_path)
    assert probe.page_count == 2
    assert probe.scanned_pages == []

    assets_dir = tmp_path / "assets"
    res = extract_document(pdf_path, corpus_dir, assets_dir=assets_dir, use_docling=False, extract_figures=True)
    paper = res["paper"]
    chunks = res["chunks"]
    parents = res["parents"]
    profile = res["profile"]

    assert paper["refs_truncated"] is True
    assert len(parents) >= 1
    searchable = [c for c in chunks if c["weight"] > 0]
    assert len(searchable) >= 1
    assert all(c["bboxes"] for c in searchable)
    assert "using this" in " ".join(c["text"] for c in searchable).lower()
    assert "FloeD2-Net" in profile["methods_tags"]

    # Check Parent-Child table safety directly
    long_tbl = (
        "| Method | IoU |\n| --- | --- |\n"
        + "\n".join(f"| Net-{i:02d} | {80+i}.{i} |" for i in range(65))
    )
    pars, chs, _ = build_parent_child_chunks(
        "doc_x",
        [{"page_num": 1, "section": "Results", "weight": 1.0, "asset_type": "table", "text": long_tbl, "bboxes": [{"page": 1, "x0": 0.1, "y0": 0.1, "x1": 0.9, "y1": 0.8}]}],
        doc_lang="en",
    )
    assert len(pars) >= 1
    assert len(chs) >= 2
    assert all(c["text"].startswith("| Method | IoU |") for c in chs)
