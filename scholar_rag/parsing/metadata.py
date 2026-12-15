"""Domain-agnostic structured paper profile compilation and cross-library citation linking."""

from __future__ import annotations

import json
import re
from typing import Any

from scholar_rag.cleaning import clean_inline

_METHOD_CAND_RE = re.compile(
    r"\b(?:U-Net\+\+|Res-UNet|U-Net|UNet|FloeD2-Net|ResNet|SAM-GVF|SAM-P|Segment Anything|"
    r"Conv-CRF|CRF|Transformer|ViT|CNN|Random Forest|SVM|K-means|KGC|Watershed|GVF|"
    r"CICE|neXtSIM|WIFF\d*(?:\.\d+)?|WIPoFSD|MLE|LSF|Monte Carlo|FEM|DEM)\b",
    re.I,
)
_METRIC_CAND_RE = re.compile(
    r"\b(?:mIoU|IoU|F1(?:-score)?|OA|accuracy|precision|recall|RMSE|MAE|R\^?2|alpha|power-law|AUC|Dice|Hausdorff)\b",
    re.I,
)
_DATA_SRC_RE = re.compile(
    r"\b(?:Sentinel-[12]|SAR|MODIS|Landsat|WorldView|QuickBird|CryoSat-2|ICESat-2|ASAR|RADARSAT|"
    r"TerraSAR|UAV|aerial|optical|satellite|ERA5|synthetic|benchmark)\b",
    re.I,
)
_WORD_EN_RE = re.compile(r"\b[A-Za-z][A-Za-z0-9\-+/]{2,28}\b")
_WORD_ZH_RE = re.compile(r"[\u4e00-\u9fff]{2,8}")
_STOP_EN = {
    "the", "and", "for", "with", "from", "that", "this", "these", "those", "using",
    "based", "study", "paper", "method", "methods", "results", "data", "figure",
    "table", "section", "between", "under", "across", "during", "over", "into",
}


def compile_paper_profile_offline(paper: dict[str, Any], chunks: list[dict[str, Any]]) -> dict[str, Any]:
    """Deterministically compile structured domain-agnostic paper_profiles from parsed sections."""
    searchable = [c for c in chunks if float(c.get("weight", 1.0)) > 0.0]
    abs_text = " ".join(c["text"] for c in searchable if c.get("section") == "Abstract")[:1200]
    meth_text = " ".join(c["text"] for c in searchable if c.get("section") == "Methods")[:2400]
    res_text = " ".join(c["text"] for c in searchable if c.get("section") in {"Results", "Conclusion"})[:2400]
    full_sample = f"{paper.get('title', '')}\n{abs_text}\n{meth_text}\n{res_text}"

    methods_found = list(dict.fromkeys(m.group(0) for m in _METHOD_CAND_RE.finditer(full_sample)))[:10]
    metrics_found = list(dict.fromkeys(m.group(0) for m in _METRIC_CAND_RE.finditer(full_sample)))[:8]
    data_found = list(dict.fromkeys(m.group(0) for m in _DATA_SRC_RE.finditer(full_sample)))[:8]

    # Classify coarse paper type domain-agnostically
    low = full_sample.lower()
    if any(k in low for k in ("review", "survey", "综述", "overview")):
        paper_type = "survey"
    elif any(k in low for k in ("parameterization", "coupled", "prognostic", "model", "模式", "模拟")):
        paper_type = "modeling"
    elif any(k in low for k in ("dataset", "benchmark", "segmentation", "neural network", "算法", "分割")):
        paper_type = "method"
    else:
        paper_type = "empirical"

    # Extract salient bilingual keywords from title + abstract
    kw_pool: list[str] = []
    for tok in _WORD_EN_RE.findall(f"{paper.get('title', '')} {abs_text}"):
        if tok.lower() not in _STOP_EN and not tok.isdigit() and tok not in kw_pool:
            kw_pool.append(tok)
    for tok in _WORD_ZH_RE.findall(f"{paper.get('title', '')} {abs_text[:400]}"):
        if tok not in kw_pool:
            kw_pool.append(tok)

    research_problem = clean_inline(abs_text)[:220] or clean_inline(str(paper.get("title") or ""))[:220]
    key_findings = clean_inline(res_text)[:240]
    limitations = ""
    for c in searchable:
        if any(k in c["text"].lower() for k in ("limitation", "drawback", "however", "underestimate", "oversegment", "局限", "不足")):
            limitations = clean_inline(c["text"])[:220]
            break

    return {
        "doc_id": paper["doc_id"],
        "domain": str(paper.get("category_label") or paper.get("category") or "general"),
        "paper_type": paper_type,
        "research_problem": research_problem,
        "data_sources": data_found,
        "methods_tags": methods_found,
        "datasets_regions": [],
        "eval_metrics": metrics_found,
        "key_findings": key_findings,
        "limitations": limitations,
        "bilingual_keywords": kw_pool[:18],
    }


def extract_citation_edges(
    papers_rows: list[dict[str, Any]],
    refs_by_doc: dict[str, str],
) -> list[dict[str, str]]:
    """Resolve within-library citation links using DOI, first-author+year, and title probes."""
    edges: list[dict[str, str]] = []
    targets: list[dict[str, Any]] = []
    for r in papers_rows:
        authors = str(r.get("authors") or "")
        first_tok = re.split(r"[,;\s和&]+", authors.strip())[0].lower() if authors and authors != "未知作者" else ""
        title_clean = re.sub(r"\s+", " ", str(r.get("title") or "")).strip().lower()
        targets.append(
            {
                "doc_id": r["doc_id"],
                "doi": str(r.get("doi") or "").strip().lower(),
                "first_author": first_tok,
                "year": str(r.get("year") or ""),
                "title_prefix": title_clean[:42] if len(title_clean) >= 24 else "",
            }
        )

    for src_id, ref_text in refs_by_doc.items():
        if not ref_text:
            continue
        low_ref = ref_text.lower()
        for tgt in targets:
            dst_id = tgt["doc_id"]
            if dst_id == src_id:
                continue
            match_type = ""
            raw_ref = ""
            if tgt["doi"] and tgt["doi"] in low_ref:
                match_type = "doi"
                raw_ref = tgt["doi"]
            elif tgt["title_prefix"] and tgt["title_prefix"] in low_ref:
                match_type = "title"
                raw_ref = tgt["title_prefix"]
            elif tgt["first_author"] and len(tgt["first_author"]) >= 2 and tgt["year"]:
                pat = re.compile(
                    rf"\b{re.escape(tgt['first_author'])}\b[^\n]{{0,70}}\b{re.escape(tgt['year'])}\b"
                    if tgt["first_author"].isascii()
                    else rf"{re.escape(tgt['first_author'])}[^\n]{{0,50}}{re.escape(tgt['year'])}",
                    re.I,
                )
                m = pat.search(ref_text)
                if m:
                    match_type = "author_year"
                    raw_ref = m.group(0)[:160]
            if match_type:
                edges.append(
                    {
                        "src_doc_id": src_id,
                        "dst_doc_id": dst_id,
                        "raw_ref": raw_ref,
                        "match_type": match_type,
                    }
                )
    return edges
