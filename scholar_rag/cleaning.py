"""dsh-kb-rag-grade PDF text cleaning, cross-page section-aware chunking, and References resolution."""

from __future__ import annotations

import re
import unicodedata
from typing import Any

# Private Use Area + ASCII control chars (excluding tab/newline)
_PUA_RE = re.compile(r"[\uE000-\uF8FF\U000F0000-\U000FFFFD\U00100000-\U0010FFFD]")
_CTRL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_GID_RE = re.compile(r"/gid\d{4,6}")
_HYPHEN_LINE_RE = re.compile(r"([A-Za-z]{2,})-\s*\n\s*([a-z]{2,})")
_MULTI_SPACE_RE = re.compile(r"[ \t]{2,}")
_MULTI_NEWLINE_RE = re.compile(r"\n{3,}")
_TOC_DOTS_RE = re.compile(r"\.{3,}|…{2,}")

# Publisher watermarks, copyright footers, and Chinese thesis boilerplate declarations
_BOILERPLATE_RE = re.compile(
    r"(?:Downloaded\s+from\s+https?://[^\s]*wiley\.com[^\n]*|"
    r"Downloaded\s+from\s+https?://[^\s]*(?:ucpress\.edu|elementa)[^\n]*|"
    r"See\s+the\s+Terms\s+and\s+Conditions[^\n]*|"
    r"Wiley\s+Online\s+Library[^\n]*rules\s+of\s+use[^\n]*|"
    r"This\s+article\s+has\s+been\s+accepted\s+for\s+publication\s+in\s+IEEE[^\n]*|"
    r"Authorized\s+licensed\s+use\s+limited\s+to:[^\n]*|"
    r"Personal\s+use\s+is\s+permitted,\s*but\s+republication/redistribution\s+requires\s+IEEE\s+permission[^\n]*|"
    r"Digital\s+Object\s+Identifier\s+10\.1109/[^\n]*|"
    r"Copyright\s*\(c\)\s*\d{4}\s*IEEE[^\n]*|"
    r"Citation\s+information:\s*DOI\s+10\.1109/[^\n]*|"
    r"独创性声明|学位论文版权使用授权书|关于论文使用授权的说明|学位论文原创性声明|"
    r"若有不实之处[^\n]*承担相关法律责任[^\n]*|本人郑重声明[^\n]*学位论文[^\n]*)",
    re.IGNORECASE,
)

# Canonical section mapping & retrieval weights (prefix-tolerant for real journal & thesis headings)
SECTION_MAP: list[tuple[re.Pattern[str], str, float]] = [
    (re.compile(r"^(?:abstract|plain\s+language\s+summary)\b", re.I), "Abstract", 1.5),
    (re.compile(r"^(?:摘要|中文摘要|内容摘要)\b"), "Abstract", 1.5),
    (
        re.compile(
            r"^(?:introduction|intro|background|related\s+work|overview|motivation|"
            r"previous\s+work|literature\s+review)\b",
            re.I,
        ),
        "Introduction",
        1.0,
    ),
    (
        re.compile(
            r"^(?:引言|绪论|研究背景|研究现状|文献综述|国内外研究现状|课题背景|"
            r"论文的章节安排|本文主要研究内容|研究意义)"
        ),
        "Introduction",
        1.0,
    ),
    (
        re.compile(
            r"^(?:materials?\s*(?:and|&)?\s*methods?|methodology|methods?|proposed\s+method|"
            r"approach|framework|model(?:\s+architecture)?|architecture|network|algorithm|"
            r"data(?:\s*(?:and|&)\s*(?:methods?|imagery|study\s+area|preprocessing|processing))?|"
            r"datasets?|imagery|study\s+area|experiments?(?:\s+setup|\s+design)?|"
            r"segmentation|extraction|retrieval\s+method|image\s+processing|implementation)\b",
            re.I,
        ),
        "Methods",
        1.2,
    ),
    (
        re.compile(
            r"^(?:研究方法|实验方法|数据与方法|数据源|数据介绍|方法|实验设计|算法|模型|"
            r"网络结构|浮冰提取|浮冰分割|海冰分割|海冰提取|参数化|研究区|预处理)"
        ),
        "Methods",
        1.2,
    ),
    (
        re.compile(
            r"^(?:results?(?:\s*(?:and|&)\s*(?:discussions?|analysis))?|"
            r"experimental\s+results?|evaluation|validation|accuracy|findings|performance)\b",
            re.I,
        ),
        "Results",
        1.0,
    ),
    (re.compile(r"^(?:实验结果|结果(?:与讨论|分析)?|分析与验证|精度评价|应用与分析)"), "Results", 1.0),
    (re.compile(r"^(?:discussions?(?:\s*(?:and|&)\s*(?:outlook|limitations?))?|limitations?)\b", re.I), "Discussion", 1.0),
    (re.compile(r"^(?:讨论|局限性)"), "Discussion", 1.0),
    (re.compile(r"^(?:conclusions?(?:\s*(?:and|&)\s*(?:future\s+work|outlook))?|summary|concluding\s+remarks)\b", re.I), "Conclusion", 1.0),
    (re.compile(r"^(?:结论|总结(?:与展望)?|小结)"), "Conclusion", 1.0),
    (re.compile(r"^(?:references|bibliography|literature\s+cited)\b", re.I), "References", 0.0),
    (re.compile(r"^(?:参考文献|引用文献)\b"), "References", 0.0),
    (re.compile(r"^(?:acknowledg(?:e?ments?)?|funding)\b", re.I), "Acknowledgements", 0.0),
    (
        re.compile(
            r"^(?:致谢|鸣谢|附录|appendix|appendices|supplementary|攻读.*成果|在学期间.*成果|个人简历)",
            re.I,
        ),
        "Appendix",
        0.0,
    ),
]

_NUM_PREFIX_RE = re.compile(
    r"^\s*(?:第[一二三四五六七八九十百]+[章节]\s*|(?:[IVX]+|\d+(?:\.\d+)*)[\.\)、]?\s+|[一二三四五六七八九十百]+[、．.]\s*)"
)

_INLINE_HEAD_RE = re.compile(
    r"(?<=[.!?])\s+(?=(?:Abstract|Introduction|Results|"
    r"Discussion(?:\s+and\s+outlook)?|Conclusions?|"
    r"Materials?\s+and\s+methods?|Methods|Summary)\b)"
)

_CAPTION_RE = re.compile(
    r"^\s*(?:fig(?:ure)?\.?\s*\d+|table\.?\s*\d+|tab\.?\s*\d+|scheme\.?\s*\d+|图\s*\d+(?:[.\-]\d+)?|表\s*\d+(?:[.\-]\d+)?)",
    re.IGNORECASE,
)

# References detection (3-stage bibliographic evidence model from dsh-kb-rag)
_REF_HEAD_RE = re.compile(r"(?m)^\s*(?:\d+(?:\.\d+)*\s+)?(references|bibliography|参考文献|引用文献)\b", re.I)
_REF_NUM = r"[A-Za-z]?\d{1,3}"
_REF_ENTRY_RE = re.compile(r"(?m)^\s*(" + _REF_NUM + r")\.?\s+(?=[A-Z\u4e00-\u9fff])")
_REF_ENTRY_BRACKET_RE = re.compile(r"(?m)^\s*\[\s*(" + _REF_NUM + r")\s*\]\s*(?=\S)")
_REF_DOI_RE = re.compile(r"10\.\d{4,9}/[-._;()/:A-Za-z0-9]+")
_REF_VOLPAGE_RE = re.compile(r"\b\d{1,4}\s*,\s*\d{1,5}\b")
_REF_YEAR_RE = re.compile(r"(?:\(\s*(?:18|19|20)\d{2}[a-z]?\s*\)|\b(?:18|19|20)\d{2}[a-z]?\b)")
_REF_ETAL_RE = re.compile(r"\bet\s+al\.?\b", re.I)
_REF_JOURNAL_RE = re.compile(
    r"\b(?:J\.|Geophys\.|Cryosphere|Remote\s+Sens\.|IEEE|Trans\.|Ann\.|Glaciol\.|Ocean|Res\.|Sci\.|Lett\.|Proc\.)\b"
)
_INCITE_RE = re.compile(r"\[(\d{1,3}(?:\s*[,–\-]\s*\d{1,3})*)\]")


def _is_cjk_char(ch: str) -> bool:
    return "\u4e00" <= ch <= "\u9fff"


def detect_language(text: str) -> str:
    stripped = re.sub(r"\s+", "", text)
    if not stripped:
        return "en"
    cjk = sum(1 for ch in stripped if _is_cjk_char(ch))
    return "zh" if (cjk / len(stripped)) >= 0.12 else "en"


def clean_academic_text(raw: str) -> tuple[str, float]:
    """Normalize NFKC, strip PUA/control/gid artifacts, fix broken Chinese/English lines."""
    if not raw:
        return "", 0.0

    raw_non_ws = max(1, len(re.sub(r"\s+", "", raw)))
    pua_hits = len(_PUA_RE.findall(raw))
    ctrl_hits = len(_CTRL_RE.findall(raw))
    gid_hits = len(_GID_RE.findall(raw)) * 6
    noise_ratio = min(1.0, (pua_hits + ctrl_hits + gid_hits) / raw_non_ws)

    text = _PUA_RE.sub("", raw)
    text = _CTRL_RE.sub("", text)
    text = _GID_RE.sub(" ", text)
    text = unicodedata.normalize("NFKC", text)
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = _BOILERPLATE_RE.sub("", text)

    # Collapse fragmented PyMuPDF caption/number breaks (e.g., "图\n\n2\n\n.\n\n1") without smashing numbered headings/refs
    text = re.sub(r"(?<=[图表])\n{1,}(?=\d)", "", text)
    text = re.sub(r"(?<=\d)\n{1,}(?=\.)", "", text)
    text = re.sub(r"(?<=\d\.)\n{1,}(?=\d)", "", text)
    text = re.sub(r"\n{1,}(?=[，。、；：)）\]])", "", text)
    text = re.sub(r"\n{2,}(?=[a-z])", "\n", text)
    text = _HYPHEN_LINE_RE.sub(r"\1\2", text)

    lines = [re.sub(r"[ \t]+", " ", ln).strip() for ln in text.split("\n")]
    merged_lines: list[str] = []
    for ln in lines:
        if not ln:
            merged_lines.append("")
            continue
        if merged_lines and merged_lines[-1]:
            prev = merged_lines[-1]
            # Never merge across standalone headings, captions, or numbered reference lines
            if (
                match_section_prefix(ln) is None
                and not _CAPTION_RE.match(ln)
                and not _REF_ENTRY_BRACKET_RE.match(ln)
                and not _TOC_DOTS_RE.search(ln)
            ):
                # 1) Repair broken short CJK/numeric/symbol fragments ("图\n2.1", "1\nIntroduction")
                if len(prev) <= 4 and (_is_cjk_char(prev[-1]) or prev[-1].isdigit() or prev[-1] in ".(-"):
                    if (prev[-1].isdigit() or prev.endswith(".")) and ln[0].isascii() and ln[0].isalpha():
                        merged_lines[-1] = f"{prev} {ln}"
                    else:
                        merged_lines[-1] = prev + ln
                    continue
                if len(ln) <= 3 and (_is_cjk_char(ln[0]) or ln[0] in ".,，。、；：)）%"):
                    merged_lines[-1] = prev + ln
                    continue
                # 2) Join normal broken Chinese paragraph lines without space
                if (
                    not prev.endswith(("。", "！", "？", ".", "!", "?", ":", "："))
                    and _is_cjk_char(prev[-1])
                    and (_is_cjk_char(ln[0]) or ln[0].isalnum())
                    and match_section_prefix(prev) is None
                ):
                    merged_lines[-1] = prev + ln
                    continue
        merged_lines.append(ln)

    cleaned = "\n".join(merged_lines)
    cleaned = _MULTI_NEWLINE_RE.sub("\n\n", cleaned)
    cleaned = _MULTI_SPACE_RE.sub(" ", cleaned).strip()
    return cleaned, round(noise_ratio, 4)


def clean_inline(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "").replace("\x00", "")).strip()


def match_section_prefix(line: str, allow_long: bool = False) -> tuple[str, float, str] | None:
    s = (line or "").strip()
    if not s or _TOC_DOTS_RE.search(s):
        return None
    if s.startswith("#"):
        s = s.lstrip("#").strip()
    s2 = _NUM_PREFIX_RE.sub("", s).strip()
    if not allow_long and len(s2) > 85:
        return None
    # Reject running prose sentences mistakenly starting with a keyword (e.g. "Methods used in this paper show...")
    if not allow_long and s2.endswith((".", "。", "!", "！", "?", "？")) and len(s2) > 25:
        return None
    for pat, name, weight in SECTION_MAP:
        m = pat.match(s2)
        if not m:
            continue
        return name, weight, s2[m.end() :].strip()
    return None


def _ref_entry_evidence(seg: str) -> float:
    score = 0.0
    if _REF_DOI_RE.search(seg):
        score += 1.0
    if _REF_VOLPAGE_RE.search(seg):
        score += 0.6
    if _REF_YEAR_RE.search(seg):
        score += 0.35
    if _REF_ETAL_RE.search(seg):
        score += 0.3
    if _REF_JOURNAL_RE.search(seg):
        score += 0.4
    if re.search(r"\[(?:J|D|M|C|A|R|S|P|Z)(?:/OL)?\]", seg):
        score += 0.6
    if re.search(r"(?:第\d+卷|第\d+期|\d+\s*\(\d+\)\s*[:：]|pp\.|vol\.)", seg, re.I):
        score += 0.35
    return score


def _refs_block_like(text: str, min_entries: int = 3, min_evidence: float = 1.0) -> bool:
    if not text or _TOC_DOTS_RE.search(text):
        return False
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    entries = sum(
        1 for ln in lines if _REF_ENTRY_BRACKET_RE.match(ln) or _REF_ENTRY_RE.match(ln)
    )
    if entries >= min_entries and _ref_entry_evidence(text) >= min_evidence:
        return True
    # Unnumbered author-year reference lists (common in The Cryosphere / JGR!)
    year_lines = sum(1 for ln in lines if _REF_YEAR_RE.search(ln) and ("," in ln or ":" in ln))
    return year_lines >= 4 and _ref_entry_evidence(text) >= 1.2


def _refs_text_like(text: str) -> bool:
    if not text or len(text) < 200 or _TOC_DOTS_RE.search(text):
        return False
    years = len(_REF_YEAR_RE.findall(text))
    dois = len(_REF_DOI_RE.findall(text))
    volpages = len(_REF_VOLPAGE_RE.findall(text))
    return (years >= 4 and (dois >= 1 or volpages >= 2 or len(_REF_JOURNAL_RE.findall(text)) >= 2))


def _find_ref_paragraphs(paragraphs: list[str]) -> set[int]:
    """3-stage bibliographic detector modeled on dsh-kb-rag._find_ref_index."""
    n = len(paragraphs)
    if n == 0:
        return set()
    offsets: list[int] = []
    pos = 0
    for p in paragraphs:
        offsets.append(pos)
        pos += len(p) + 1
    total_chars = max(1, pos)

    # Stage 1: explicit References / 参考文献 heading after 45% char offset with bibliographic tail
    for i in range(n - 1, -1, -1):
        if offsets[i] < total_chars * 0.45:
            break
        p = paragraphs[i]
        if _TOC_DOTS_RE.search(p):
            continue
        m = _REF_HEAD_RE.search(p)
        if not m:
            continue
        tail = p[m.start() :] + "\n" + "\n".join(paragraphs[i + 1 : i + 6])
        if _refs_block_like(tail, min_entries=2, min_evidence=0.8) or _refs_text_like(tail):
            # Stop marking as References if Acknowledgements/Appendix/攻读学位 starts later
            ref_set: set[int] = set()
            for j in range(i, n):
                hit = match_section_prefix(paragraphs[j].splitlines()[0])
                if j > i and hit is not None and hit[0] in {"Appendix", "Acknowledgements"}:
                    break
                ref_set.add(j)
            return ref_set

    # Stage 2: headerless trailing high-density bibliographic paragraphs (fixes Kohout 2014 / Toyota 2006 / 2011)
    run_start: int | None = None
    i = n - 1
    if i >= 0 and not (_refs_block_like(paragraphs[i], min_entries=2, min_evidence=0.6) or _refs_text_like(paragraphs[i])):
        i -= 1  # skip 1 trailing copyright/appendix note
    while i >= 0 and offsets[i] >= total_chars * 0.50:
        if _refs_block_like(paragraphs[i], min_entries=2, min_evidence=0.6) or _refs_text_like(paragraphs[i]):
            run_start = i
            i -= 1
        else:
            break
    if run_start is not None and (n - run_start) >= 2:
        return set(range(run_start, n))

    # Stage 3: isolated large reference-list paragraphs in the second half
    hits = {
        idx
        for idx, p in enumerate(paragraphs)
        if offsets[idx] >= total_chars * 0.50 and _refs_text_like(p) and len(p) >= 500
    }
    return hits


def _split_long(text: str, limit: int) -> list[str]:
    if len(text) <= limit:
        return [text]
    parts: list[str] = []
    buf = ""
    sep_re = re.compile(r"(?<=[。！？；\.\!\?])\s*") if detect_language(text) == "zh" else re.compile(r"(?<=[\.\!\?])\s+")
    for seg in sep_re.split(text):
        seg = seg.strip()
        if not seg:
            continue
        if len(seg) > limit:
            if buf:
                parts.append(buf)
                buf = ""
            step = max(120, limit - 80)
            for k in range(0, len(seg), step):
                parts.append(seg[k : k + limit].strip())
                if k + limit >= len(seg):
                    break
        elif not buf:
            buf = seg
        elif len(buf) + 1 + len(seg) <= limit:
            buf = f"{buf} {seg}".strip()
        else:
            parts.append(buf)
            buf = seg
    if buf:
        parts.append(buf)
    return parts


def _split_refs(text: str, limit: int = 1200) -> list[str]:
    """Preserve newline structure for References chunks so `N.` / `[N]` anchors remain intact."""
    if "\n" not in text:
        return _split_long(text, limit=limit)
    parts: list[str] = []
    buf: list[str] = []
    n = 0
    for line in text.splitlines():
        if buf and n + len(line) + 1 > limit:
            parts.append("\n".join(buf))
            buf, n = [], 0
        buf.append(line)
        n += len(line) + 1
    if buf:
        parts.append("\n".join(buf))
    return [p for p in parts if p.strip()]


def _promote_abstract(
    sectioned: list[tuple[str, float, list[tuple[int, int, str]]]]
) -> list[tuple[str, float, list[tuple[int, int, str]]]]:
    for i, (sec, w, paras) in enumerate(sectioned):
        if sec != "Front matter" or len(paras) < 2:
            continue
        if not any(s2 != "Front matter" for s2, _, _ in sectioned[i + 1 :]):
            continue
        for j, (pno, pg, txt) in enumerate(paras):
            if j == 0:
                continue
            if 320 <= len(txt) <= 2800 and pg <= 6:
                take = 1
                if (
                    j + 1 < len(paras)
                    and len(txt) < 900
                    and paras[j + 1][1] <= 6
                    and (len(txt) + len(paras[j + 1][2])) <= 2200
                ):
                    take = 2
                out = list(sectioned[:i])
                if j > 0:
                    out.append((sec, w, paras[:j]))
                out.append(("Abstract", 1.5, paras[j : j + take]))
                if j + take < len(paras):
                    out.append(("Front matter", 1.0, paras[j + take :]))
                out.extend(sectioned[i + 1 :])
                return out
        break
    return sectioned


def make_highlight_probe(text: str) -> str:
    lines = [ln.strip() for ln in text.splitlines() if len(ln.strip()) >= 18]
    candidate = clean_inline(lines[0] if lines else text)
    if detect_language(candidate) == "zh":
        seg = re.split(r"[。；！？\n]", candidate)[0].strip()
        return seg[:22]
    words = candidate.split(" ")
    start = 1 if words and len(words[0]) <= 2 else 0
    return " ".join(words[start : start + 9])[:120]


def chunk_document_pages(
    pages_blocks: list[tuple[int, list[str]]],
    *,
    doc_lang: str,
) -> tuple[list[dict[str, Any]], int | None]:
    """Cross-page, section-aware chunking modeled on dsh-kb-rag.chunk_document.

    - Merges paragraphs cleanly across page boundaries while tracking page_start..page_end.
    - Retains References as weight=0.0 chunks (excluded from search, used for [n] back-lookup).
    - Assigns Abstract x1.5 and Methods x1.2 weights.
    - Includes whole-document rescue fallback so zero documents disappear from retrieval.
    """
    paras: list[tuple[int, str]] = []
    for pg, blocks in pages_blocks:
        for blk in blocks:
            b = blk.strip()
            if not b:
                continue
            # Merge across page boundary if previous block ended mid-sentence on prose
            if (
                paras
                and paras[-1][0] == pg - 1
                and not paras[-1][1].endswith(("。", "！", "？", ".", "!", "?", ":", "："))
                and match_section_prefix(b.splitlines()[0]) is None
                and not _CAPTION_RE.match(b)
                and not _TOC_DOTS_RE.search(b)
                and not _REF_ENTRY_BRACKET_RE.match(b)
                and len(paras[-1][1]) < 900
            ):
                sep = "" if (_is_cjk_char(paras[-1][1][-1]) and _is_cjk_char(b[0])) else " "
                paras[-1] = (paras[-1][0], paras[-1][1] + sep + b)
            else:
                paras.append((pg, b))

    if not paras:
        return [], None

    para_texts = [t for _, t in paras]
    para_pages = [pg for pg, _ in paras]
    ref_indices = _find_ref_paragraphs(para_texts)
    refs_cutoff_page = para_pages[min(ref_indices)] if ref_indices else None

    sectioned: list[tuple[str, float, list[tuple[int, int, str]]]] = []
    section, weight = "Front matter", 1.0
    resume_sec = ("Front matter", 1.0)
    buf: list[tuple[int, int, str]] = []

    def _flush() -> None:
        nonlocal buf
        if buf:
            sectioned.append((section, weight, buf))
            buf = []

    for pi, (pg, ptxt) in enumerate(paras):
        pno = pi + 1
        if pi in ref_indices:
            if section != "References":
                _flush()
                resume_sec = (section, weight)
                section, weight = "References", 0.0
            buf.append((pno, pg, ptxt))
            continue

        if section == "References":
            _flush()
            if resume_sec[0] in {"Acknowledgements", "Appendix"}:
                section, weight = resume_sec
            else:
                section, weight = ("Front matter", 1.0)

        # Prevent unbounded Abstract leakage if next heading wasn't recognized
        if section == "Abstract" and buf and (
            sum(len(t) for _, _, t in buf) >= 2200 or (doc_lang == "en" and pg >= 4) or pg >= 9
        ):
            _flush()
            section, weight = ("Body", 1.0)

        segs = [s for s in _INLINE_HEAD_RE.split(ptxt) if s.strip()]
        for j, seg in enumerate(segs):
            first_ln = seg.splitlines()[0].strip()
            if _TOC_DOTS_RE.search(seg) and (
                _CAPTION_RE.match(first_ln)
                or re.match(r"^\s*(?:插图|表格|图|表)\s*(?:目录|清单|索引)", first_ln)
            ):
                continue
            hit = match_section_prefix(first_ln, allow_long=(j > 0))
            if hit is not None:
                _flush()
                section, weight, rest_heading = hit
                remaining_lines = "\n".join(seg.splitlines()[1:]).strip()
                body_after = (rest_heading + "\n" + remaining_lines).strip() if rest_heading else remaining_lines
                if body_after:
                    buf.append((pno, pg, body_after))
                continue
            if _CAPTION_RE.match(first_ln):
                _flush()
                prev_sec = (section, weight)
                section, weight = "Figure/Table", 1.0
                buf.append((pno, pg, seg))
                _flush()
                section, weight = prev_sec
                continue
            buf.append((pno, pg, seg))

    _flush()
    sectioned = _promote_abstract(sectioned)

    def _emit(sec: str, w: float, items: list[tuple[int, int, str]], force_w: float | None = None) -> list[dict[str, Any]]:
        ww = w if force_w is None else force_w
        if ww <= 0.0 and sec != "References":
            return []
        ps, pe = items[0][0], items[-1][0]
        pg_s, pg_e = min(pg for _, pg, _ in items), max(pg for _, pg, _ in items)

        if sec == "References" and force_w is None:
            raw_body = "\n".join(txt for _, _, txt in items)
            if len(raw_body.strip()) < 40:
                return []
            pieces = _split_refs(raw_body, limit=1200)
            return [
                {
                    "section": "References",
                    "section_hint": "References",
                    "weight": 0.0,
                    "page_num": pg_s,
                    "page_start": pg_s,
                    "page_end": pg_e,
                    "para_start": ps,
                    "para_end": pe,
                    "language": detect_language(piece),
                    "is_caption_or_table": False,
                    "text": piece,
                    "highlight_probe": "",
                }
                for piece in pieces
            ]

        # Pack paragraphs into bounded chunks while preserving exact per-chunk page_start..page_end
        section_sample = clean_inline(" ".join(txt for _, _, txt in items[:3]))
        lang_hint = detect_language(section_sample) if section_sample else doc_lang
        limit = 430 if lang_hint == "zh" else 950
        is_cap = sec == "Figure/Table" or any("|" in txt and txt.count("|") >= 4 for _, _, txt in items)

        # Expand oversized individual paragraphs first while retaining their exact (pno, pg)
        expanded_items: list[tuple[int, int, str]] = []
        for pno, pg, txt in items:
            cleaned_txt = clean_inline(txt)
            if not cleaned_txt:
                continue
            item_limit = 430 if detect_language(cleaned_txt) == "zh" else 950
            if len(cleaned_txt) > item_limit:
                for piece in _split_long(cleaned_txt, limit=item_limit):
                    expanded_items.append((pno, pg, piece))
            else:
                expanded_items.append((pno, pg, cleaned_txt))

        out_chunks: list[dict[str, Any]] = []
        pack: list[tuple[int, int, str]] = []
        pack_len = 0

        def _flush_pack() -> None:
            nonlocal pack, pack_len
            if not pack:
                return
            text_out = " ".join(t for _, _, t in pack).strip()
            if len(text_out) >= 40:
                pgs = [pg for _, pg, _ in pack]
                pnos = [pn for pn, _, _ in pack]
                out_chunks.append(
                    {
                        "section": sec,
                        "section_hint": sec,
                        "weight": float(ww),
                        "page_num": min(pgs),
                        "page_start": min(pgs),
                        "page_end": max(pgs),
                        "para_start": min(pnos),
                        "para_end": max(pnos),
                        "language": detect_language(text_out),
                        "is_caption_or_table": is_cap,
                        "text": text_out,
                        "highlight_probe": make_highlight_probe(text_out),
                    }
                )
            pack = []
            pack_len = 0

        for pno, pg, txt in expanded_items:
            if pack and (pack_len + 1 + len(txt) > limit):
                _flush_pack()
            pack.append((pno, pg, txt))
            pack_len += (1 if pack_len else 0) + len(txt)
        _flush_pack()
        return out_chunks

    chunks: list[dict[str, Any]] = []
    for sec, w, items in sectioned:
        chunks.extend(_emit(sec, w, items))

    # Rescue fallback if an entire paper was misclassified as zero-weight
    if not any(c["weight"] > 0.0 for c in chunks):
        for sec, w, items in reversed(sectioned):
            if len(clean_inline(" ".join(t for _, _, t in items))) >= 400:
                chunks.extend(_emit(f"{sec} (rescued)", 1.0, items, force_w=1.0))
                break

    return chunks, refs_cutoff_page


def parse_references(refs_text: str, cap: int = 360) -> dict[int, str]:
    """Parse numbered references from weight=0 References text into {num: citation_str}."""
    if not refs_text:
        return {}
    best: dict[int, str] = {}
    best_score = -1
    for pat in (_REF_ENTRY_BRACKET_RE, _REF_ENTRY_RE):
        ms = list(pat.finditer(refs_text))
        if len(ms) < 2 and len(refs_text) > 200:
            continue
        parsed: dict[int, str] = {}
        for i, m in enumerate(ms):
            end = ms[i + 1].start() if i + 1 < len(ms) else len(refs_text)
            body = clean_inline(refs_text[m.end() : end])
            num_m = re.search(r"\d+", m.group(1))
            if body and num_m:
                parsed[int(num_m.group(0))] = body[:cap]
        if not parsed:
            continue
        keys = set(parsed)
        score = (1 if 1 in keys else 0) + sum(1 for k in keys if (k - 1) in keys)
        if score > best_score:
            best, best_score = parsed, score
    return best


def _expand_incite_nums(group: str, cap: int = 40) -> list[int]:
    out: list[int] = []
    for part in re.split(r"\s*,\s*", group):
        if "-" in part or "–" in part:
            bounds = re.split(r"\s*[–\-]\s*", part)
            if len(bounds) == 2 and bounds[0].isdigit() and bounds[1].isdigit():
                a, b = int(bounds[0]), int(bounds[1])
                if 0 < a <= b and (b - a) <= 12:
                    out.extend(range(a, b + 1))
        elif part.strip().isdigit():
            out.append(int(part.strip()))
    return out[:cap]


def _norm_str(s: str) -> str:
    return re.sub(r"[^0-9a-z\u4e00-\u9fff]+", "", (s or "").lower())


def parse_author_year_references(refs_text: str, cap: int = 360) -> dict[str, str]:
    """Parse EGU/AGU author-year references into `{'surname_year[a]': citation_str}`."""
    if not refs_text:
        return {}

    entry_start_re = re.compile(
        r"^([A-Z\u00c0-\u024f][A-Za-z\u00c0-\u024f'\-]+),\s*(?:[A-Z\u00c0-\u024f]|$)"
    )
    year_re = re.compile(r"\b((?:19|20)\d{2})([a-z]?)\b")
    complete_tail_re = re.compile(r"(?:\b(?:19|20)\d{2}[a-z]?\.?|doi\.org/\S+|arxiv\S*|pdf)\s*\.?$", re.I)

    entries: list[str] = []
    cur_lines: list[str] = []

    def _entry_ready(lines: list[str]) -> bool:
        if not lines:
            return False
        joined = " ".join(lines)
        tail = lines[-1].strip()
        return bool(year_re.search(joined)) and (
            bool(complete_tail_re.search(tail)) or tail.endswith((".", ")"))
        )

    for raw_ln in refs_text.splitlines():
        ln = raw_ln.strip()
        if not ln or re.match(r"^(?:references|bibliography|参考文献|引用文献)$", ln, re.I):
            continue
        if re.fullmatch(r"\d{1,4}", ln):
            continue
        if entry_start_re.match(ln) and (not cur_lines or _entry_ready(cur_lines)):
            if cur_lines:
                entries.append("\n".join(cur_lines))
            cur_lines = [ln]
        else:
            cur_lines.append(ln)
    if cur_lines:
        entries.append("\n".join(cur_lines))

    parsed: dict[str, str] = {}
    for raw_entry in entries:
        m_auth = entry_start_re.match(raw_entry.strip())
        if not m_auth:
            continue
        surname = m_auth.group(1).lower()
        body = clean_inline(raw_entry)
        years = list(year_re.finditer(body))
        if not years:
            continue
        # Prefer the trailing publication year in EGU/AGU entries
        ym = years[-1]
        yr, suffix = ym.group(1), ym.group(2)
        snippet = body[:cap]
        if suffix:
            parsed.setdefault(f"{surname}_{yr}{suffix}", snippet)
        parsed.setdefault(f"{surname}_{yr}", snippet)
    return parsed


def _match_library_paper(
    ref_txt: str,
    doi: str | None,
    lib_docs: list[dict[str, Any]],
    current_doc_id: str,
) -> dict[str, Any] | None:
    """Match a resolved reference string against local library metadata."""
    match: dict[str, Any] | None = None
    if doi:
        doi_low = doi.lower()
        for d in lib_docs:
            if d.get("doi") and d["doi"].lower() == doi_low:
                match = d
                break
    if match is None:
        rt_norm = _norm_str(ref_txt)
        for d in lib_docs:
            dt_norm = _norm_str(d.get("title", ""))
            if len(dt_norm) >= 28 and dt_norm in rt_norm:
                match = d
                break
    if match is None:
        first_seg = re.split(r"[,;]", ref_txt, 1)[0]
        mw = re.search(r"[A-Za-z\u00c0-\u024f\u4e00-\u9fff]{3,}", first_seg)
        my = _REF_YEAR_RE.search(ref_txt)
        if mw and len(mw.group(0)) >= 4 and my:
            surname = mw.group(0).lower()
            yr_m = re.search(r"(19|20)\d{2}", my.group(0))
            if yr_m:
                yr = int(yr_m.group(0))
                for d in lib_docs:
                    if d.get("year") == yr and surname in (d.get("authors") or "").lower():
                        match = d
                        break
    if match and match["doc_id"] != current_doc_id:
        return match
    return None


def _build_resolved_ref_entry(
    *,
    n: int,
    label: str,
    ref_txt: str,
    lib_docs: list[dict[str, Any]],
    current_doc_id: str,
) -> dict[str, Any]:
    doi_m = _REF_DOI_RE.search(ref_txt)
    doi = doi_m.group(0).rstrip(".,;") if doi_m else None
    lib_match = _match_library_paper(ref_txt, doi, lib_docs, current_doc_id)
    entry: dict[str, Any] = {
        "n": n,
        "label": label,
        "text": ref_txt,
        "doi": doi,
        "in_library": bool(lib_match),
    }
    if lib_match is not None:
        entry["lib_doc_id"] = lib_match["doc_id"]
        entry["lib_short_label"] = lib_match["short_label"]
    return entry


_AUTHOR_YEAR_CITE_RE = re.compile(
    r"\b([A-Z\u00c0-\u024f][A-Za-z\u00c0-\u024f'\-]{2,})"
    r"(?:\s+(?:et\s+al\.?|(?:and|&)\s+[A-Z\u00c0-\u024f][A-Za-z\u00c0-\u024f'\-]+))?"
    r",?\s*\(?\s*((?:19|20)\d{2}[a-z]?)\b"
)


def resolve_cited_refs(
    chunk_text: str,
    refs_map: dict[int, str],
    lib_docs: list[dict[str, Any]],
    current_doc_id: str,
    limit: int = 6,
    refs_text: str = "",
) -> list[dict[str, Any]]:
    """Resolve in-text [n] or Author (Year) citations to References & annotate [库内]/[库外]."""
    if not chunk_text:
        return []

    resolved: list[dict[str, Any]] = []
    if refs_map:
        nums: list[int] = []
        for m in _INCITE_RE.finditer(chunk_text):
            nums.extend(_expand_incite_nums(m.group(1)))

        seen: set[int] = set()
        for n in nums:
            if n in seen or n not in refs_map:
                continue
            seen.add(n)
            resolved.append(
                _build_resolved_ref_entry(
                    n=n,
                    label=f"Ref {n}",
                    ref_txt=refs_map[n],
                    lib_docs=lib_docs,
                    current_doc_id=current_doc_id,
                )
            )
            if len(resolved) >= limit:
                return resolved

    if not resolved and refs_text:
        ay_map = parse_author_year_references(refs_text)
        if ay_map:
            seen_ay: set[str] = set()
            for m in _AUTHOR_YEAR_CITE_RE.finditer(chunk_text):
                raw_surname = m.group(1)
                yr_str = m.group(2)
                key = f"{raw_surname.lower()}_{yr_str.lower()}"
                fallback_key = f"{raw_surname.lower()}_{yr_str[:4]}"
                ref_txt = ay_map.get(key) or ay_map.get(fallback_key)
                if not ref_txt:
                    continue
                dedup_key = key if key in ay_map else fallback_key
                if dedup_key in seen_ay:
                    continue
                seen_ay.add(dedup_key)
                resolved.append(
                    _build_resolved_ref_entry(
                        n=0,
                        label=f"{raw_surname} {yr_str}",
                        ref_txt=ref_txt,
                        lib_docs=lib_docs,
                        current_doc_id=current_doc_id,
                    )
                )
                if len(resolved) >= limit:
                    break
    return resolved
