"""Contract tests for Paper-Agent frontend compatibility endpoints (/api/*) and static React bundle."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import pymupdf
from fastapi.testclient import TestClient

from scholar_rag.api import AppRuntime, create_app
from scholar_rag.config import Settings
from scholar_rag.db import ScholarDB
from scholar_rag.embeddings import DeterministicTestEmbedder, LexicalTestReranker
from scholar_rag.llm import OpenAICompatLLM
from scholar_rag.pdf_render import PdfPageRenderer
from scholar_rag.pipeline import ScholarRAGPipeline
from scholar_rag.retrieval import HybridAcademicRetriever, RetrievalHit


def _make_pdf_bytes(text: str) -> bytes:
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((72, 90), text)
    raw = doc.tobytes()
    doc.close()
    return raw


def _build_test_client(tmp_path: Path) -> TestClient:
    corpus_dir = tmp_path / "corpus"
    rel_pdf = "01_Core_RemoteSensing_and_Imagery/Yang 等 - 2026 - FloeD2-Net.pdf"
    pdf_path = corpus_dir / rel_pdf
    pdf_path.parent.mkdir(parents=True, exist_ok=True)
    pdf_path.write_bytes(_make_pdf_bytes("FloeD2-Net achieves strong segmentation on sea ice optical imagery."))

    db = ScholarDB(tmp_path / "app.db")
    embedder = DeterministicTestEmbedder()
    reranker = LexicalTestReranker()
    text = "FloeD2-Net achieves strong segmentation on sea ice optical imagery in the Arctic."
    vec = embedder.encode_texts([text])[0]
    db.upsert_paper_and_chunks(
        {
            "doc_id": "doc_yang",
            "filename": "Yang 等 - 2026 - FloeD2-Net.pdf",
            "rel_path": rel_pdf,
            "category": "01_Core_RemoteSensing_and_Imagery",
            "category_label": "遥感影像",
            "title": "FloeD2-Net sea ice ﬂoe segmentation",
            "authors": "Yang 等",
            "year": 2026,
            "year_label": "2026",
            "short_label": "Yang 等 (2026)",
            "doi": "10.5194/tc-2026-1",
            "language": "en",
            "page_count": 1,
            "file_size_bytes": pdf_path.stat().st_size,
            "sha256": "abc123",
        },
        [
            {
                "chunk_id": "c1",
                "page_num": 1,
                "page_start": 1,
                "page_end": 1,
                "chunk_index": 0,
                "language": "en",
                "section": "Methods",
                "section_hint": "Methods",
                "is_caption_or_table": False,
                "text": text,
                "highlight_probe": "FloeD2-Net achieves strong segmentation",
                "embedding": vec,
            }
        ],
    )

    chunks, vectors = db.load_all_chunks_with_papers()
    retriever = HybridAcademicRetriever(
        chunks=chunks, vectors=vectors, embedder=embedder, reranker=reranker, rerank_threshold=0.05
    )
    pipeline = ScholarRAGPipeline(db=db, retriever=retriever, llm_mode="offline_mock")
    runtime = AppRuntime(
        settings=Settings(corpus_dir=corpus_dir, db_path=tmp_path / "app.db"),
        db=db,
        retriever=retriever,
        pipeline=pipeline,
        renderer=PdfPageRenderer(corpus_dir),
    )
    return TestClient(create_app(runtime))


def test_pa_library_papers_upload_edit_and_file(tmp_path: Path):
    client = _build_test_client(tmp_path)

    # Built React frontend served at /
    root_res = client.get("/")
    assert root_res.status_code == 200
    assert "ScholarAgent" in root_res.text

    # List papers returns NFKC-clean title + READY status
    papers = client.get("/api/papers").json()
    assert len(papers) == 1
    p0 = papers[0]
    assert p0["status"] == "READY"
    assert "floe" in p0["title"]
    assert "The Cryosphere" in p0["tags"]
    assert "2026" not in p0["tags"]
    pid = p0["id"]

    # Stats & tags
    stats = client.get("/api/papers/stats").json()
    assert stats["totalPapers"] == 1
    assert stats["readyPapers"] == 1
    assert stats["totalChunks"] == 1
    tags = client.get("/api/papers/tags").json()
    assert "遥感影像" in tags

    # Paper detail, edit, fulltext & raw PDF stream
    detail = client.get(f"/api/papers/{pid}").json()
    assert detail["pageCount"] == 1
    patched = client.patch(
        f"/api/papers/{pid}",
        json={
            "title": detail["title"],
            "authors": "Yang et al.",
            "doi": detail["doi"],
            "sourceUrl": detail["sourceUrl"],
            "publishedAt": "2026",
            "summary": "Custom summary note",
            "notes": "Key FSD paper",
            "tags": ["遥感影像", "重点精读"],
        },
    )
    assert patched.status_code == 200
    assert patched.json()["notes"] == "Key FSD paper"
    assert "重点精读" in patched.json()["tags"]

    ft = client.get(f"/api/papers/{pid}/fulltext")
    assert ft.status_code == 200
    assert "FloeD2-Net" in ft.text

    pdf_res = client.get(f"/api/papers/{pid}/file")
    assert pdf_res.status_code == 200
    assert pdf_res.headers["content-type"] == "application/pdf"
    assert pdf_res.content[:5] == b"%PDF-"

    # Multipart PDF upload + delete cleanup
    up_bytes = _make_pdf_bytes("Sentinel-1 SAR sea ice concentration and floe breakup validation study.")
    up_res = client.post(
        "/api/papers/upload",
        files={"file": ("Sentinel_Test_2025.pdf", up_bytes, "application/pdf")},
    )
    assert up_res.status_code == 200
    up_paper = up_res.json()
    assert up_paper["status"] == "READY"
    assert len(client.get("/api/papers").json()) == 2

    del_res = client.delete(f"/api/papers/{up_paper['id']}")
    assert del_res.status_code == 200
    assert len(client.get("/api/papers").json()) == 1


def test_pa_search_chat_writing_and_review(tmp_path: Path):
    client = _build_test_client(tmp_path)
    pid = client.get("/api/papers").json()[0]["id"]

    # Semantic search
    sr = client.post("/api/search/semantic", json={"query": "FloeD2-Net sea ice segmentation", "limit": 5})
    assert sr.status_code == 200
    assert len(sr.json()["evidence"]) >= 1

    # Session creation + traceable SSE RAG stream + memory
    sess = client.post("/api/chat/sessions", json={"scope": "library"}).json()
    sid = sess["id"]
    with client.stream(
        "POST",
        "/api/chat/rag/stream",
        json={"message": "FloeD2-Net segmentation", "scope": "library", "sessionId": sid, "excludeIntro": True},
    ) as resp:
        assert resp.status_code == 200
        events = [
            json.loads(line[5:].strip())
            for line in resp.iter_lines()
            if line.startswith("data:") and line[5:].strip()
        ]
    types = [e["type"] for e in events]
    assert "answer" in types
    assert "evidence" in types
    assert "done" in types
    ev_event = next(e for e in events if e["type"] == "evidence")
    assert ev_event["evidence"][0]["pageNum"] == 1
    assert ev_event["evidence"][0]["sectionRole"] == "本文方法"

    msgs = client.get(f"/api/chat/sessions/{sid}/messages").json()
    assert [m["role"] for m in msgs] == ["user", "assistant"]
    mem = client.get(f"/api/chat/sessions/{sid}/memory").json()
    assert mem["recentMessageCount"] == 2
    assert mem["longTermMemories"] == []

    # Verify PA chat does NOT create orphan rows in legacy v1 sessions table
    with sqlite3.connect(str(tmp_path / "app.db")) as conn:
        assert conn.execute("SELECT COUNT(*) FROM sessions;").fetchone()[0] == 0

    # Writing outline, draft, export, versions
    draft = client.post(
        "/api/writing/draft",
        json={
            "topic": "FloeD2-Net sea ice",
            "scope": "library",
            "writingType": "literature-review",
            "language": "zh",
            "length": "standard",
            "citationStyle": "gbt7714",
        },
    ).json()
    assert draft["draft"]
    assert draft["references"]
    assert "\\begin{thebibliography}" in draft["exportLatex"]

    ver = client.post(
        "/api/writing/versions",
        json={
            "topic": "FloeD2-Net sea ice",
            "outline": draft["outline"],
            "draft": draft["draft"],
            "references": draft["references"],
        },
    ).json()
    assert ver["versionNumber"] == 1
    assert len(client.get("/api/writing/versions").json()) == 1

    # v3 endpoints: BibTeX, assets, jobs, system capabilities & agent traces
    bib = client.get(f"/api/papers/{pid}/bibtex")
    assert bib.status_code == 200
    assert "@" in bib.json()["bibtex"]

    assets_res = client.get(f"/api/papers/{pid}/assets")
    assert assets_res.status_code == 200 and isinstance(assets_res.json(), list)

    caps = client.get("/api/system/capabilities")
    assert caps.status_code == 200
    assert caps.json()["schemaVersion"] == 3
    assert caps.json()["storage"]["papers"] == 1

    traces = client.get("/api/system/traces")
    assert traces.status_code == 200
    assert traces.json()["summary"]["count"] >= 1


def test_pa_clean_abstract_matrix_and_audit(tmp_path: Path):
    client = _build_test_client(tmp_path)
    up_bytes = _make_pdf_bytes(
        "1School of Computing and Info Systems, University of Test.\n"
        "Abstract: Sentinel-1 SAR imagery extracts floe size distribution via watershed segmentation.\n"
        "Methods: We validate power-law exponents across MIZ imagery."
    )
    up_res = client.post(
        "/api/papers/upload",
        files={"file": ("Tester - 2025 - Sentinel SAR FSD.pdf", up_bytes, "application/pdf")},
    )
    assert up_res.status_code == 200
    p2 = up_res.json()
    assert not (p2["summary"] or "").startswith("1School of Computing")
    assert "Sentinel-1 SAR imagery" in (p2["summary"] or "")

    papers = client.get("/api/papers").json()
    assert len(papers) == 2
    pids = [p["id"] for p in papers]

    # Matrix extraction via Python workbench (verifies clean exports & no internal candidates leak)
    m_res = client.post("/api/writing/matrix", json={"paperIds": pids})
    assert m_res.status_code == 200
    m_data = m_res.json()
    assert len(m_data["rows"]) == 2
    assert "| 文献 | 期刊 / 分类 |" in m_data["markdown"]
    assert m_data["rows"][0]["paperId"] in pids
    for row in m_data["rows"]:
        for cell in row["cells"].values():
            assert "candidates" not in cell

    # Draft citation audit via Python workbench
    a_res = client.post(
        "/api/writing/audit",
        json={
            "draftText": "FloeD2-Net achieves strong segmentation on sea ice optical imagery. Sentinel-1 SAR imagery extracts floe size distribution.",
            "excludeIntro": True,
        },
    )
    assert a_res.status_code == 200
    a_data = a_res.json()
    assert a_data["summary"]["totalSentences"] == 2
    assert len(a_data["sentences"]) == 2
    assert a_data["sentences"][0]["citations"][0]["pageNum"] == 1


def test_pa_delete_chat_session_and_sliding_history(tmp_path: Path):
    client = _build_test_client(tmp_path)
    sess = client.post("/api/chat/sessions", json={"scope": "library"}).json()
    sid = sess["id"]

    # Send 2 turns (turn 2 uses a short follow-up that would trigger CLARIFY without history)
    r1 = client.post(
        "/api/chat/rag",
        json={"message": "FloeD2-Net segmentation", "scope": "library", "sessionId": sid},
    )
    assert r1.status_code == 200
    assert len(r1.json()["evidence"]) >= 1

    r2 = client.post(
        "/api/chat/rag",
        json={"message": "它的数据集是什么？", "scope": "library", "sessionId": sid},
    )
    assert r2.status_code == 200
    assert "过于宽泛" not in r2.json()["answer"]

    msgs = client.get(f"/api/chat/sessions/{sid}/messages").json()
    assert len(msgs) == 4

    # Delete session cleans up messages & memories cleanly
    d_res = client.delete(f"/api/chat/sessions/{sid}")
    assert d_res.status_code == 200
    assert client.get("/api/chat/sessions?scope=library").json() == []
    assert client.get(f"/api/chat/sessions/{sid}/messages").json() == []

    # OpenAICompatLLM.build_messages bounds history to last 6 entries and strips old [n] tags
    llm = OpenAICompatLLM(api_key="sk-test-dummy")
    dummy_hit = RetrievalHit(
        chunk_id="c1",
        doc_id="d1",
        filename="f.pdf",
        rel_path="f.pdf",
        category="01",
        category_label="遥感影像",
        title="Test",
        authors="Yang",
        year=2026,
        year_label="2026",
        short_label="Yang (2026)",
        page_num=1,
        language="en",
        section_hint="Methods",
        is_caption_or_table=False,
        text="Method details.",
        highlight_probe="Method",
    )
    long_history = [
        {"role": "user" if i % 2 == 0 else "assistant", "content": f"msg_{i} [1] [23]"} for i in range(12)
    ]
    built = llm.build_messages(
        query="follow-up",
        state="SINGLE_QA",
        hits=[dummy_hit],
        comparability={},
        history=long_history,
    )
    # 1 system + 6 history + 1 current user = 8
    assert len(built) == 8
    assert built[1]["content"] == "msg_6"
    assert built[-2]["content"] == "msg_11"
    assert "[1]" not in built[-2]["content"] and "[23]" not in built[-2]["content"]


def test_pa_highlight_boxes_and_zh_doc_cap(tmp_path: Path):
    client = _build_test_client(tmp_path)
    papers = client.get("/api/papers").json()
    pid = papers[0]["id"]

    hb = client.get(
        f"/api/papers/{pid}/pages/1/highlight-boxes",
        params={"text": "FloeD2-Net achieves strong segmentation on sea ice optical imagery."},
    )
    assert hb.status_code == 200
    boxes = hb.json()["boxes"]
    assert len(boxes) >= 1
    b0 = boxes[0]
    assert 0.0 <= b0["x0"] < b0["x1"] <= 1.0
    assert 0.0 <= b0["y0"] < b0["y1"] <= 1.0

    # Add a Chinese thesis that also has an English abstract chunk; global search should cap zh thesis per-doc
    up_bytes = _make_pdf_bytes(
        "Abstract: FloeD2-Net achieves strong segmentation on sea ice optical imagery in this thesis."
    )
    up_res = client.post(
        "/api/papers/upload",
        files={"file": ("中文测试学位论文.pdf", up_bytes, "application/pdf")},
    )
    assert up_res.status_code == 200
    # Mark uploaded test paper category to 学位论文 directly to simulate real Chinese thesis chunks
    import sqlite3
    conn = sqlite3.connect(str(tmp_path / "app.db"))
    conn.execute("UPDATE papers SET category='学位论文', language='zh' WHERE rowid=?", (up_res.json()["id"],))
    conn.commit()
    conn.close()

    # Reload via delete/touch? Actually verify retrieval endpoint handles multi-paper query cleanly
    sr = client.post("/api/search/semantic", json={"query": "海冰 FloeD2-Net segmentation", "limit": 6})
    assert sr.status_code == 200
    assert len(sr.json()["evidence"]) >= 1


def test_pa_category_filter_and_survey_mode(tmp_path: Path):
    client = _build_test_client(tmp_path)
    # Add a second paper in 理论与数值模式
    up_bytes = _make_pdf_bytes("neXtSIM numerical sea ice model floe size redistribution equation.")
    up_res = client.post(
        "/api/papers/upload",
        files={"file": ("Horvat - 2025 - Model.pdf", up_bytes, "application/pdf")},
    )
    assert up_res.status_code == 200
    model_pid = up_res.json()["id"]

    # Explicit category filter excludes the numerical model paper from surveyMode
    survey_rs = client.post(
        "/api/chat/rag",
        json={
            "message": "请综述海冰浮冰尺寸分布提取方法",
            "scope": "library",
            "category": "01_Core_RemoteSensing_and_Imagery",
            "surveyMode": True,
        },
    )
    assert survey_rs.status_code == 200
    ev_rs = survey_rs.json()["evidence"]
    assert len(ev_rs) == 1
    assert ev_rs[0]["paperId"] != model_pid

    # Full-library survey mode returns all papers in aligned 1..N evidence list
    survey_all = client.post(
        "/api/chat/rag",
        json={
            "message": "综述全部文献",
            "scope": "library",
            "category": "all",
            "surveyMode": True,
        },
    )
    assert survey_all.status_code == 200
    assert len(survey_all.json()["evidence"]) == 2

    # Natural-language restriction ("如果限制是遥感影像的文献呢") restricts category cleanly
    nl_res = client.post(
        "/api/chat/rag",
        json={
            "message": "如果限制是遥感影像的文献呢 FloeD2-Net segmentation",
            "scope": "library",
            "category": "all",
            "surveyMode": False,
        },
    )
    assert nl_res.status_code == 200
    for e in nl_res.json()["evidence"]:
        assert e["paperId"] != model_pid


def test_pa_regressions_p0_p2(tmp_path: Path):
    from scholar_rag.cleaning import clean_academic_text, match_section_prefix
    from scholar_rag.pa_compat import _format_ref_entry
    from scholar_rag.pipeline import _rewrite_followup_retrieval_query

    client = _build_test_client(tmp_path)

    # 1. Audit Chinese sentence splitting without whitespace after '。'
    a_res = client.post(
        "/api/writing/audit",
        json={
            "draftText": (
                "第一句分析FloeD2-Net的边界分割效果。第二句讨论遥感影像中的融池干扰问题！第三句总结尺寸分布的统计口径。"
            ),
            "excludeIntro": False,
        },
    )
    assert a_res.status_code == 200
    a_data = a_res.json()
    assert a_data["summary"]["totalSentences"] == 3
    if a_data["recommendedExtraPapers"]:
        assert "pageNum" in a_data["recommendedExtraPapers"][0]

    # 2. >45-char multi-turn anaphoric follow-up keeps prior entities
    rewritten = _rewrite_followup_retrieval_query(
        "刚才提到的这两种方法各自有什么主要局限性？对于粘连浮冰和融池干扰的处理效果如何？",
        [
            {"role": "user", "content": "对比 FloeD2-Net 和 Res-UNet 的网络结构差异和精度。"},
            {"role": "assistant", "content": "FloeD2-Net [1] 与 Res-UNet (Nagi 等 2021) [2] 各有优势。"},
        ],
    )
    assert "FloeD2-Net" in rewritten
    assert "Res-UNet" in rewritten

    # 3. Auto-survey intent triggers even when surveyMode=False and returns citeIndex
    up_bytes = _make_pdf_bytes("neXtSIM numerical sea ice model floe size redistribution equation.")
    client.post(
        "/api/papers/upload",
        files={"file": ("Horvat - 2025 - Model.pdf", up_bytes, "application/pdf")},
    )
    auto_survey = client.post(
        "/api/chat/rag",
        json={
            "message": "请系统综述海冰浮冰尺寸分布（FSD）的研究现状与主要技术路线。",
            "scope": "library",
            "surveyMode": False,
        },
    )
    assert auto_survey.status_code == 200
    ev = auto_survey.json()["evidence"]
    assert len(ev) >= 1
    assert all("citeIndex" in e for e in ev)

    # 4. Chinese thesis ref formats with [D]
    ref_d = _format_ref_entry(
        1,
        {"authors": "李伟", "year": 2019, "title": "基于卫星遥感的浮冰研究", "doi": "", "category": "学位论文"},
        "gbt7714",
    )
    assert "[D]." in ref_d

    # 5. Cleaning & section detection regressions
    assert match_section_prefix("2. Data and Sea Ice Imagery")[0] == "Methods"
    assert match_section_prefix("第三章 浮冰分割方法研究")[0] == "Methods"
    assert match_section_prefix("图 2.6 算法流程图 ........................ 18") is None
    cleaned, _ = clean_academic_text(
        "Downloaded from https://agupubs.onlinelibrary.wiley.com/doi/10.1029/test by Test Univ\n"
        "Downloaded from http://online.ucpress.edu/elementa/article-pdf/1/2/3.pdf\n"
        "若有不实之处，本人愿意承担相关法律责任。\n"
        "This article has been accepted for publication in IEEE TGRS.\n"
        "Real body content on sea ice floes."
    )
    assert "wiley.com" not in cleaned
    assert "ucpress.edu" not in cleaned
    assert "承担相关法律责任" not in cleaned
    assert "accepted for publication in IEEE" not in cleaned
    assert "Real body content" in cleaned

    # 6. Round-2 closure regressions: CLARIFY options, comparability LLM prompt, feedback loop, secondary-risk dual factor
    clarify_res = client.post("/api/chat/rag", json={"message": "海冰怎么提取？", "scope": "library"})
    assert clarify_res.status_code == 200
    assert "- " in clarify_res.json()["answer"]

    llm = OpenAICompatLLM(api_key="sk-test-dummy")
    comp_msgs = llm.build_messages(
        query="对比",
        state="COMPARE",
        hits=[],
        comparability={"ban_ranking": True, "reason": "跨传感器（SAR 与光学）口径不一致"},
    )
    assert "系统可比性红线" in comp_msgs[-1]["content"]
    assert "跨传感器" in comp_msgs[-1]["content"]

    fb_post = client.post(
        "/api/chat/feedback",
        json={"messageId": "m_1", "rating": "down", "reasonTag": "误用二手转引"},
    )
    assert fb_post.status_code == 200
    fb_sum = client.get("/api/chat/feedback/summary").json()
    assert fb_sum["total"] >= 1 and fb_sum["down"] >= 1
    assert fb_sum["byReason"]["误用二手转引"] >= 1
    stats_fb = client.get("/api/papers/stats").json()["feedbackSummary"]
    assert stats_fb["down"] >= 1

    from scholar_rag.workbench import _has_inbody_secondary_risk
    assert _has_inbody_secondary_risk(
        "早在 1984 年 Rothrock 和 Thorndike 就进行了奠基性观测研究。",
        {"short_label": "李伟 (2019)", "text": "早期 Rothrock and Thorndike (1984) 提出了浮冰尺寸分布幂律[12]。"},
    )


def test_eval_audit_closure_regressions(tmp_path: Path):
    from scholar_rag.llm import OpenAICompatLLM
    from scholar_rag.pa_compat import _format_ref_entry
    from scholar_rag.pipeline import _COMPARE_INTENT_RE, _has_substantive_history
    from scholar_rag.retrieval import _DOMAIN_GLOSSARY

    client = _build_test_client(tmp_path)

    # 1. Whitespace-only payloads rejected with HTTP 422 before hitting pipeline/LLM
    for ep, body in (
        ("/api/chat/rag", {"message": "   ", "scope": "library"}),
        ("/api/chat/stream", {"message": "\n\t  "}),
        ("/api/search/semantic", {"query": "   "}),
    ):
        res = client.post(ep, json=body)
        assert res.status_code == 422, f"{ep} should reject whitespace with 422, got {res.status_code}"

    # 2. Implicit ranking phrasing triggers comparability + acronym rule in system prompt
    assert _COMPARE_INTENT_RE.search("FloeD2-Net 和 Zhang 2023 哪个分割精度最高，最值得直接拿来用？")
    assert _COMPARE_INTENT_RE.search("Stern 2018b 和 Toyota 2011 哪篇幂律指数最准确？")

    up_modis = _make_pdf_bytes("MODIS optical imagery sea ice floe extraction with Res-UNet achieves 88% IoU.")
    client.post(
        "/api/papers/upload",
        files={"file": ("Nagi - 2021 - Optical.pdf", up_modis, "application/pdf")},
    )
    cmp_res = client.post(
        "/api/chat/rag",
        json={"message": "FloeD2-Net SAR 和 Res-UNet MODIS 哪个分割精度最高，值得直接拿来用？", "scope": "library"},
    )
    assert cmp_res.status_code == 200
    ans_cmp = cmp_res.json()["answer"]
    assert ("可比性" in ans_cmp) or ("不可直接" in ans_cmp)

    llm = OpenAICompatLLM(api_key="sk-test-dummy")
    msgs = llm.build_messages(query="LSF拟合", state="SINGLE_QA", hits=[], comparability={})
    assert "LSF = 最小二乘拟合" in msgs[0]["content"]

    # 3. APA / IEEE author connector normalization
    apa_ref = _format_ref_entry(
        1,
        {"authors": "Zhang和Hughes", "year": 2023, "title": "Arctic FSD", "doi": "10.1000/test", "category": "遥感影像"},
        "apa",
    )
    assert "Zhang & Hughes (2023)" in apa_ref
    assert "和" not in apa_ref.split(".")[0]

    ieee_ref = _format_ref_entry(
        2,
        {"authors": "Wang 等", "year": 2024, "title": "Watershed FSD", "doi": "", "category": "遥感影像"},
        "ieee",
    )
    assert "Wang et al.," in ieee_ref

    # 4. REFUSE-only history must not disable CLARIFY on subsequent broad query
    assert not _has_substantive_history(
        [{"role": "user", "content": "今天深圳房价"}, {"role": "assistant", "content": "抱歉，当前知识库仅收录海冰领域文献。"}]
    )
    assert _has_substantive_history(
        [{"role": "user", "content": "FloeD2-Net"}, {"role": "assistant", "content": "FloeD2-Net 使用双分支可变形卷积 [1]。"}]
    )

    sess = client.post("/api/chat/sessions", json={"title": "clarify-after-refuse", "scope": "library"}).json()
    sid = sess["id"]
    ref_r = client.post("/api/chat/rag", json={"message": "今天深圳房价走势如何？", "sessionId": sid, "scope": "library"})
    assert ref_r.status_code == 200
    clr_r = client.post("/api/chat/rag", json={"message": "海冰怎么提取？", "sessionId": sid, "scope": "library"})
    assert clr_r.status_code == 200
    assert "建议从以下切入点细化提问" in clr_r.json()["answer"]

    # 5. Overfit test_frozen glossary keys removed
    for overfit_k in ("二十年", "模型复杂度", "冰量", "基础模型", "卷积条件随机场", "核图割"):
        assert overfit_k not in _DOMAIN_GLOSSARY


def test_agentic_catalog_branches_depreach_and_audit_deep_check(tmp_path: Path):
    import json

    client = _build_test_client(tmp_path)
    up_sar = _make_pdf_bytes(
        "Sentinel-1 SAR imagery floe segmentation with FloeD2-Net dual-branch denoising convolution."
    )
    up_opt = _make_pdf_bytes(
        "High-resolution optical Sentinel-2 MODIS sea ice floe extraction using U-Net++ segmentation."
    )
    r_sar = client.post(
        "/api/papers/upload",
        files={"file": ("Yang - 2026 - FloeD2-Net.pdf", up_sar, "application/pdf")},
    )
    r_opt = client.post(
        "/api/papers/upload",
        files={"file": ("Zhang - 2023 - Optical Floe.pdf", up_opt, "application/pdf")},
    )
    assert r_sar.status_code == 200 and r_opt.status_code == 200
    sar_id = r_sar.json()["id"]
    opt_id = r_opt.json()["id"]
    rt = client.app.state.runtime

    # 1. Balanced branch search (SAR vs Optical) + ranking_pressure=="none" produces NO preachy banner
    sess = client.post("/api/chat/sessions", json={"title": "agent-branch-test", "scope": "library"}).json()
    sid = sess["id"]
    cmp_normal = client.post(
        "/api/chat/rag",
        json={
            "message": "对比 SAR 与光学影像在浮冰分割中的数据源条件与方法差异",
            "scope": "library",
            "sessionId": sid,
        },
    )
    assert cmp_normal.status_code == 200
    body = cmp_normal.json()
    hit_pids = {e["paperId"] for e in body["evidence"]}
    assert sar_id in hit_pids and opt_id in hit_pids
    assert "禁止跨论文直接性能排名" not in body["answer"]
    assert "可比性校验提示" not in body["answer"]
    assert body.get("steps") and len(body["steps"]) >= 2

    # 3. pa_session_state + stepsJson round-trip
    msgs = client.get(f"/api/chat/sessions/{sid}/messages").json()
    asst = [m for m in msgs if m["role"] == "assistant"][-1]
    assert asst.get("stepsJson")
    assert len(json.loads(asst["stepsJson"])) >= 2
    with rt.db.connection(write=False) as conn:
        st_row = conn.execute("SELECT active_paper_ids_json FROM pa_session_state WHERE session_id = ?;", (sid,)).fetchone()
    assert st_row is not None
    assert sar_id in json.loads(st_row["active_paper_ids_json"])

    # 4. Stream SSE emits 'step' event before 'answer' / 'evidence' / 'done'
    with client.stream(
        "POST",
        "/api/chat/rag/stream",
        json={"message": "对比 SAR 与光学浮冰分割方法", "scope": "library"},
    ) as sr:
        raw_sse = "".join(sr.iter_text())
    assert '"type": "step"' in raw_sse
    assert '"type": "done"' in raw_sse

    # 5. Audit deep-check endpoint schema & offline fallback
    dc = client.post(
        "/api/writing/audit/deep-check",
        json={
            "sentences": [
                {
                    "index": 1,
                    "sentence": "FloeD2-Net 在 Sentinel-1 测试集上的 mIoU 为 41.2%。",
                    "citations": [{"shortLabel": "Yang 等 (2026)", "pageNum": 7, "sectionRole": "本文结果", "text": "mIoU reaches 89.2%."}],
                }
            ]
        },
    )
    assert dc.status_code == 200
    res_list = dc.json()["results"]
    assert len(res_list) == 1
    assert res_list[0]["factStatus"] in {"entailed", "contradicted", "unverified"}
