"""Build TREC-style multi-source pooled chunk-level qrels for real_eval_48q.json.

Combines 5 independent retrieval/discovery signals across all 54 papers:
  1. vector_only (top_k=20)
  2. bm25_only (top_k=20)
  3. hybrid_rerank (top_k=25)
  4. targeted retrieval inside currently expected papers (top_k=3 per paper)
  5. full-corpus missing-paper discovery sweep (paper_profiles + SQLite chunks_fts, up to 6 extra papers)

Then runs DeepSeek relevance grading (0/1/2) with strict programmatic quote/chunk_id
verification, reconstructs complete verified paper sets, and outputs:
  - data/eval_chunk_qrels_48q.json
  - data/eval_chunk_qrels_audit.md
  - updates data/real_eval_48q.json with verified expected_any_of, expected_chunk_ids, partial_chunk_ids
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import re
import sqlite3
import sys
import time
from pathlib import Path
from typing import Any

os.environ.setdefault("HF_HUB_OFFLINE", "1")
ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scholar_rag.config import Settings
from scholar_rag.db import ScholarDB
from scholar_rag.embeddings import LocalBgeM3OnnxEmbedder, LocalBgeReranker
from scholar_rag.llm import OpenAICompatLLM
from scholar_rag.providers.llm_cache import SqliteLLMCache
from scholar_rag.retrieval import HybridAcademicRetriever, RetrievalHit, expand_bilingual_query, tokenize_academic
from scholar_rag.citation_graph import CitationGraph

DIRTY_SECTIONS = {"Front matter", "References", "Front", "Refs"}

_ZH_STOPWORDS = {
    "如何", "怎么", "怎样", "什么", "哪些", "哪个", "为什么", "是否", "能否", "可以", "通常",
    "文献", "研究", "论文", "方法", "问题", "过程", "结果", "对比", "区别", "关系", "影响",
    "分析", "统计", "使用", "采用", "利用", "结合", "基于", "针对", "关于", "对于", "以及",
    "或者", "之间", "其中", "各自", "主要", "常见", "常用", "目前", "现有", "进行", "开展",
    "实现", "构建", "提取", "海冰", "浮冰",
}


def match_any_expected(short_label: str, filename: str, expected_any_of: list[list[str]]) -> bool:
    hay = f"{short_label} {filename}".lower()
    for pair in expected_any_of:
        if all(sub.lower() in hay for sub in pair):
            return True
    return False


def build_unique_paper_matcher(paper: dict[str, Any], all_papers: list[dict[str, Any]]) -> list[str]:
    """Return a readable matcher list for _match_any_expected that uniquely identifies `paper`."""
    doc_id = paper["doc_id"]
    short_label = str(paper.get("short_label") or "").strip()
    authors = str(paper.get("authors") or "").strip()
    year = paper.get("year")
    filename = str(paper.get("filename") or "").strip()

    def _is_unique(pair: list[str]) -> bool:
        hits = [p["doc_id"] for p in all_papers if match_any_expected(str(p.get("short_label") or ""), str(p.get("filename") or ""), [pair])]
        return hits == [doc_id]

    candidates: list[list[str]] = []
    if authors and authors != "未知作者":
        first_author = re.split(r"[和&\s,，]+", authors)[0].strip()
        if first_author and year is not None:
            candidates.append([first_author, str(year)])
        if first_author and "基于卫星遥感" in filename:
            candidates.append([first_author, "基于卫星遥感"])
    if short_label:
        candidates.append([short_label])
    if "北极海冰边缘区" in filename:
        candidates.append(["北极海冰边缘区", "浮冰尺寸"])
    if filename:
        candidates.append([filename[:24]])

    for cand in candidates:
        if _is_unique(cand):
            return cand
    return [short_label or filename[:32]]


_STAT_SAMPLING_BILINGUAL: dict[str, list[str]] = {
    "中位数": ["median"],
    "分位数": ["quantile", "percentile", "interquartile"],
    "重叠": ["overlap", "overlapping"],
    "自相关": ["autocorrelation", "independent", "unique"],
    "逐景": ["scene", "scenes"],
    "大样本": ["large sample", "images"],
}


def _extract_query_tokens(query: str, profiles_by_doc: dict[str, dict[str, Any]] | None = None) -> list[str]:
    expanded = expand_bilingual_query(query, profiles_by_doc=profiles_by_doc)
    extra_en: list[str] = []
    for zh_k, en_list in _STAT_SAMPLING_BILINGUAL.items():
        if zh_k in query:
            extra_en.extend(en_list)
    raw = tokenize_academic(expanded + " " + " ".join(extra_en))
    out: list[str] = []
    seen: set[str] = set()
    for tok in raw:
        t = tok.strip().lower()
        if len(t) < 2 or t in _ZH_STOPWORDS:
            continue
        if t not in seen:
            seen.add(t)
            out.append(t)
    return out


def _discover_missing_papers(
    *,
    query: str,
    already_doc_ids: set[str],
    all_papers: list[dict[str, Any]],
    profiles_by_doc: dict[str, dict[str, Any]],
    db_path: Path,
    limit: int = 6,
) -> list[str]:
    """Sweep all 54 papers using paper_profiles + SQLite chunks_fts to find uncovered candidates."""
    tokens = _extract_query_tokens(query, profiles_by_doc=profiles_by_doc)
    if not tokens:
        return []

    scores: dict[str, float] = {}
    for p in all_papers:
        did = p["doc_id"]
        if did in already_doc_ids:
            continue
        prof = profiles_by_doc.get(did) or {}
        blob = " ".join(
            [
                str(p.get("title") or ""),
                str(p.get("short_label") or ""),
                str(prof.get("research_problem") or ""),
                " ".join(prof.get("methods_tags") or []),
                " ".join(prof.get("data_sources") or []),
                " ".join(prof.get("eval_metrics") or []),
                " ".join(prof.get("bilingual_keywords") or []),
                str(prof.get("key_findings") or ""),
            ]
        ).lower()
        sc = sum(1.0 for tok in tokens if tok in blob)
        if sc > 0:
            scores[did] = sc

    # Also query SQLite FTS5 across all chunks
    fts_terms = [re.sub(r"[^A-Za-z0-9\u4e00-\u9fff]+", "", t) for t in tokens[:10]]
    fts_terms = [t for t in fts_terms if len(t) >= 2]
    if fts_terms:
        fts_query = " OR ".join(f'"{t}"' for t in fts_terms)
        conn = sqlite3.connect(str(db_path))
        try:
            rows = conn.execute(
                """
                SELECT doc_id, MIN(bm25(chunks_fts)) AS best_bm25, COUNT(*) AS match_cnt
                FROM chunks_fts
                WHERE chunks_fts MATCH ?
                GROUP BY doc_id
                ORDER BY match_cnt DESC, best_bm25 ASC
                LIMIT 20;
                """,
                (fts_query,),
            ).fetchall()
            for did, best_bm25, match_cnt in rows:
                if did in already_doc_ids:
                    continue
                scores[did] = scores.get(did, 0.0) + min(4.0, float(match_cnt) * 0.5) + max(0.0, 2.0 - abs(float(best_bm25)) * 0.1)
        except sqlite3.Error:
            pass
        finally:
            conn.close()

    ranked = sorted(scores.items(), key=lambda kv: kv[1], reverse=True)
    return [did for did, _ in ranked[:limit]]


def _valid_hit(h: RetrievalHit) -> bool:
    if float(getattr(h, "weight", 1.0)) <= 0.0:
        return False
    if str(getattr(h, "section", "")) in DIRTY_SECTIONS:
        return False
    if len((h.text or "").strip()) < 40:
        return False
    return True


def _fetch_target_supplemental_hits(
    *,
    query: str,
    orig_doc_ids: set[str],
    retriever: HybridAcademicRetriever,
    profiles_by_doc: dict[str, dict[str, Any]],
    db_path: Path,
    include_abs_concl: bool,
    kw_limit_per_doc: int,
) -> list[RetrievalHit]:
    """Fetch Abstract/Conclusion and bilingual keyword-matched chunks directly from orig_doc_ids via SQLite."""
    if not orig_doc_ids:
        return []
    tokens = _extract_query_tokens(query, profiles_by_doc=profiles_by_doc)
    hits: list[RetrievalHit] = []
    seen_cids: set[str] = set()
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    try:
        for did in sorted(orig_doc_ids):
            if include_abs_concl:
                rows_ac = conn.execute(
                    """
                    SELECT c.chunk_id FROM chunks c
                    WHERE c.doc_id = ? AND c.weight > 0 AND c.section IN ('Abstract', 'Conclusion')
                    ORDER BY (c.section = 'Conclusion') DESC, c.chunk_index ASC
                    LIMIT 4;
                    """,
                    (did,),
                ).fetchall()
                for r in rows_ac:
                    cid = r["chunk_id"]
                    ci = retriever._chunk_idx_by_id.get(cid)
                    if ci is not None and cid not in seen_cids:
                        seen_cids.add(cid)
                        hits.append(retriever._to_hit(retriever.chunks[ci], bm25_score=0.0, vector_score=0.6, rrf_score=0.02, rerank_score=0.6, final_score=0.6))
            # Keyword scan over chunks of this paper
            if tokens:
                doc_chunks = [c for c in retriever._chunks_by_doc.get(did, []) if float(c.get("weight", 1.0)) > 0.0 and str(c.get("section", "")) not in DIRTY_SECTIONS]
                scored: list[tuple[int, dict[str, Any]]] = []
                for c in doc_chunks:
                    txt_l = str(c.get("text") or "").lower()
                    cnt = sum(1 for t in tokens if t in txt_l)
                    if cnt > 0:
                        scored.append((cnt, c))
                scored.sort(key=lambda x: (-x[0], x[1].get("chunk_index", 0)))
                for _, c in scored[:kw_limit_per_doc]:
                    cid = c["chunk_id"]
                    if cid not in seen_cids:
                        seen_cids.add(cid)
                        hits.append(retriever._to_hit(c, bm25_score=0.0, vector_score=0.65, rrf_score=0.02, rerank_score=0.65, final_score=0.65))
    finally:
        conn.close()
    return hits


def _pool_candidates_for_query(
    *,
    item: dict[str, Any],
    retriever: HybridAcademicRetriever,
    all_papers: list[dict[str, Any]],
    profiles_by_doc: dict[str, dict[str, Any]],
    db_path: Path,
    pool_cap: int = 30,
    max_per_paper: int = 3,
) -> tuple[list[dict[str, Any]], set[str]]:
    q = str(item["q"])
    exp = list(item.get("original_expected_any_of") or item.get("expected_any_of") or [])
    orig_doc_ids = {
        p["doc_id"]
        for p in all_papers
        if match_any_expected(str(p.get("short_label") or ""), str(p.get("filename") or ""), exp)
    }

    is_focused = bool(item.get("has_author_hint")) or len(orig_doc_ids) <= 2
    if is_focused:
        target_top_k = 14
        target_cap = 18
        other_cap = 2
        eff_pool_cap = max(pool_cap, 32)
    else:
        target_top_k = 3
        target_cap = 6
        other_cap = max_per_paper
        eff_pool_cap = max(pool_cap, 42)

    # Source 1-3: Global arms
    vec_hits = [h for h in retriever.retrieve(q, top_k=20, mode="vector_only", score_threshold=0.01, max_per_paper=3).hits if _valid_hit(h)]
    bm25_hits = [h for h in retriever.retrieve(q, top_k=20, mode="bm25_only", score_threshold=0.01, max_per_paper=3).hits if _valid_hit(h)]
    hyb_hits = [h for h in retriever.retrieve(q, top_k=25, mode="hybrid_rerank", score_threshold=0.01, max_per_paper=3).hits if _valid_hit(h)]

    # Source 4: Targeted recall inside currently expected papers + bilingual keyword supplement
    exp_hits: list[RetrievalHit] = []
    for did in sorted(orig_doc_ids):
        sub = retriever.retrieve(
            q,
            selected_doc_ids=[did],
            top_k=target_top_k,
            mode="hybrid_rerank",
            score_threshold=0.01,
            max_per_paper=target_top_k,
        ).hits
        exp_hits.extend([h for h in sub if _valid_hit(h)])
    supp_hits = _fetch_target_supplemental_hits(
        query=q,
        orig_doc_ids=orig_doc_ids,
        retriever=retriever,
        profiles_by_doc=profiles_by_doc,
        db_path=db_path,
        include_abs_concl=is_focused,
        kw_limit_per_doc=6 if is_focused else 3,
    )

    # Source 5: Missing-paper discovery sweep
    missing_dids = _discover_missing_papers(
        query=q,
        already_doc_ids=orig_doc_ids,
        all_papers=all_papers,
        profiles_by_doc=profiles_by_doc,
        db_path=db_path,
        limit=6,
    )
    disc_hits: list[RetrievalHit] = []
    for did in missing_dids:
        sub = retriever.retrieve(q, selected_doc_ids=[did], top_k=2, mode="hybrid_rerank", score_threshold=0.01, max_per_paper=2).hits
        disc_hits.extend([h for h in sub if _valid_hit(h)])

    sources = [
        ("expected_paper", exp_hits),
        ("target_kw", [h for h in supp_hits if _valid_hit(h)]),
        ("hybrid_rerank", hyb_hits),
        ("discovery", disc_hits),
        ("vector_only", vec_hits),
        ("bm25_only", bm25_hits),
    ]

    pool: list[dict[str, Any]] = []
    seen_cids: set[str] = set()
    doc_counts: dict[str, int] = {}
    src_tags_by_cid: dict[str, list[str]] = {}

    # Pre-record all contributing sources for auditability
    for sname, slist in sources:
        for h in slist:
            src_tags_by_cid.setdefault(h.chunk_id, [])
            if sname not in src_tags_by_cid[h.chunk_id]:
                src_tags_by_cid[h.chunk_id].append(sname)

    # Round-robin interleave across the 5 sources (expected_paper prioritized first)
    max_len = max((len(s) for _, s in sources), default=0)
    for idx in range(max_len):
        for _, slist in sources:
            if idx >= len(slist):
                continue
            h = slist[idx]
            if h.chunk_id in seen_cids:
                continue
            cap = target_cap if h.doc_id in orig_doc_ids else other_cap
            if doc_counts.get(h.doc_id, 0) >= cap:
                continue
            seen_cids.add(h.chunk_id)
            doc_counts[h.doc_id] = doc_counts.get(h.doc_id, 0) + 1
            pool.append(
                {
                    "chunk_id": h.chunk_id,
                    "doc_id": h.doc_id,
                    "short_label": h.short_label,
                    "page_num": int(h.page_start),
                    "section": h.section,
                    "text": h.text,
                    "sources": src_tags_by_cid.get(h.chunk_id, []),
                }
            )
            if len(pool) >= eff_pool_cap:
                break
        if len(pool) >= eff_pool_cap:
            break

    return pool, orig_doc_ids


def _normalize_for_quote(text: str) -> str:
    cleaned = re.sub(r"\n\d{2,4}\s+", " ", text or "")
    return re.sub(r"\s+", " ", cleaned.strip()).lower()


def _verify_quote_in_chunk(quote: str, chunk_text: str) -> bool:
    qn = _normalize_for_quote(quote)
    cn = _normalize_for_quote(chunk_text)
    if len(qn) < 6:
        return False
    if qn in cn:
        return True
    # Allow minor punctuation/spacing variance on core 16-char substring
    q_alnum = re.sub(r"[^a-z0-9\u4e00-\u9fff]+", "", qn)
    c_alnum = re.sub(r"[^a-z0-9\u4e00-\u9fff]+", "", cn)
    if len(q_alnum) >= 10 and q_alnum[:18] in c_alnum:
        return True
    return False


def _parse_json_response(raw: str) -> dict[str, Any] | None:
    s = (raw or "").strip()
    if s.startswith("```"):
        s = re.sub(r"^```(?:json)?\s*", "", s, flags=re.I)
        s = re.sub(r"\s*```$", "", s)
    try:
        obj = json.loads(s)
        return obj if isinstance(obj, dict) else None
    except Exception:
        m = re.search(r"\{.*\}", s, flags=re.S)
        if m:
            try:
                obj = json.loads(m.group(0))
                return obj if isinstance(obj, dict) else None
            except Exception:
                return None
    return None


async def _grade_query_pool(
    *,
    item: dict[str, Any],
    pool: list[dict[str, Any]],
    llm: OpenAICompatLLM,
    sem: asyncio.Semaphore,
) -> list[dict[str, Any]]:
    cand_by_id = {c["chunk_id"]: c for c in pool}
    cand_blocks = []
    for idx, c in enumerate(pool, start=1):
        snippet = re.sub(r"\s+", " ", c["text"]).strip()[:750]
        cand_blocks.append(
            f"[{idx}] chunk_id={c['chunk_id']} | 文献={c['short_label']} | 页码=p.{c['page_num']} | 章节={c['section']}\n"
            f"文本: {snippet}"
        )

    sys_prompt = (
        "你是严谨的科研信息检索（IR）相关度标注专家，负责按 TREC 三级标准（0/1/2）为学术问题构建 Chunk 级基准真值（Qrels）。\n"
        "请逐条审阅候选文献片段，仅输出相关片段（grade=1 或 grade=2），不相关（grade=0）直接忽略：\n"
        "- grade = 2（核心一手证据）：该片段直接且具体地回答了问题核心（给出具体方法步骤、公式、参数设定、实验验证、定量指标或一手物理机制分析）。\n"
        "- grade = 1（辅助/背景支持）：片段与问题主题明显相关，提供部分上下文、定义，或仅在引言中转述相关背景工作。\n"
        "- grade = 0（不相关）：仅含零星关键词或主题偏移，不输出。\n\n"
        "严格约束：\n"
        "1. chunk_id 必须逐字复制候选列表中的真实 chunk_id，严禁自造。\n"
        "2. quote 必须从该片段原文中逐字复制 12–35 字短句作为可核验依据。\n"
        "3. 严格输出合法 JSON，不要包含 Markdown 围栏以外的多余解释：\n"
        '{"judgments": [{"chunk_id": "...", "grade": 2, "reason": "不超过40字理由", "quote": "原文逐字短句"}]}'
    )
    user_prompt = f"评测问题 [{item['id']}]: {item['q']}\n\n候选片段（共 {len(pool)} 条）：\n\n" + "\n\n".join(cand_blocks)
    messages = [{"role": "system", "content": sys_prompt}, {"role": "user", "content": user_prompt}]

    parsed: dict[str, Any] | None = None
    async with sem:
        for attempt in range(2):
            cur_msgs = list(messages)
            if attempt == 1:
                cur_msgs.append({"role": "user", "content": "上一次输出不是合法 JSON，请只返回严格 JSON 对象 {\"judgments\": [...]}。"})
            resp = await llm.complete_with_tools(cur_msgs, tools=None, temperature=0.0, max_tokens=2200)
            parsed = _parse_json_response(str(resp.get("content") or ""))
            if parsed is not None and isinstance(parsed.get("judgments"), list):
                break

    judgments_raw = (parsed or {}).get("judgments") or []
    verified: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    for j in judgments_raw:
        if not isinstance(j, dict):
            continue
        cid = str(j.get("chunk_id") or "").strip()
        if cid not in cand_by_id or cid in seen_ids:
            continue
        try:
            grade = int(j.get("grade"))
        except Exception:
            continue
        if grade not in {1, 2}:
            continue
        c = cand_by_id[cid]
        quote = str(j.get("quote") or "").strip()
        reason = str(j.get("reason") or "").strip()
        seen_ids.add(cid)
        verified.append(
            {
                "chunk_id": cid,
                "doc_id": c["doc_id"],
                "short_label": c["short_label"],
                "page_num": c["page_num"],
                "section": c["section"],
                "grade": grade,
                "reason": reason[:120],
                "quote": quote[:160],
                "quote_verified": _verify_quote_in_chunk(quote, c["text"]),
                "sources": c["sources"],
                "text_preview": re.sub(r"\s+", " ", c["text"]).strip()[:220],
            }
        )
    verified.sort(key=lambda x: (-x["grade"], x["short_label"], x["page_num"]))
    return verified


async def run_build(cfg: Settings, only_ids: set[str] | None = None) -> None:
    t0 = time.perf_counter()
    bench_path = cfg.project_root / "data" / "real_eval_48q.json"
    qrels_out_path = cfg.db_path.parent / "eval_chunk_qrels_48q.json"
    items: list[dict[str, Any]] = json.loads(bench_path.read_text(encoding="utf-8"))

    existing_qrels_by_id: dict[str, dict[str, Any]] = {}
    existing_bench_by_id: dict[str, dict[str, Any]] = {}
    if only_ids and qrels_out_path.exists():
        old_qrels = json.loads(qrels_out_path.read_text(encoding="utf-8"))
        existing_qrels_by_id = {q["id"]: q for q in (old_qrels.get("queries") or [])}
        existing_bench_by_id = {it["id"]: it for it in items}

    target_items = [it for it in items if (not only_ids or it["id"] in only_ids or it["id"] not in existing_qrels_by_id)]

    db = ScholarDB(cfg.db_path)
    all_papers = db.list_papers()
    papers_by_doc = {p["doc_id"]: p for p in all_papers}
    chunks, vectors = db.load_all_chunks_with_papers()
    embedder = LocalBgeM3OnnxEmbedder(cfg.bge_m3_snapshot_dir)
    reranker = LocalBgeReranker(cfg.bge_reranker_snapshot_dir)
    cgraph = CitationGraph(db.list_paper_citations(), papers_by_doc)
    profiles_by_doc = db.list_paper_profiles()

    llm = OpenAICompatLLM(
        api_key=cfg.llm_api_key,
        base_url=cfg.llm_base_url,
        model=cfg.llm_model,
        timeout_seconds=cfg.llm_timeout_seconds,
        max_tokens=cfg.llm_max_tokens,
    )
    llm.attach_cache(SqliteLLMCache(cfg.llm_cache_path, enabled=True))

    retriever = HybridAcademicRetriever(
        chunks=chunks,
        vectors=vectors,
        embedder=embedder,
        reranker=reranker,
        rerank_threshold=cfg.rerank_score_threshold,
        db=db,
        citation_graph=cgraph,
        profiles_by_doc=profiles_by_doc,
    )

    print(f"[pool] pooling multi-source candidates for {len(target_items)}/{len(items)} queries across {len(all_papers)} papers...")
    pools_by_id: dict[str, tuple[dict[str, Any], list[dict[str, Any]], set[str]]] = {}
    for item in target_items:
        pool, orig_dids = _pool_candidates_for_query(
            item=item,
            retriever=retriever,
            all_papers=all_papers,
            profiles_by_doc=profiles_by_doc,
            db_path=cfg.db_path,
            pool_cap=30,
            max_per_paper=3,
        )
        pools_by_id[item["id"]] = (item, pool, orig_dids)

    print(f"[grade] running async DeepSeek TREC (0/1/2) grading for {len(target_items)} queries...")
    sem = asyncio.Semaphore(4)
    ordered_ids = [it["id"] for it in target_items]
    graded_raw = await asyncio.gather(
        *[_grade_query_pool(item=pools_by_id[qid][0], pool=pools_by_id[qid][1], llm=llm, sem=sem) for qid in ordered_ids]
    )
    graded_by_id = dict(zip(ordered_ids, graded_raw))

    # Precompute unique matchers for all 54 papers
    matcher_by_doc = {p["doc_id"]: build_unique_paper_matcher(p, all_papers) for p in all_papers}

    qrels_records: list[dict[str, Any]] = []
    updated_bench: list[dict[str, Any]] = []
    total_g2 = 0
    total_g1 = 0
    total_quote_verified = 0
    total_judgments = 0
    total_added_papers = 0
    zero_g2_ids: list[str] = []

    for item in items:
        qid = item["id"]
        if qid in pools_by_id:
            _, pool, orig_dids = pools_by_id[qid]
            judgments = graded_by_id[qid]
            g2 = [j for j in judgments if j["grade"] == 2]
            g1 = [j for j in judgments if j["grade"] == 1]
            g2_docs = {j["doc_id"] for j in g2}
            any_rel_docs = {j["doc_id"] for j in judgments}
            added_docs = sorted(g2_docs - orig_dids, key=lambda d: papers_by_doc[d]["short_label"])
            unmatched_orig = sorted(orig_dids - any_rel_docs, key=lambda d: papers_by_doc[d]["short_label"])

            verified_docs = sorted((orig_dids & any_rel_docs) | g2_docs, key=lambda d: papers_by_doc[d]["paper_id"])
            orig_exp = item.get("original_expected_any_of") or item.get("expected_any_of") or []
            verified_matchers = [matcher_by_doc[d] for d in verified_docs] if verified_docs else list(orig_exp)

            updated_item = {
                "id": qid,
                "split": item["split"],
                "has_author_hint": bool(item.get("has_author_hint", False)),
                "category": item["category"],
                "q": item["q"],
                "expected_any_of": verified_matchers,
                "original_expected_any_of": orig_exp,
                "expected_chunk_ids": [j["chunk_id"] for j in g2],
                "partial_chunk_ids": [j["chunk_id"] for j in g1],
            }
            qrel_rec = {
                "id": qid,
                "split": item["split"],
                "category": item["category"],
                "has_author_hint": bool(item.get("has_author_hint", False)),
                "q": item["q"],
                "pool_size": len(pool),
                "grade2_count": len(g2),
                "grade1_count": len(g1),
                "original_expected_papers": [papers_by_doc[d]["short_label"] for d in sorted(orig_dids)],
                "verified_papers": [papers_by_doc[d]["short_label"] for d in verified_docs],
                "added_papers": [papers_by_doc[d]["short_label"] for d in added_docs],
                "unmatched_original_papers": [papers_by_doc[d]["short_label"] for d in unmatched_orig],
                "judgments": judgments,
            }
        else:
            qrel_rec = existing_qrels_by_id[qid]
            updated_item = existing_bench_by_id[qid]
            judgments = qrel_rec["judgments"]
            g2 = [j for j in judgments if j["grade"] == 2]
            g1 = [j for j in judgments if j["grade"] == 1]

        if not g2:
            zero_g2_ids.append(qid)
        total_g2 += len(g2)
        total_g1 += len(g1)
        total_judgments += len(judgments)
        total_quote_verified += sum(1 for j in judgments if j.get("quote_verified"))
        total_added_papers += len(qrel_rec.get("added_papers") or [])
        updated_bench.append(updated_item)
        qrels_records.append(qrel_rec)

    elapsed = round(time.perf_counter() - t0, 2)
    summary = {
        "total_queries": len(items),
        "elapsed_sec": elapsed,
        "total_grade2_chunks": total_g2,
        "total_grade1_chunks": total_g1,
        "avg_grade2_per_query": round(total_g2 / max(1, len(items)), 2),
        "avg_grade1_per_query": round(total_g1 / max(1, len(items)), 2),
        "quote_verified_rate_pct": round(100.0 * total_quote_verified / max(1, total_judgments), 1),
        "total_newly_discovered_paper_links": total_added_papers,
        "zero_grade2_queries": zero_g2_ids,
    }

    qrels_out_path = cfg.db_path.parent / "eval_chunk_qrels_48q.json"
    qrels_out_path.write_text(json.dumps({"summary": summary, "queries": qrels_records}, ensure_ascii=False, indent=2), encoding="utf-8")

    bench_path.write_text(json.dumps(updated_bench, ensure_ascii=False, indent=2), encoding="utf-8")

    # Render readable audit markdown for user review
    md_lines = [
        "# 48 题评测集 Chunk 级 Qrels 标注与文献补全审计报告",
        "",
        "## 一、全局标注统计",
        "",
        f"- **评测题数**：`{summary['total_queries']}`（Dev 24 + Test 24）",
        f"- **总标注耗时**：`{summary['elapsed_sec']}s`",
        f"- **Core 一手核心切片（Grade=2）总数**：`{summary['total_grade2_chunks']}`（题均 `{summary['avg_grade2_per_query']}` 条）",
        f"- **Partial 辅助依据切片（Grade=1）总数**：`{summary['total_grade1_chunks']}`（题均 `{summary['avg_grade1_per_query']}` 条）",
        f"- **原文逐字引文核验通过率（`quote_verified`）**：`{summary['quote_verified_rate_pct']}%`（`{total_quote_verified}/{total_judgments}`）",
        f"- **全库补扫新发现高相关文献关联数**：`{summary['total_newly_discovered_paper_links']}`",
        f"- **零 Grade=2 题目**：`{summary['zero_grade2_queries']}`",
        "",
        "## 二、48 题逐题审核总表",
        "",
        "| ID | Split | 原预期篇数 | 核验后篇数 | Grade=2 切片数 | Grade=1 切片数 | 新补入文献 | 原预期未进池 |",
        "|---|---|---:|---:|---:|---:|---|---|",
    ]
    for rec in qrels_records:
        added_str = "、".join(rec["added_papers"]) if rec["added_papers"] else "-"
        unmatched_str = "、".join(rec["unmatched_original_papers"]) if rec["unmatched_original_papers"] else "-"
        md_lines.append(
            f"| `{rec['id']}` | {rec['split']} | {len(rec['original_expected_papers'])} | {len(rec['verified_papers'])} | "
            f"{rec['grade2_count']} | {rec['grade1_count']} | {added_str} | {unmatched_str} |"
        )

    md_lines.extend(["", "## 三、逐题 Chunk 级真值明细（前 5 条展示）", ""])
    for rec in qrels_records:
        md_lines.append(f"### {rec['id']}（{rec['category']}）· {rec['q']}")
        md_lines.append(f"- **核验后覆盖文献**：{', '.join(rec['verified_papers'])}")
        for j in rec["judgments"][:8]:
            vflag = "✓" if j["quote_verified"] else "?"
            md_lines.append(
                f"  - `[G{j['grade']}|{vflag}]` `{j['chunk_id']}`（{j['short_label']} p.{j['page_num']} · {j['section']}）：{j['reason']} ｜ 引文：`{j['quote']}`"
            )
        md_lines.append("")

    audit_md_path = cfg.db_path.parent / "eval_chunk_qrels_audit.md"
    audit_md_path.write_text("\n".join(md_lines), encoding="utf-8")
    print("[summary]", json.dumps(summary, ensure_ascii=False))
    print("[saved]", qrels_out_path)
    print("[saved]", audit_md_path)
    print("[updated]", bench_path)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--only-ids", default="", help="Comma-separated query IDs to incrementally rebuild (e.g. D14,D15,D23,T25)")
    args = ap.parse_args()
    only_ids = {x.strip() for x in args.only_ids.split(",") if x.strip()} or None
    cfg = Settings.from_env()
    asyncio.run(run_build(cfg, only_ids=only_ids))


if __name__ == "__main__":
    main()
