"""Unit tests for dsh-kb-rag-grade cleaning, cross-page chunking, References parsing, and metadata."""

from pathlib import Path

from scholar_rag.cleaning import (
    chunk_document_pages,
    clean_academic_text,
    parse_author_year_references,
    parse_references,
    resolve_cited_refs,
)
from scholar_rag.ingest import assign_disambiguated_short_labels, parse_paper_metadata


def test_clean_academic_text_fixes_pua_fullwidth_broken_chinese_and_hyphenation():
    raw = "ＳＡＲ 影像中 \ue5ce\ue5e5 浮冰分-\n割 segmen-\ntation 结果\n第二行衔接\x7f测试\n图\n\n2\n\n.\n\n1 示意图"
    cleaned, noise = clean_academic_text(raw)
    assert "SAR" in cleaned
    assert "\ue5ce" not in cleaned
    assert "\x7f" not in cleaned
    assert "segmentation" in cleaned
    assert "结果第二行衔接测试" in cleaned
    assert "图2.1" in cleaned
    assert noise > 0.0


def test_cross_page_chunking_merges_paragraphs_promotes_abstract_and_retains_refs_weight_zero():
    pages_blocks = [
        (1, ["Study on Arctic Sea Ice Floe Extraction", "This paper investigates high-resolution SAR sea ice segmentation " + ("detail " * 60)]),
        (2, ["1. Introduction", "Sea ice floes break up under ocean wave forcing and require accurate"]),
        (3, ["boundary extraction across multi-scale imagery [1].", "2. Methods", "We apply morphological filtering and Res-UNet."]),
        (4, ["Table 1 Accuracy comparison across sensors.", "3. Results", "The proposed dual-branch model improves IoU across all test scenes."]),
        (5, ["References", "[1] Rothrock, D. A. and Thorndike, A. S. (1984), Measuring the sea ice floe size distribution, J. Geophys. Res., 89, 6477-6486, 10.1029/JC089iC04p06477."]),
        (6, ["[2] Yang, F. et al. (2026), FloeD2-Net, IEEE Trans. Geosci. Remote Sens., 64, 1-15."]),
    ]
    chunks, cutoff = chunk_document_pages(pages_blocks, doc_lang="en")
    assert cutoff == 5

    # Promoted Abstract has weight 1.5
    abstracts = [c for c in chunks if c["section"] == "Abstract"]
    assert abstracts and abstracts[0]["weight"] == 1.5

    # Cross-page Introduction paragraph merged across pages 2..3
    intros = [c for c in chunks if c["section"] == "Introduction"]
    assert intros
    assert intros[0]["page_start"] == 2 and intros[0]["page_end"] == 3
    assert "require accurate boundary extraction" in intros[0]["text"]

    # Methods has weight 1.2; Figure/Table restores enclosing section afterward
    methods = [c for c in chunks if c["section"] == "Methods"]
    assert methods and methods[0]["weight"] == 1.2
    results = [c for c in chunks if c["section"] == "Results"]
    assert results and results[0]["section"] == "Results"

    # References retained at weight 0.0 (excluded from vector search, preserved for citation lookup)
    refs = [c for c in chunks if c["section"] == "References"]
    assert refs and all(c["weight"] == 0.0 for c in refs)

    # Parse & resolve in-text [1] against local library
    refs_map = parse_references("\n".join(c["text"] for c in refs))
    assert 1 in refs_map and 2 in refs_map
    lib_docs = [
        {
            "doc_id": "doc_rothrock",
            "title": "Measuring the sea ice floe size distribution",
            "authors": "Rothrock和Thorndike",
            "year": 1984,
            "short_label": "Rothrock和Thorndike (1984)",
            "doi": "10.1029/JC089iC04p06477",
        }
    ]
    resolved = resolve_cited_refs("boundary extraction across multi-scale imagery [1].", refs_map, lib_docs, current_doc_id="doc_other")
    assert len(resolved) == 1
    assert resolved[0]["in_library"] is True
    assert resolved[0]["lib_short_label"] == "Rothrock和Thorndike (1984)"


def test_toc_references_in_early_chinese_thesis_not_misclassified():
    pages_blocks = [(i, [f"第{i}页 正文内容海冰分割研究实验结果与分析。" * 4]) for i in range(1, 21)]
    pages_blocks[2] = (3, ["目录\n1 引言 ........................................ 1\n2 实验方法 .................................... 8\n参考文献 ...................................... 18"])
    pages_blocks[17] = (
        18,
        [
            "参考文献",
            "[1] 李钦岚, 2017, 极化SAR流冰区大块接触性浮冰分离方法研究, J. Remote Sens., 21, 100-110.",
            "[2] Rothrock, D. A. (1984), J. Geophys. Res., 89, 6477-6486.",
        ],
    )
    chunks, cutoff = chunk_document_pages(pages_blocks, doc_lang="zh")
    assert cutoff == 18
    searchable = [c for c in chunks if c["weight"] > 0.0]
    assert any(c["page_start"] <= 3 <= c["page_end"] and "目录" in c["text"] for c in searchable)
    assert any(c["page_start"] >= 15 for c in searchable)


def test_metadata_year_unknown_and_author_year_disambiguation():
    p1 = parse_paper_metadata(
        Path("Hwang 等 - 2017 - A practical algorithm for retrieval.pdf"),
        "01_Core_RemoteSensing_and_Imagery",
        "",
    )
    p1["filename"] = "Hwang 等 - 2017 - A practical algorithm for retrieval.pdf"
    p2 = parse_paper_metadata(
        Path("Hwang 等 - 2017 - Winter-to-summer transition.pdf"),
        "01_Core_RemoteSensing_and_Imagery",
        "",
    )
    p2["filename"] = "Hwang 等 - 2017 - Winter-to-summer transition.pdf"
    p3 = parse_paper_metadata(
        Path("基于卫星遥感的北极夏季浮冰尺寸分布研究.pdf"),
        "学位论文",
        "",
    )
    p3["filename"] = "基于卫星遥感的北极夏季浮冰尺寸分布研究.pdf"

    assign_disambiguated_short_labels([p1, p2, p3])
    assert p1["short_label"] == "Hwang 等 (2017a)"
    assert p2["short_label"] == "Hwang 等 (2017b)"
    assert p3["year"] is None
    assert p3["year_label"] == "年份未知"
    assert "基于卫星遥感" in p3["short_label"]


def test_parse_author_year_references_handles_wrapped_coauthors_and_library_match():
    refs_text = (
        "References\n"
        "Arntsen, A. E., Song, A. J., Perovich, D. K., and Richter-\n"
        "Menge, J. A.: Observations of the summer breakup of an Arctic sea ice cover, Geophys. Res. Lett., 42, 8057–8063, https://doi.org/10.1002/2015GL065224, 2015.\n"
        "Clauset, A., Shalizi, C. R., and Newman, M. E. J.: Power-Law Distributions in Empirical Data, SIAM Rev., 51, 661–703, https://doi.org/10.1137/070710111, 2009.\n"
    )
    ay_map = parse_author_year_references(refs_text)
    assert "arntsen_2015" in ay_map
    assert "menge_2015" not in ay_map  # wrapped co-author must NOT split the entry
    assert "clauset_2009" in ay_map

    lib_docs = [
        {
            "doc_id": "doc_clauset",
            "title": "Power-Law Distributions in Empirical Data",
            "authors": "Clauset 等",
            "year": 2009,
            "short_label": "Clauset 等 (2009)",
            "doi": "10.1137/070710111",
        }
    ]
    resolved = resolve_cited_refs(
        "Following Clauset et al. (2009) and Arntsen et al. (2015), we test power laws.",
        {},
        lib_docs,
        current_doc_id="doc_other",
        refs_text=refs_text,
    )
    assert len(resolved) == 2
    by_label = {r["label"]: r for r in resolved}
    assert by_label["Clauset 2009"]["in_library"] is True
    assert by_label["Clauset 2009"]["lib_short_label"] == "Clauset 等 (2009)"
    assert by_label["Arntsen 2015"]["in_library"] is False


def test_cover_page_rejects_mentor_word_and_uses_pdf_stem_when_author_unknown():
    p = parse_paper_metadata(
        Path("北极海冰边缘区浮冰尺寸提取算法与时空变化特征分析.pdf"),
        "学位论文",
        "学位论文\n作者姓名：\n导师：XXX教授\n2024年5月",
    )
    p["filename"] = "北极海冰边缘区浮冰尺寸提取算法与时空变化特征分析.pdf"
    assign_disambiguated_short_labels([p])
    assert p["authors"] == "未知作者"
    assert p["short_label"] == "北极海冰边缘区浮冰尺寸提取算法与时空变化特征分析"
