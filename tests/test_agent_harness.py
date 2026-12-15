"""Comprehensive contract tests for ScholarAgent (parsing hygiene, skills/result store/control tools, memory & budgets)."""

from __future__ import annotations

import asyncio
import json
import sqlite3
from pathlib import Path

from scholar_rag.cleaning import clean_academic_text
from scholar_rag.db import ScholarDB
from scholar_rag.embeddings import DeterministicTestEmbedder, LexicalTestReranker
from scholar_rag.graph_agent.contracts import HarnessConfig, ToolResult, compact_scratch_messages, compact_tool_message
from scholar_rag.graph_agent.faithfulness import verify_faithfulness
from scholar_rag.graph_agent.graph import ScholarLangGraphAgent
from scholar_rag.graph_agent.result_store import ResultStore
from scholar_rag.graph_agent.skill_loader import ALLOWED_SKILLS, SkillLoader
from scholar_rag.graph_agent.tools import ScholarToolRuntime
from scholar_rag.parsing.docling_parser import _classify_heading, _is_pure_front_header, fix_glued_words
from scholar_rag.retrieval import HybridAcademicRetriever
from scholar_rag.citation_graph import CitationGraph
from scholar_rag.services.memory_service import (
    SessionMemoryService,
    TokenBudget,
    allocate_context_budget,
    is_safe_memory_candidate,
)


def test_phase_a_cleaning_heading_exit_and_retrieval_ablation(tmp_path: Path):
    # 1. No artificial English short-word glue across line breaks
    cleaned, _ = clean_academic_text("methods in\nthe Arctic and of\nthe ocean to\nunderstand floes")
    fixed = fix_glued_words(cleaned)
    assert "inthe" not in fixed and "ofthe" not in fixed and "tounderstand" not in fixed

    # 2. Abstract. period + numbered Introduction exit + pure front header detection
    sec_abs = _classify_heading("Abstract. Sea ice floes are modeled here.", True)
    assert sec_abs is not None and sec_abs[0] == "Abstract"
    sec_exit = _classify_heading("2 Model description and setup", True, cur_section="Introduction")
    assert sec_exit is not None and sec_exit[0] == "Methods"
    assert _is_pure_front_header("1Department of Physics, University of Polar, e-mail: a@b.edu, CC Attribution 4.0")

    # 3. hybrid_rrf skips reranker & retrieve() preserves descending score order (no LITM mutation)
    class _SpyReranker(LexicalTestReranker):
        calls = 0

        def score(self, query: str, passages: list[str], batch_size: int = 16) -> list[float]:
            self.calls += 1
            return super().score(query, passages, batch_size=batch_size)

    db = ScholarDB(tmp_path / "r.db")
    db.init_schema()
    emb = DeterministicTestEmbedder()
    spy = _SpyReranker()
    texts = [
        "FloeD2-Net Sentinel-1 SAR segmentation achieves 97.57% IoU.",
        "MODIS optical floe size distribution power law fitting.",
        "Wave breakup in marginal ice zone parameterization CICE.",
        "Watershed segmentation post-processing convexity threshold.",
    ]
    vecs = emb.encode_texts(texts)
    for i, t in enumerate(texts):
        db.upsert_paper_and_chunks(
            {
                "doc_id": f"d{i}",
                "filename": f"Paper{i} - 2024 - T{i}.pdf",
                "rel_path": f"01/p{i}.pdf",
                "category": "01_Core",
                "category_label": "遥感",
                "title": f"Title {i}",
                "authors": f"Auth{i}",
                "year": 2024,
                "year_label": "2024",
                "short_label": f"Auth{i} (2024)",
                "language": "en",
                "page_count": 6,
                "file_size_bytes": 500,
                "sha256": f"sha{i}",
            },
            [{"chunk_id": f"c{i}", "page_num": 1, "page_start": 1, "page_end": 1, "chunk_index": 0, "language": "en", "section": "Methods", "text": t, "embedding": vecs[i]}],
        )
    chunks, vmat = db.load_all_chunks_with_papers()
    ret = HybridAcademicRetriever(chunks=chunks, vectors=vmat, embedder=emb, reranker=spy, rerank_threshold=0.01)

    res_rrf = ret.retrieve("Sentinel-1 SAR FloeD2-Net", top_k=4, mode="hybrid_rrf", score_threshold=0.01)
    assert spy.calls == 0 and len(res_rrf.hits) >= 2

    res_rerank = ret.retrieve("Sentinel-1 SAR FloeD2-Net", top_k=4, mode="hybrid_rerank", score_threshold=0.01)
    assert spy.calls >= 1
    scores = [h.final_score for h in res_rerank.hits]
    assert scores == sorted(scores, reverse=True)


def test_phase_b_skills_result_store_control_tools_and_artifacts_closure(tmp_path: Path):
    loader = SkillLoader()
    cat = loader.list_catalog()
    assert {s["name"] for s in cat} == set(ALLOWED_SKILLS)
    sk = loader.load("single-paper-audit")
    assert sk.contract.faithfulness_mode == "strict_numeric_nli"
    assert "inspect_asset" in sk.contract.required_before_synthesis

    # ResultStore pagination & compaction
    rs = ResultStore()
    rec = rs.save(tool_name="inspect_asset", summary="Table I", data={"assets": [{"i": k} for k in range(8)]}, promote_to_synthesis=True)
    sl = rs.read_slice(rec.result_ref, offset=2, limit=3)
    assert sl["found"] and len(sl["items"]) == 3 and sl["items"][0]["i"] == 2

    big_res = ToolResult(ok=True, tool_name="inspect_asset", result_ref=rec.result_ref, preview="Table I", data={"assets": [{"markdown_content": "x" * 2000} for _ in range(4)]})
    comp_str = compact_tool_message(big_res, max_chars=900, preview_items=1)
    assert len(comp_str) <= 950 and rec.result_ref in comp_str

    scratch = [
        {"role": "assistant", "content": "", "tool_calls": [{"id": "1"}]},
        {"role": "tool", "tool_call_id": "1", "content": json.dumps({"ok": True, "tool_name": "filter_papers", "result_ref": "ref_0001", "preview": "ok", "data": {"x": "y" * 2500}})},
        {"role": "assistant", "content": "", "tool_calls": [{"id": "2"}]},
        {"role": "tool", "tool_call_id": "2", "content": json.dumps({"ok": False, "tool_name": "search_evidence", "error_message": "must keep"})},
        {"role": "assistant", "content": "", "tool_calls": [{"id": "3"}]},
        {"role": "tool", "tool_call_id": "3", "content": json.dumps({"ok": True, "tool_name": "safe_calculate", "result_ref": "ref_0002", "preview": "2.58"})},
    ]
    compacted_sc = compact_scratch_messages(scratch, keep_recent_batches=1, max_chars=800)
    assert json.loads(compacted_sc[1]["content"]).get("compacted") is True
    assert "must keep" in compacted_sc[3]["content"]

    # Build minimal DB + CitationGraph + Agent
    db = ScholarDB(tmp_path / "b.db")
    db.init_schema()
    emb = DeterministicTestEmbedder()
    rer = LexicalTestReranker()
    vecs = emb.encode_texts(["Yang 2026 Table I binary mIoU 98.90 vs 96.32", "Cited seminal Rothrock 1984"])
    db.upsert_paper_and_chunks(
        {"doc_id": "d_yang", "filename": "Yang - 2026 - FloeD2-Net.pdf", "rel_path": "01/y.pdf", "category": "01_Core", "category_label": "RS", "title": "FloeD2-Net", "authors": "Yang", "year": 2026, "year_label": "2026", "short_label": "Yang (2026)", "language": "en", "page_count": 10, "file_size_bytes": 100, "sha256": "sy"},
        [{"chunk_id": "cy1", "page_num": 7, "page_start": 7, "page_end": 7, "chunk_index": 0, "language": "en", "section": "Results", "text": "Yang binary evaluation results.", "embedding": vecs[0]}],
        assets=[{"asset_id": "a_t1", "asset_type": "table", "label": "Table I", "caption": "Table I Binary ablation", "page_num": 7, "markdown_content": "| Model | mIoU |\n| --- | --- |\n| FloeD2-Net | 98.90 |\n| Baseline | 96.32 |"}],
    )
    db.upsert_paper_and_chunks(
        {"doc_id": "d_roth", "filename": "Rothrock - 1984 - FSD.pdf", "rel_path": "02/r.pdf", "category": "02_Theory", "category_label": "Theory", "title": "FSD", "authors": "Rothrock", "year": 1984, "year_label": "1984", "short_label": "Rothrock (1984)", "language": "en", "page_count": 12, "file_size_bytes": 100, "sha256": "sr"},
        [{"chunk_id": "cr1", "page_num": 1, "page_start": 1, "page_end": 1, "chunk_index": 0, "language": "en", "section": "Methods", "text": "Rothrock 1984 seminal floe size distribution.", "embedding": vecs[1]}],
    )
    db.upsert_paper_citations([{"src_doc_id": "d_yang", "dst_doc_id": "d_roth", "raw_ref": "Rothrock 1984", "match_type": "author_year"}])

    chunks, vmat = db.load_all_chunks_with_papers()
    cg = CitationGraph(db.list_paper_citations(), {p["doc_id"]: p for p in db.list_papers()})
    ret = HybridAcademicRetriever(chunks=chunks, vectors=vmat, embedder=emb, reranker=rer, rerank_threshold=0.01, db=db, citation_graph=cg)
    agent = ScholarLangGraphAgent(db=db, retriever=ret, citation_graph=cg, llm_mode="offline_mock", harness_config=HarnessConfig(), skill_loader=loader)

    # Single-paper Table I audit promotes inspect_asset table into hits + tool_artifacts
    prep_tbl = asyncio.run(agent.prepare_evidence(query="总结 Table I 消融实验数值", scope="paper", pinned_paper_id=1))
    assert prep_tbl["state"] == "ANSWER"
    assert prep_tbl["active_skill"] == "single-paper-audit"
    assert any("98.90" in h.text for h in prep_tbl["hits"])
    assert any(a["tool_name"] == "inspect_asset" for a in prep_tbl["tool_artifacts"])

    # Synthesis messages contain Tool Artifacts AND faithfulness accepts artifact numbers
    msgs = agent.build_synthesis_messages(
        query="总结 Table I 数值",
        hits=prep_tbl["hits"],
        ranking_pressure="none",
        tool_artifacts=prep_tbl["tool_artifacts"],
        active_skill=prep_tbl["active_skill"],
    )
    assert "已核验工具产物" in msgs[-1]["content"] and "98.90" in msgs[-1]["content"]

    # Citation lineage + safe_calculate closes S6 cleanly
    prep_cite = asyncio.run(agent.prepare_evidence(query="文献库里哪些论文被库内其他论文引用最多？请精确计算 98.90 减去 96.32"))
    assert prep_cite["state"] == "ANSWER"
    assert prep_cite["active_skill"] == "citation-lineage"
    assert any(a["tool_name"] == "get_citation_network" and a["data"]["top_cited"][0]["doc_id"] == "d_roth" for a in prep_cite["tool_artifacts"])
    assert any(a["tool_name"] == "safe_calculate" and a["data"]["value"] == "2.58" for a in prep_cite["tool_artifacts"])

    # Faithfulness verification checks citations cleanly
    st, warns = asyncio.run(
        verify_faithfulness(
            query="Citation rank",
            answer_md="Rothrock (1984) 被引用最多，差值为 2.58 [1]。",
            evidence_items=[{"paperTitle": "Rothrock", "content": "Rothrock 1984"}],
            ranking_pressure="none",
            llm_mode="offline_mock",
            live_llm=None,
            tool_artifacts=prep_cite["tool_artifacts"],
        )
    )
    assert st == "deterministic_ok" and warns == []

    # Control tools: exclusive batch guard + single clarification stop + timeout circuit breaker
    ctrl_rt = ScholarToolRuntime(db=db, retriever=ret, citation_graph=cg)
    r_clar = ctrl_rt.execute("request_clarification", {"question": "请指定研究方向", "options": ["SAR", "光学"]})
    assert r_clar.ok and ctrl_rt.control_action and ctrl_rt.control_action["type"] == "CLARIFY"
    r_ref = ctrl_rt.execute("report_insufficient_data", {"reason": "库内无相关极冠参数"})
    assert r_ref.ok and ctrl_rt.control_action and ctrl_rt.control_action["type"] == "REFUSE"

    # Mixed control batch & timeout test via live-mock LLM stub
    class _MockToolLLM:
        api_key = "mock"
        def __init__(self, seq):
            self.seq = list(seq)
            self.i = 0
        async def complete_with_tools(self, *args, **kwargs):
            res = self.seq[min(self.i, len(self.seq) - 1)]
            self.i += 1
            return res

    mixed_llm = _MockToolLLM([
        {"content": "", "tool_calls": [
            {"id": "1", "function": {"name": "request_clarification", "arguments": '{"question": "q"}'}},
            {"id": "2", "function": {"name": "filter_papers", "arguments": '{}'}},
        ]},
        {"content": "", "tool_calls": [
            {"id": "3", "function": {"name": "request_clarification", "arguments": '{"question": "请聚焦研究区域", "options": ["波弗特海", "楚科奇海"]}'}},
        ]},
    ])
    agent_ctrl = ScholarLangGraphAgent(
        db=db, retriever=ret, citation_graph=cg, llm_mode="live", live_llm=mixed_llm,
        harness_config=HarnessConfig(max_tool_rounds=3), skill_loader=loader,
    )
    prep_ctrl = asyncio.run(agent_ctrl.prepare_evidence(query="比较海冰分布变化特征（具体情况）"))
    assert prep_ctrl["state"] == "CLARIFY"
    assert "拒绝控制工具" in json.dumps(prep_ctrl["steps"], ensure_ascii=False)
    assert "波弗特海" in prep_ctrl["answer_md"]

    # Timeout guard trips cleanly without crashing
    orig_exec = ScholarToolRuntime.execute
    def _slow_exec(self_rt, name, args, **kw):
        import time
        time.sleep(0.15)
        return orig_exec(self_rt, name, args, **kw)
    ScholarToolRuntime.execute = _slow_exec
    try:
        slow_llm = _MockToolLLM([
            {"content": "", "tool_calls": [{"id": "t1", "function": {"name": "filter_papers", "arguments": "{}"}}]},
            {"content": "", "tool_calls": [{"id": "t2", "function": {"name": "filter_papers", "arguments": "{}"}}]},
        ])
        agent_to = ScholarLangGraphAgent(
            db=db, retriever=ret, citation_graph=cg, llm_mode="live", live_llm=slow_llm,
            harness_config=HarnessConfig(max_tool_rounds=3, tool_timeout_seconds=0.05, max_tool_error_retries=2),
            skill_loader=loader,
        )
        prep_to = asyncio.run(agent_to.prepare_evidence(query="测试工具超时熔断"))
        assert prep_to["state"] in {"ANSWER", "REFUSE"}
    finally:
        ScholarToolRuntime.execute = orig_exec

    # Self-correction loop in run_full_graph triggers revise node once when out-of-bounds citation appears
    async def _bad_stream(**_kw):
        yield {"type": "token", "text": "错误越界引用示例 [99] 与有效引用 [1]。"}

    orig_stream = agent.stream_answer
    agent.stream_answer = _bad_stream  # type: ignore[method-assign]
    try:
        full_rev = asyncio.run(agent.run_full_graph(query="总结 Table I 消融实验数值", scope="paper", pinned_paper_id=1))
        assert full_rev["state"] == "ANSWER"
        assert full_rev["revise_attempts"] == 1
        assert "[99]" not in full_rev["answer_md"].splitlines()[0]
        assert "[1]" in full_rev["answer_md"].splitlines()[0]
        assert any(s.get("stage") == "revise" for s in full_rev["steps"])
    finally:
        agent.stream_answer = orig_stream  # type: ignore[method-assign]


def test_phase_c_memory_security_cross_session_recall_and_token_budget(tmp_path: Path):
    # 1. Security & low-value gates
    assert not is_safe_memory_candidate("Bearer eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0NSJ9.signature123456")[0]
    assert not is_safe_memory_candidate("sk-proj-abc1234567890xyz")[0]
    assert not is_safe_memory_candidate("contact me at user@example.com")[0]
    assert not is_safe_memory_candidate("你好！")[0]
    assert not is_safe_memory_candidate("方法对比见 [1][2][3][4]")[0]
    assert is_safe_memory_candidate("用户偏好：优先对比深度学习方法并输出 GB/T 7714 格式")[0]

    # 2. Cross-session vector recall & completed-only write gate
    db = ScholarDB(tmp_path / "m.db")
    db.init_schema()
    emb = DeterministicTestEmbedder()
    mem = SessionMemoryService(db, embedder=emb)
    with db.connection(write=True) as conn:
        conn.execute("INSERT INTO pa_chat_sessions (id, title, scope, created_at, updated_at) VALUES (1, 'S1', 'library', '2026-12-14', '2026-12-14');")
        conn.execute("INSERT INTO pa_chat_sessions (id, title, scope, created_at, updated_at) VALUES (2, 'S2', 'library', '2026-12-14', '2026-12-14');")

    # Failed/refused turn (completed=False) writes nothing
    mem.update(1, user_query="我以后偏好使用 SAR Sentinel-1 深度学习方法对比", intent="refuse", active_paper_ids=[1], active_topic="SAR", completed=False)
    assert mem.load(1)["long_term"] == []

    # Completed turn persists into both pa_session_memories & pa_memories with vector embedding
    mem.update(1, user_query="我以后偏好使用 SAR Sentinel-1 深度学习方法对比并聚焦粘连浮冰", intent="balanced_compare", active_paper_ids=[1, 2], active_topic="SAR 深度学习", completed=True)
    loaded_1 = mem.load(1)
    assert len(loaded_1["long_term"]) >= 1
    assert loaded_1["long_term"][0]["reason"]

    # Recall from Session 2 finds Session 1 preference
    recalled = mem.recall_cross_session("继续研究 SAR Sentinel-1 深度学习粘连浮冰", current_session_id=2, scope="library", limit=3)
    assert len(recalled) >= 1 and recalled[0]["session_id"] == 1

    # TokenBudget packs prompt cleanly without mutating external items
    packed = allocate_context_budget(
        system_prompt="SYS" * 20,
        memory_lines=["pref1", "pref2"],
        evidence_blocks=["E1 " + ("a" * 500), "E2 " + ("b" * 500)],
        artifact_blocks=["ART " + ("c" * 300)],
        history=[{"role": "user", "content": "q" * 200}],
        budget=TokenBudget(system_chars=40, memory_chars=50, evidence_and_artifacts_chars=800, history_chars=120),
    )
    assert len(packed["system"]) == 40
    assert packed["artifact_blocks"] and packed["evidence_blocks"]
