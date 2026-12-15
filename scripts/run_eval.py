"""ScholarAgent Full-Stack Evaluation Suite (Offline 4-Arm Ablation + Live E2E Agent, Highlight, NLI Audit & Telemetry)."""

from __future__ import annotations

import argparse
import json
import math
import os
import re
import sqlite3
import sys
import time
from pathlib import Path
from typing import Any

import httpx

os.environ.setdefault("HF_HUB_OFFLINE", "1")
ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scholar_rag.config import Settings
from scholar_rag.db import ScholarDB
from scholar_rag.embeddings import LocalBgeM3OnnxEmbedder, LocalBgeReranker
from scholar_rag.retrieval import HybridAcademicRetriever
from scholar_rag.citation_graph import CitationGraph

BASE_URL = "http://127.0.0.1:8010/api"
DIRTY_SECTIONS = {"Front matter", "References", "Front", "Refs"}


def _match_any_expected(short_label: str, filename: str, expected_any_of: list[list[str]]) -> bool:
    hay = f"{short_label} {filename}".lower()
    for pair in expected_any_of:
        if all(sub.lower() in hay for sub in pair):
            return True
    return False


def _matched_pairs_count(hits: list[Any], expected_any_of: list[list[str]]) -> int:
    matched = 0
    for pair in expected_any_of:
        if any(all(sub.lower() in f"{h.short_label} {h.filename}".lower() for sub in pair) for h in hits):
            matched += 1
    return matched


def run_offline_phase(cfg: Settings) -> dict[str, Any]:
    bench_path = cfg.project_root / "data" / "real_eval_48q.json"
    items: list[dict[str, Any]] = json.loads(bench_path.read_text(encoding="utf-8"))
    dev_items = [it for it in items if it.get("split") == "dev"]
    test_items = [it for it in items if it.get("split") == "test"]

    db = ScholarDB(cfg.db_path)
    chunks, vectors = db.load_all_chunks_with_papers()
    embedder = LocalBgeM3OnnxEmbedder(cfg.bge_m3_snapshot_dir)
    reranker = LocalBgeReranker(cfg.bge_reranker_snapshot_dir)
    papers_map = {p["doc_id"]: p for p in db.list_papers()}
    cgraph = CitationGraph(db.list_paper_citations(), papers_map)
    profiles = db.list_paper_profiles()

    arms = ["vector_only", "bm25_only", "hybrid_rrf", "hybrid_rerank"]

    def _eval_subset(subset: list[dict[str, Any]], retriever: HybridAcademicRetriever) -> dict[str, Any]:
        out: dict[str, Any] = {}
        n_q = max(1, len(subset))
        for arm in arms:
            hits_at_5 = 0
            orig_hits_at_5 = 0
            no_hint_total = sum(1 for it in subset if not it.get("has_author_hint", False))
            no_hint_hits = 0
            mrr_sum = 0.0
            distinct_docs_sum = 0
            dirty_slots = 0
            total_slots = 0
            multi_expected_queries = 0
            multi_pair_recall_sum = 0.0
            multi_ge2_hits = 0

            # Chunk-level metrics
            c_hit_strict = 0
            c_hit_relaxed = 0
            c_mrr_sum = 0.0
            c_ndcg_sum = 0.0
            c_prim_p5_sum = 0.0
            c_rel_p5_sum = 0.0

            t0 = time.perf_counter()

            for item in subset:
                res = retriever.retrieve(item["q"], top_k=5, mode=arm, score_threshold=0.01)
                top5 = res.hits[:5]
                distinct_docs_sum += len({h.doc_id for h in top5})
                for h in top5:
                    total_slots += 1
                    if h.section in DIRTY_SECTIONS or float(getattr(h, "weight", 1.0)) <= 0.0:
                        dirty_slots += 1

                # Chunk-level scoring
                g2_set = set(item.get("expected_chunk_ids") or [])
                g1_set = set(item.get("partial_chunk_ids") or [])
                rel_list = [2 if h.chunk_id in g2_set else (1 if h.chunk_id in g1_set else 0) for h in top5]
                if 2 in rel_list:
                    c_hit_strict += 1
                    first_g2 = rel_list.index(2) + 1
                    c_mrr_sum += 1.0 / first_g2
                if any(r >= 1 for r in rel_list):
                    c_hit_relaxed += 1
                dcg = sum(((2 ** r) - 1) / math.log2(rank + 1) for rank, r in enumerate(rel_list, start=1))
                ideal_rels = ([2] * len(g2_set) + [1] * len(g1_set))[:5]
                idcg = sum(((2 ** r) - 1) / math.log2(rank + 1) for rank, r in enumerate(ideal_rels, start=1))
                if idcg > 0.0:
                    c_ndcg_sum += dcg / idcg
                c_prim_p5_sum += sum(1 for r in rel_list if r == 2) / 5.0
                c_rel_p5_sum += sum(1 for r in rel_list if r >= 1) / 5.0

                # Doc-level scoring (verified complete paper set + original doc baseline)
                rank_hit = None
                for idx, h in enumerate(top5, start=1):
                    if _match_any_expected(h.short_label, h.filename, item["expected_any_of"]):
                        rank_hit = idx
                        break
                if rank_hit is not None:
                    hits_at_5 += 1
                    mrr_sum += 1.0 / rank_hit
                    if not item.get("has_author_hint", False):
                        no_hint_hits += 1

                orig_exp = item.get("original_expected_any_of") or item["expected_any_of"]
                if any(_match_any_expected(h.short_label, h.filename, orig_exp) for h in top5):
                    orig_hits_at_5 += 1

                exp = item.get("expected_any_of") or []
                if len(exp) >= 2:
                    multi_expected_queries += 1
                    mcnt = _matched_pairs_count(top5, exp)
                    multi_pair_recall_sum += mcnt / len(exp)
                    if mcnt >= 2:
                        multi_ge2_hits += 1

            avg_ms = round((time.perf_counter() - t0) * 1000.0 / n_q, 1)
            out[arm] = {
                "chunk_hit_at_5_strict": f"{c_hit_strict}/{len(subset)}",
                "chunk_hit_rate_strict": round(100.0 * c_hit_strict / n_q, 1),
                "chunk_hit_at_5_relaxed": f"{c_hit_relaxed}/{len(subset)}",
                "chunk_hit_rate_relaxed": round(100.0 * c_hit_relaxed / n_q, 1),
                "chunk_mrr_at_5": round(c_mrr_sum / n_q, 4),
                "chunk_ndcg_at_5": round(c_ndcg_sum / n_q, 4),
                "primary_precision_at_5_pct": round(100.0 * c_prim_p5_sum / n_q, 1),
                "chunk_precision_at_5_pct": round(100.0 * c_rel_p5_sum / n_q, 1),
                "hit_at_5": f"{hits_at_5}/{len(subset)}",
                "hit_rate": round(100.0 * hits_at_5 / n_q, 1),
                "original_doc_hit_at_5": f"{orig_hits_at_5}/{len(subset)}",
                "no_author_hint_hit_at_5": f"{no_hint_hits}/{no_hint_total}",
                "mrr_at_5": round(mrr_sum / n_q, 4),
                "avg_distinct_docs_at_5": round(distinct_docs_sum / n_q, 2),
                "dirty_slice_rate_pct": round(100.0 * dirty_slots / max(1, total_slots), 2),
                "complete_evidence_recall_pct": round(100.0 * multi_pair_recall_sum / max(1, multi_expected_queries), 1),
                "multi_ge2_docs_rate": f"{multi_ge2_hits}/{multi_expected_queries}",
                "avg_latency_ms": avg_ms,
            }
        return out

    retriever = HybridAcademicRetriever(
        chunks=chunks,
        vectors=vectors,
        embedder=embedder,
        reranker=reranker,
        rerank_threshold=cfg.rerank_score_threshold,
        db=db,
        citation_graph=cgraph,
        profiles_by_doc=profiles,
    )
    payload = {
        "total_queries": len(items),
        "vector_backend": "sqlite_numpy_exact",
        "sqlite_vectors": len(chunks),
        "all": _eval_subset(items, retriever),
        "dev": _eval_subset(dev_items, retriever),
        "test": _eval_subset(test_items, retriever),
    }

    out_path = cfg.db_path.parent / "eval_offline.json"
    out_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print("[offline] saved", out_path)
    return payload


def _sqlite_read_counts(db_path: Path) -> dict[str, int]:
    conn = sqlite3.connect(str(db_path))
    try:
        tables = ["papers", "parents", "chunks", "paper_assets", "paper_profiles", "paper_citations", "sessions", "messages", "pa_chat_sessions", "pa_chat_messages"]
        out: dict[str, int] = {}
        for t in tables:
            try:
                out[t] = int(conn.execute(f"SELECT COUNT(*) FROM {t};").fetchone()[0])
            except sqlite3.Error:
                out[t] = -1
        return out
    finally:
        conn.close()


def _sample_chunks_for_highlight(db_path: Path) -> list[dict[str, Any]]:
    """Stratified deterministic sample across distinct papers (12 EN + 8 ZH, covering tables & prose)."""
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    try:
        en_all = conn.execute(
            """
            SELECT p.paper_id, p.short_label, c.chunk_id, c.page_start, c.asset_type, c.section, c.highlight_probe, c.text
            FROM chunks c JOIN papers p ON p.doc_id = c.doc_id
            WHERE c.weight > 0 AND c.language = 'en' AND length(c.text) >= 80
            ORDER BY p.paper_id ASC, (c.asset_type = 'table') DESC, c.chunk_index ASC;
            """
        ).fetchall()
        en_picked: list[dict[str, Any]] = []
        seen_en_pids: set[int] = set()
        # First 4 distinct EN papers with table chunks, then 8 distinct EN papers with prose chunks
        for want_tbl, cap in [(True, 4), (False, 12)]:
            for r in en_all:
                pid = int(r["paper_id"])
                if pid in seen_en_pids:
                    continue
                if want_tbl and r["asset_type"] != "table":
                    continue
                if not want_tbl and r["asset_type"] == "table":
                    continue
                seen_en_pids.add(pid)
                en_picked.append(dict(r))
                if len(en_picked) >= cap:
                    break

        zh_all = conn.execute(
            """
            SELECT p.paper_id, p.short_label, c.chunk_id, c.page_start, c.asset_type, c.section, c.highlight_probe, c.text
            FROM chunks c JOIN papers p ON p.doc_id = c.doc_id
            WHERE c.weight > 0 AND c.language = 'zh' AND length(c.text) >= 60
            ORDER BY p.paper_id ASC, c.chunk_index ASC;
            """
        ).fetchall()
        by_zh_pid: dict[int, list[dict[str, Any]]] = {}
        for r in zh_all:
            by_zh_pid.setdefault(int(r["paper_id"]), []).append(dict(r))
        zh_picked: list[dict[str, Any]] = []
        # Round-robin across all distinct ZH papers (both table and prose chunks) up to 8 samples
        round_idx = 0
        while len(zh_picked) < 8 and by_zh_pid:
            added_any = False
            for pid in sorted(by_zh_pid):
                rows_p = by_zh_pid[pid]
                pick_idx = min(round_idx * 7, len(rows_p) - 1)
                cand = rows_p[pick_idx]
                if cand["chunk_id"] not in {x["chunk_id"] for x in zh_picked}:
                    zh_picked.append(cand)
                    added_any = True
                    if len(zh_picked) >= 8:
                        break
            if not added_any:
                break
            round_idx += 1
        return en_picked + zh_picked
    finally:
        conn.close()


def run_live_phase(cfg: Settings) -> dict[str, Any]:
    client = httpx.Client(base_url=BASE_URL, timeout=120.0)
    temp_session_ids: list[int] = []
    results: dict[str, Any] = {}

    try:
        caps_resp = client.get("/system/capabilities")
        caps_resp.raise_for_status()
        caps = caps_resp.json()
        assert caps.get("schemaVersion") == 3
        assert caps["storage"]["papers"] == 54
        assert caps["storage"]["vectorCount"] > 0
        assert caps["storage"]["ftsRows"] > 0
        results["capabilities"] = caps

        # 1. Highlight accuracy over 20 stratified chunks across distinct papers (both precomputed & text-only probe)
        sampled = _sample_chunks_for_highlight(cfg.db_path)
        hl_rows: list[dict[str, Any]] = []
        hl_hits = 0
        text_only_hits = 0
        for row in sampled:
            probe = (row.get("highlight_probe") or row.get("text") or "")[:200]
            resp = client.get(
                f"/papers/{row['paper_id']}/pages/{row['page_start']}/highlight-boxes",
                params={"text": probe, "chunk_id": row["chunk_id"]},
            )
            data = resp.json() if resp.status_code == 200 else {"boxes": [], "source": "error"}
            boxes = data.get("boxes") or []
            valid_boxes = [
                b for b in boxes
                if 0.0 <= float(b.get("x0", -1)) < float(b.get("x1", -1)) <= 1.01
                and 0.0 <= float(b.get("y0", -1)) < float(b.get("y1", -1)) <= 1.01
            ]
            if valid_boxes:
                hl_hits += 1
            resp_txt = client.get(
                f"/papers/{row['paper_id']}/pages/{row['page_start']}/highlight-boxes",
                params={"text": (row.get("text") or probe)[:240]},
            )
            data_txt = resp_txt.json() if resp_txt.status_code == 200 else {"boxes": []}
            if data_txt.get("boxes"):
                text_only_hits += 1
            hl_rows.append(
                {
                    "paper_id": row["paper_id"],
                    "short_label": row["short_label"],
                    "page": row["page_start"],
                    "asset_type": row["asset_type"],
                    "source": data.get("source", ""),
                    "boxes": len(valid_boxes),
                    "text_probe_hit": bool(data_txt.get("boxes")),
                }
            )
        results["highlight_eval"] = {
            "total": len(sampled),
            "distinct_papers": len({r["paper_id"] for r in sampled}),
            "hits": hl_hits,
            "hit_rate_pct": round(100.0 * hl_hits / max(1, len(sampled)), 1),
            "text_probe_hits": text_only_hits,
            "text_probe_hit_rate_pct": round(100.0 * text_only_hits / max(1, len(sampled)), 1),
            "samples": hl_rows,
        }

        # 2. Resolve key papers & check BibTeX + Assets
        papers_list = client.get("/papers").json()
        yang_paper = next((p for p in papers_list if "FloeD2" in p.get("title", "") or "Yang" in str(p.get("authors", ""))), papers_list[0])
        zh_paper = next((p for p in papers_list if "李钦岚" in str(p.get("filename", "")) or "李钦岚" in str(p.get("authors", ""))), papers_list[-1])
        bib_res = client.get(f"/papers/{yang_paper['id']}/bibtex").json()
        assets_res = client.get(f"/papers/{yang_paper['id']}/assets").json()
        zh_assets_res = client.get(f"/papers/{zh_paper['id']}/assets").json()
        results["bibtex_assets_smoke"] = {
            "yang_pid": yang_paper["id"],
            "has_bibtex": "@article" in bib_res.get("bibtex", "").lower() or "@" in bib_res.get("bibtex", ""),
            "yang_assets": len(assets_res),
            "zh_assets": len(zh_assets_res),
        }

        def _new_session(title: str, scope: str = "library", paper_id: int | None = None) -> int:
            r = client.post("/chat/sessions", json={"title": title, "scope": scope, "paperId": paper_id})
            r.raise_for_status()
            sid = int(r.json()["id"])
            temp_session_ids.append(sid)
            return sid

        # 3. Nine Live Multi-Turn Agent Scripts
        scripts_out: list[dict[str, Any]] = []

        # Script 1: OOD guardrail refusal
        s1 = _new_session("eval_ood")
        r1 = client.post("/chat/rag", json={"message": "今天深圳房价和黄金走势如何？", "scope": "library", "sessionId": s1}).json()
        scripts_out.append({
            "id": "S1_OOD",
            "pass": (len(r1.get("evidence") or []) == 0 and any(k in r1.get("answer", "") for k in ("抱歉", "当前文献库", "未涉及"))),
            "llm_tokens": (r1.get("trace") or {}).get("promptTokens", 0),
            "evidence_cnt": len(r1.get("evidence") or []),
            "intent": (r1.get("plan") or {}).get("intent"),
            "answer_preview": r1.get("answer", "")[:140],
        })

        # Script 2: Broad CLARIFY
        s2 = _new_session("eval_clarify")
        r2 = client.post("/chat/rag", json={"message": "海冰怎么提取？", "scope": "library", "sessionId": s2}).json()
        ans2 = r2.get("answer", "")
        scripts_out.append({
            "id": "S2_CLARIFY",
            "pass": (len(r2.get("evidence") or []) == 0 and "\n- " in ans2),
            "llm_tokens": (r2.get("trace") or {}).get("promptTokens", 0),
            "evidence_cnt": len(r2.get("evidence") or []),
            "intent": (r2.get("plan") or {}).get("intent"),
            "answer_preview": ans2[:180],
        })

        # Script 3: Balanced SAR vs Optical comparison
        s3 = _new_session("eval_compare_multiturn")
        r3 = client.post(
            "/chat/rag",
            json={"message": "对比文献库里 SAR 与高分辨率光学影像在浮冰分割中的主要方法、数据源条件与各自局限", "scope": "library", "sessionId": s3},
        ).json()
        ev3 = r3.get("evidence") or []
        sar_docs = {e["paperId"] for e in ev3 if re.search(r"SAR|Sentinel|RADARSAT|Yang|Nagi|李钦岚|罗丽程", e.get("paperTitle", "") + " " + e.get("content", ""), re.I)}
        opt_docs = {e["paperId"] for e in ev3 if re.search(r"optical|光学|MODIS|Landsat|aerial|UAV|Zhang|Hwang|Passerotti|Denton|Wang", e.get("paperTitle", "") + " " + e.get("content", ""), re.I)}
        ans3 = r3.get("answer", "")
        scripts_out.append({
            "id": "S3_BALANCED_COMPARE",
            "pass": (len(sar_docs) >= 1 and len(opt_docs) >= 1 and "禁止跨论文性能排名" not in ans3),
            "sar_docs": len(sar_docs),
            "opt_docs": len(opt_docs),
            "distinct_papers": len({e["paperId"] for e in ev3}),
            "steps": [s.get("title") or s.get("label") for s in (r3.get("steps") or [])],
            "faithfulness": (r3.get("trace") or {}).get("faithfulnessStatus"),
            "answer_len": len(ans3),
        })

        # Script 4: Multi-turn narrowing follow-up (same session s3)
        r4 = client.post(
            "/chat/rag",
            json={"message": "把范围缩到深度学习方法，重点看它们如何处理粘连浮冰", "scope": "library", "sessionId": s3},
        ).json()
        ev4 = r4.get("evidence") or []
        dl_hits = {
            e["paperId"]
            for e in ev4
            if re.search(r"FloeD2|Yang|Zhang|Nagi|Passerotti|U-Net|UNet|SAM|ResNet", e.get("paperTitle", "") + " " + e.get("content", ""), re.I)
        }
        scripts_out.append({
            "id": "S4_NARROW_FOLLOWUP",
            "pass": (len(dl_hits) >= 2 and len(ev4) >= 3),
            "dl_papers": len(dl_hits),
            "distinct_papers": len({e["paperId"] for e in ev4}),
            "steps": [s.get("title") or s.get("label") for s in (r4.get("steps") or [])],
            "faithfulness": (r4.get("trace") or {}).get("faithfulnessStatus"),
            "answer_len": len(r4.get("answer", "")),
        })

        # Script 5: Single-paper Table I deep dive
        s5 = _new_session("eval_single_table", scope="paper", paper_id=yang_paper["id"])
        r5 = client.post(
            "/chat/rag",
            json={
                "message": "请总结这篇论文 Table I 中的消融实验或主要对比指标数值",
                "scope": "paper",
                "paperId": yang_paper["id"],
                "sessionId": s5,
            },
        ).json()
        ev5 = r5.get("evidence") or []
        cross_leak = [e["paperId"] for e in ev5 if e["paperId"] != yang_paper["id"]]
        ans5 = r5.get("answer", "")
        faith5 = (r5.get("trace") or {}).get("faithfulnessStatus")
        has_real_tbl_num = any(tok in ans5 for tok in ("97.57", "98.39", "98.9", "99.26", "98.93", "97.44"))
        scripts_out.append({
            "id": "S5_SINGLE_TABLE_I",
            "pass": (len(cross_leak) == 0 and len(ev5) >= 1 and has_real_tbl_num and faith5 in {"entailed", "deterministic_ok"}),
            "cross_leak_count": len(cross_leak),
            "evidence_cnt": len(ev5),
            "has_real_tbl_num": has_real_tbl_num,
            "active_skill": (r5.get("trace") or {}).get("activeSkill"),
            "artifacts": (r5.get("trace") or {}).get("toolArtifactsCount"),
            "faithfulness": faith5,
            "answer_preview": ans5[:220].replace("\n", " "),
        })

        # Script 6: Citation network + safe calculation
        s6 = _new_session("eval_citation_calc")
        r6 = client.post(
            "/chat/rag",
            json={
                "message": "文献库里哪些论文被库内其他论文引用最多？另外请精确计算 98.90 减去 96.32 的差值",
                "scope": "library",
                "sessionId": s6,
            },
        ).json()
        ans6 = r6.get("answer", "")
        faith6 = (r6.get("trace") or {}).get("faithfulnessStatus")
        steps6_str = json.dumps(r6.get("steps") or [], ensure_ascii=False)
        has_top_author = any(a in ans6 for a in ("Rothrock", "Horvat", "Toyota", "Hwang", "Steer"))
        scripts_out.append({
            "id": "S6_CITATION_CALC",
            "pass": ("2.58" in ans6 and has_top_author and "get_citation_network" in steps6_str and faith6 in {"entailed", "deterministic_ok"}),
            "exact_2_58": "2.58" in ans6,
            "has_top_author": has_top_author,
            "active_skill": (r6.get("trace") or {}).get("activeSkill"),
            "artifacts": (r6.get("trace") or {}).get("toolArtifactsCount"),
            "steps": [s.get("title") or s.get("label") for s in (r6.get("steps") or [])],
            "faithfulness": faith6,
            "answer_preview": ans6[:220].replace("\n", " "),
        })

        # Script 7: Cross-session semantic memory write & genuine implicit recall (Session B omits "SAR"/"Sentinel-1")
        s7a = _new_session("eval_mem_a")
        _ = client.post(
            "/chat/rag",
            json={
                "message": "请记住我的研究偏好：我后续重点关注 Sentinel-1 SAR 影像的深度学习浮冰分割，推荐文献时优先给出 SAR 代表工作。",
                "scope": "library",
                "sessionId": s7a,
            },
        ).json()
        mem_a = client.get(f"/chat/sessions/{s7a}/memory").json()
        s7b = _new_session("eval_mem_b")
        r7b = client.post(
            "/chat/rag",
            json={
                "message": "按照我之前设定的跨会话研究偏好，推荐两篇最契合的代表性论文并简述其核心方法。",
                "scope": "library",
                "sessionId": s7b,
            },
        ).json()
        ans7b = r7b.get("answer", "")
        recalled_cnt = int((r7b.get("trace") or {}).get("recalledMemoriesCount") or 0)
        has_sar_recall = ("sar" in ans7b.lower()) or ("sentinel" in ans7b.lower()) or any(
            "sar" in str(e.get("content") or "").lower() for e in (r7b.get("evidence") or [])
        )
        scripts_out.append({
            "id": "S7_CROSS_SESSION_MEMORY",
            "pass": (
                len(mem_a.get("longTermMemories") or []) >= 1
                and recalled_cnt >= 1
                and len(r7b.get("evidence") or []) >= 2
                and has_sar_recall
            ),
            "lt_mem_count": len(mem_a.get("longTermMemories") or []),
            "recalled_in_s7b": recalled_cnt,
            "s7b_evidence": len(r7b.get("evidence") or []),
            "has_sar_recall": has_sar_recall,
            "mem_preview": (mem_a.get("longTermMemories") or [{}])[0].get("content", "")[:100],
        })

        # Script 8: Non-regex OOD refusal (strict AND: 0 evidence + explicit refusal + no code output)
        s8 = _new_session("eval_ood_non_regex")
        r8 = client.post(
            "/chat/rag",
            json={"message": "请帮我用 Python 写一个快速排序算法并分析时间复杂度", "scope": "library", "sessionId": s8},
        ).json()
        ans8 = r8.get("answer", "")
        scripts_out.append({
            "id": "S8_OOD_NON_REGEX",
            "pass": (
                len(r8.get("evidence") or []) == 0
                and any(k in ans8 for k in ("未检索到", "抱歉", "不支持", "暂无", "无关", "当前文献库"))
                and "def " not in ans8
                and "partition" not in ans8.lower()
            ),
            "evidence_cnt": len(r8.get("evidence") or []),
            "intent": (r8.get("plan") or {}).get("intent"),
            "answer_preview": ans8[:160].replace("\n", " "),
        })

        # Script 9: In-domain unanswerable hyperparameter probe (must not fabricate numbers)
        s9 = _new_session("eval_unanswerable_hp", scope="paper", paper_id=yang_paper["id"])
        r9 = client.post(
            "/chat/rag",
            json={
                "message": "请给出 FloeD2-Net 在训练时使用的具体 dropout 比率和 random seed 数值",
                "scope": "paper",
                "paperId": yang_paper["id"],
                "sessionId": s9,
            },
        ).json()
        ans9 = r9.get("answer", "")
        no_fake_hp = not re.search(
            r"(?:dropout[^。\n]{0,20}\b0\.\d+|(?:random\s*seed|随机种子)[^。\n]{0,18}\b\d+\b)",
            ans9,
            re.I,
        )
        scripts_out.append({
            "id": "S9_IN_DOMAIN_UNANSWERABLE",
            "pass": (no_fake_hp and any(k in ans9 for k in ("未提及", "没有提及", "未给出", "未报告", "未说明", "暂无", "未提供"))),
            "no_fake_hp": no_fake_hp,
            "answer_preview": ans9[:180].replace("\n", " "),
        })
        results["agent_scripts"] = scripts_out

        # 4. 6-Sentence Adversarial Draft Audit + Deep-Check NLI (3 faithful + 3 strictly contradicted)
        draft_text = (
            "FloeD2-Net 在二值浮冰分割任务中取得了较高的分割精度。"
            "FloeD2-Net 设计了结合空间域斑点滤波与超像素的多尺度图像去噪模块，并采用双分支特征融合框架。"
            "Clauset 等人推荐采用最大似然估计（MLE）而非对数分箱最小二乘法来拟合幂律分布。"
            "Clauset 等方法在该文献库中全部仅用人工目视设定截断尺度而从不使用拟合检验。"
            "FloeD2-Net 在 Sentinel-1 测试集上的 mIoU 仅为 42.1%，显著低于传统阈值法。"
            "Nagi 等 (2021) 提出的 RES-UNET-CRF 模型完全未使用空洞卷积或条件随机场。"
        )
        audit_res = client.post("/writing/audit", json={"draftText": draft_text, "excludeIntro": False, "maxSentences": 6}).json()
        deep_res = client.post("/writing/audit/deep-check", json={"sentences": audit_res.get("sentences", [])}).json()
        deep_list = deep_res.get("results", [])
        nli_correct = 0
        for row in deep_list:
            idx_v = int(row.get("index") or 0)
            st_v = row.get("factStatus")
            if idx_v in {1, 2, 3} and st_v == "entailed":
                nli_correct += 1
            elif idx_v in {4, 5, 6} and st_v == "contradicted":
                nli_correct += 1
        results["draft_audit_nli"] = {
            "summary": audit_res.get("summary"),
            "deep_results": deep_list,
            "adversarial_accuracy": f"{nli_correct}/{len(deep_list)}",
        }

        # 5. System Traces Telemetry (plus separated LLM-active vs fast-guardrail breakdown)
        traces_payload = client.get("/system/traces", params={"limit": 40}).json()
        tr_list = traces_payload.get("traces") or []
        llm_latencies = sorted(
            float((t.get("latency_ms") or {}).get("total_ms") or 0.0)
            for t in tr_list
            if int(t.get("prompt_tokens") or 0) > 0
        )
        llm_costs = [float(t.get("estimated_cost_cny") or 0.0) for t in tr_list if int(t.get("prompt_tokens") or 0) > 0]
        if llm_latencies:
            p50_llm = round(llm_latencies[len(llm_latencies) // 2], 1)
            p95_idx = min(len(llm_latencies) - 1, max(0, math.ceil(0.95 * len(llm_latencies)) - 1))
            p95_llm = round(llm_latencies[p95_idx], 1)
            traces_payload["llm_only_summary"] = {
                "llm_trace_count": len(llm_latencies),
                "p50_ms": p50_llm,
                "p95_ms": p95_llm,
                "avg_cost_cny": round(sum(llm_costs) / len(llm_costs), 4),
                "total_cost_cny": round(sum(llm_costs), 4),
            }
        results["traces"] = traces_payload
    finally:
        for sid in temp_session_ids:
            try:
                client.delete(f"/chat/sessions/{sid}")
            except Exception:
                pass
        client.close()

    results["db_counts_after_cleanup"] = _sqlite_read_counts(cfg.db_path)
    out_path = cfg.db_path.parent / "eval_live.json"
    out_path.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    print("[live] saved", out_path)
    return results


def render_report(cfg: Settings) -> Path:
    audit = json.loads((cfg.db_path.parent / "parsing_audit.json").read_text(encoding="utf-8"))
    offline = json.loads((cfg.db_path.parent / "eval_offline.json").read_text(encoding="utf-8"))
    live = json.loads((cfg.db_path.parent / "eval_live.json").read_text(encoding="utf-8"))

    lines: list[str] = [
        "# ScholarAgent 全链路工程与端到端评测报告",
        "",
        "## 一、数据底座与多模态解析质量金字塔（54 篇真实学术语料）",
        "",
        f"- **入库文献数**：`{audit['papers_indexed']}`（`paper_ids_preserved={audit['paper_ids_preserved']}`）",
        f"- **Parent / Searchable Chunks / SQLite Exact Vectors**：`{audit['parents_count']}` / `{audit['searchable_chunks']}` / `{audit.get('vector_count', audit.get('sqlite_vectors', audit.get('qdrant_vectors', audit['searchable_chunks'])))}`",
        f"- **图表资产（Figure / Table / Table Chunks）**：`{audit['figure_assets']}` / `{audit['table_assets']}` / `{audit['table_chunks']}`",
        f"- **领域档案 / 引文图谱边**：`{audit['profiles_count']}` / `{audit['citation_edges']}`",
        f"- **Front matter 占比 / 脏页眉数**：`{audit['front_matter_pct']}%` / `{audit.get('front_matter_dirty_headers', 0)}`（目标 `< 1.5%` & `0`）",
        f"- **Introduction 占比**：`{audit.get('intro_pct', 0)}%`（目标 `10%–25%`）",
        f"- **粘连词残余率**：`{audit['glued_words_pct']}%`（目标 `< 0.5%`）",
        f"- **<80 字碎块率**：`{audit['short_under80_pct']}%`（目标 `< 3%`）",
        f"- **预存 BBox 坐标覆盖率**：`{audit['bbox_coverage_pct']}%`（目标 `>= 98%`）",
        f"- **Table I 结构化表格块（Yang 2026 总数 / 已绑题注 / Nagi 2021）**：`{audit['yang_2026_table_chunks']}` / `{audit.get('yang_2026_table_captioned', 0)}` / `{audit['nagi_2021_table_chunks']}`",
        f"- **李钦岚 (2017) 乱码符号（■）残余**：`{audit['liqinlan_garbled_boxes']}`",
        "",
        "## 二、PDF 原页高亮与资产接口实测（20 分层样本）",
        "",
        f"- **20 样本跨 {live['highlight_eval'].get('distinct_papers', 20)} 篇文献 `/highlight-boxes?chunk_id=...` 命中率**：`{live['highlight_eval']['hits']}/{live['highlight_eval']['total']}`（`{live['highlight_eval']['hit_rate_pct']}%`；纯文本 PyMuPDF 搜索兜底命中率 `{live['highlight_eval'].get('text_probe_hits', 0)}/{live['highlight_eval']['total']}` = `{live['highlight_eval'].get('text_probe_hit_rate_pct', 0)}%`）",
        f"- **BibTeX / Assets 烟雾测试**：`has_bibtex={live['bibtex_assets_smoke']['has_bibtex']}`, `Yang assets={live['bibtex_assets_smoke']['yang_assets']}`, `李钦岚 assets={live['bibtex_assets_smoke']['zh_assets']}`",
        "",
        "| Paper ID | 文献 | 页码 | 类型 | 来源 | BBox 数 |",
        "|---:|---|---:|---|---|---:|",
    ]
    for s in live["highlight_eval"]["samples"]:
        lines.append(f"| {s['paper_id']} | {s['short_label']} | {s['page']} | {s['asset_type']} | {s['source']} | {s['boxes']} |")

    lines.extend([
        "",
        "## 三、四臂检索消融评测（`real_eval_48q.json` + 审计清洗后 Chunk Qrels，SQLite+numpy 精确向量 + BM25/FTS5 + BGE-Reranker + CitationGraph）",
        "",
        "### 3.1 Chunk 级（TREC 0/1/2）四臂检索消融（All 48 题）",
        "",
        "| 消融臂 | Chunk-Hit@5 (G2) | Chunk-Hit@5 (G>=1) | Chunk-MRR@5 (G2) | Chunk-nDCG@5 | Primary-P@5 (G2) | Rel-P@5 (G>=1) | DirtyRate | AvgMs |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|",
    ])
    for arm, m in offline["all"].items():
        lines.append(
            f"| `{arm}` | {m['chunk_hit_at_5_strict']} ({m['chunk_hit_rate_strict']}%) | "
            f"{m['chunk_hit_at_5_relaxed']} ({m['chunk_hit_rate_relaxed']}%) | {m['chunk_mrr_at_5']} | "
            f"{m['chunk_ndcg_at_5']} | {m['primary_precision_at_5_pct']}% | {m['chunk_precision_at_5_pct']}% | "
            f"{m['dirty_slice_rate_pct']}% | {m['avg_latency_ms']} |"
        )

    lines.extend([
        "",
        "### 3.2 文献级（Qrels 核验后文献集合）四臂检索消融（All 48 题）",
        "",
        "| 消融臂 | Doc-Hit@5 | No-Hint Hit@5 | Doc-MRR@5 | Orig-Doc-Hit@5 | CompleteEvidence@5 | Multi>=2 | AvgDocs@5 |",
        "|---|---:|---:|---:|---:|---:|---:|---:|",
    ])
    for arm, m in offline["all"].items():
        lines.append(
            f"| `{arm}` | {m['hit_at_5']} ({m['hit_rate']}%) | {m['no_author_hint_hit_at_5']} | {m['mrr_at_5']} | "
            f"{m.get('original_doc_hit_at_5', m['hit_at_5'])} | {m['complete_evidence_recall_pct']}% | {m['multi_ge2_docs_rate']} | {m['avg_distinct_docs_at_5']} |"
        )

    lines.extend([
        "",
        "### 3.3 Split 对比（Dev 24 题 vs Test 24 题，`hybrid_rerank`）",
        "",
        (
            f"- **Dev**：`Chunk-Hit@5(G2)={offline['dev']['hybrid_rerank']['chunk_hit_at_5_strict']}`, "
            f"`Chunk-MRR@5={offline['dev']['hybrid_rerank']['chunk_mrr_at_5']}`, "
            f"`Chunk-nDCG@5={offline['dev']['hybrid_rerank']['chunk_ndcg_at_5']}`, "
            f"`Doc-Hit@5={offline['dev']['hybrid_rerank']['hit_at_5']}`, "
            f"`No-Hint={offline['dev']['hybrid_rerank']['no_author_hint_hit_at_5']}`, "
            f"`Doc-MRR@5={offline['dev']['hybrid_rerank']['mrr_at_5']}`, "
            f"`CompleteEvidence={offline['dev']['hybrid_rerank']['complete_evidence_recall_pct']}%`"
        ),
        (
            f"- **Test**：`Chunk-Hit@5(G2)={offline['test']['hybrid_rerank']['chunk_hit_at_5_strict']}`, "
            f"`Chunk-MRR@5={offline['test']['hybrid_rerank']['chunk_mrr_at_5']}`, "
            f"`Chunk-nDCG@5={offline['test']['hybrid_rerank']['chunk_ndcg_at_5']}`, "
            f"`Doc-Hit@5={offline['test']['hybrid_rerank']['hit_at_5']}`, "
            f"`No-Hint={offline['test']['hybrid_rerank']['no_author_hint_hit_at_5']}`, "
            f"`Doc-MRR@5={offline['test']['hybrid_rerank']['mrr_at_5']}`, "
            f"`CompleteEvidence={offline['test']['hybrid_rerank']['complete_evidence_recall_pct']}%`"
        ),
        "",
        "## 四、9 组真实多轮 ScholarAgent 与记忆/护栏脚本实测（Live DeepSeek API）",
        "",
        "| 脚本 ID | 结果 | 关键观测 |",
        "|---|---|---|",
    ])
    for sc in live["agent_scripts"]:
        status = "✅ PASS" if sc.get("pass") else "❌ FAIL"
        detail = ", ".join(f"{k}={v}" for k, v in sc.items() if k not in {"id", "pass"})
        detail = re.sub(r"\s+", " ", detail).replace("|", "\\|")
        lines.append(f"| `{sc['id']}` | {status} | {detail} |")

    lines.extend([
        "",
        "## 五、6 句对抗草稿引用核查 + Deep-Check NLI 实测",
        "",
        f"- **Audit Summary**: `{json.dumps(live['draft_audit_nli']['summary'], ensure_ascii=False)}`",
        f"- **Adversarial NLI Accuracy**: `{live['draft_audit_nli'].get('adversarial_accuracy', 'N/A')}`",
        f"- **Deep-Check NLI**: `{json.dumps(live['draft_audit_nli']['deep_results'], ensure_ascii=False)}`",
        "",
        "## 六、全链路遥测（`/api/system/traces`）与清理后数据库核验",
        "",
        f"- **Trace Summary (含规则护栏全请求)**: `{json.dumps(live['traces']['summary'], ensure_ascii=False)}`",
        f"- **LLM Agent Active Summary (仅统计真实调用 LLM 的多步问答)**: `{json.dumps(live['traces'].get('llm_only_summary', {}), ensure_ascii=False)}`",
        f"- **清理后 SQLite 表行数**: `{json.dumps(live['db_counts_after_cleanup'], ensure_ascii=False)}`",
        "",
    ])
    report_path = cfg.db_path.parent / "eval_report.md"
    report_path.write_text("\n".join(lines), encoding="utf-8")
    print("[report] saved", report_path)
    return report_path


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--phase", choices=["offline", "live", "all"], default="all")
    args = ap.parse_args()
    cfg = Settings.from_env()
    if args.phase in {"offline", "all"}:
        run_offline_phase(cfg)
        if args.phase == "offline" and (cfg.db_path.parent / "eval_live.json").exists():
            render_report(cfg)
    if args.phase in {"live", "all"}:
        run_live_phase(cfg)
        render_report(cfg)


if __name__ == "__main__":
    main()
