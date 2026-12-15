"""Hybrid academic retrieval with calibrated cross-lingual scoring, section weights, and diversity."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

import jieba
import numpy as np
from rank_bm25 import BM25Okapi

from scholar_rag.embeddings import EmbedderProtocol, RerankerProtocol

_TECH_TOKEN_RE = re.compile(r"[A-Za-z0-9]+(?:[-_.][A-Za-z0-9]+)*|[\u4e00-\u9fff]+")
_QUERY_YEAR_RE = re.compile(r"\b((?:198|199|200|201|202)\d)\b")
_QUERY_AUTHOR_RE = re.compile(
    r"\b([A-Z][a-z]{2,})\b|(?:^|[\s，,。、：:])([\u4e00-\u9fff]{2,3})(?=\s*(?:等|[\(（]\s*\d{4}|\d{4}))"
)

# Generic academic cross-lingual bridges (zero domain lock; supplemented dynamically by paper_profiles)
_DOMAIN_GLOSSARY: dict[str, str] = {
    "对比": "compare comparison",
    "比较": "compare difference",
    "差异": "difference comparison",
    "精度": "accuracy precision metrics error",
    "误差": "error bias uncertainty",
    "分辨率": "spatial resolution pixel size",
    "网络结构": "network architecture backbone encoder decoder",
    "结构差异": "architecture structure difference",
    "局限": "limitation drawback weakness error",
    "数据源": "data source imagery sensor dataset",
    "研究区": "study area region",
    "实验结果": "experimental results validation",
    "综述": "review survey overview",
    "参数化": "parameterization",
    "深度学习": "deep learning neural network semantic segmentation",
    "机器学习": "machine learning classification segmentation",
}


def tokenize_academic(text: str) -> list[str]:
    tokens: list[str] = []
    for seg in _TECH_TOKEN_RE.findall(text):
        if "\u4e00" <= seg[0] <= "\u9fff":
            tokens.extend(t.strip() for t in jieba.cut_for_search(seg) if t.strip())
        else:
            low = seg.lower()
            tokens.append(low)
            if "-" in low or "_" in low:
                for sub in re.split(r"[-_]", low):
                    if len(sub) >= 2:
                        tokens.append(sub)
    return tokens


def expand_bilingual_query(
    query: str,
    *,
    profiles_by_doc: dict[str, dict[str, Any]] | None = None,
) -> str:
    extras: list[str] = []
    for zh_term, en_term in _DOMAIN_GLOSSARY.items():
        if zh_term in query:
            extras.append(en_term)

    # Dynamic corpus-derived bilingual expansion from domain-agnostic paper_profiles
    if profiles_by_doc and detect_zh(query):
        q_tokens = {t.lower() for t in tokenize_academic(query) if len(t) >= 2}
        dyn_terms: list[str] = []
        for prof in profiles_by_doc.values():
            kws = [str(k) for k in (prof.get("bilingual_keywords") or [])]
            methods = [str(m) for m in (prof.get("methods_tags") or [])]
            sources = [str(s) for s in (prof.get("data_sources") or [])]
            blob = " ".join(kws + methods + sources + [str(prof.get("research_problem") or "")]).lower()
            hits = sum(1 for tok in q_tokens if tok in blob)
            if hits >= 2:
                for cand in methods[:3] + sources[:2] + kws[:4]:
                    if cand.isascii() and cand not in dyn_terms:
                        dyn_terms.append(cand)
            if len(dyn_terms) >= 8:
                break
        if dyn_terms:
            extras.append(" ".join(dyn_terms[:8]))

    if not extras:
        return query
    return f"{query} " + " ".join(extras)


_NON_AUTHOR_EN_STOPWORDS = {
    "what", "which", "where", "when", "how", "why", "who", "whose",
    "compare", "comparison", "difference", "between", "table", "figure",
    "python", "java", "javascript", "write", "implement", "explain", "summarize", "list", "show",
    "arctic", "antarctic", "southern", "ocean", "sea", "ice", "floe", "marginal", "zone",
    "sentinel", "modis", "cryosat", "icesat", "landsat", "radarsat", "envisat", "terrasar",
    "floed", "res", "unet", "wiff", "patch", "size", "batch", "deep", "learning",
    "model", "models", "method", "methods", "using", "with", "from", "into", "over", "under",
}


def _extract_query_author_year_hints(query: str) -> tuple[set[str], set[int]]:
    years = {int(y) for y in _QUERY_YEAR_RE.findall(query)}
    authors: set[str] = set()
    for m in _QUERY_AUTHOR_RE.finditer(query):
        tok = (m.group(1) or m.group(2) or "").strip().lower()
        if tok and tok not in _NON_AUTHOR_EN_STOPWORDS:
            authors.add(tok)
    return authors, years


@dataclass
class RetrievalHit:
    chunk_id: str
    doc_id: str
    filename: str
    rel_path: str
    category: str
    category_label: str
    title: str
    authors: str
    year: int | None
    year_label: str
    short_label: str
    page_num: int
    language: str
    section_hint: str
    is_caption_or_table: bool
    text: str
    highlight_probe: str
    doi: str = ""
    page_start: int = 1
    page_end: int = 1
    section: str = "Body"
    weight: float = 1.0
    bm25_score: float = 0.0
    vector_score: float = 0.0
    rrf_score: float = 0.0
    rerank_score: float = 0.0
    final_score: float = 0.0
    parent_id: str = ""
    parent_text: str = ""
    asset_type: str = "text"


@dataclass
class RetrievalResult:
    hits: list[RetrievalHit] = field(default_factory=list)
    scoped_paper_count: int = 0
    total_paper_count: int = 0
    global_passing_paper_count: int = 0
    expanded_query: str = ""
    mode: str = "hybrid_rerank"


class HybridAcademicRetriever:
    """Qdrant + SQLite FTS5 + NumPy/BM25 hybrid index with CE-gated citation graph, Parent expansion & LITM."""

    def __init__(
        self,
        *,
        chunks: list[dict[str, Any]],
        vectors: np.ndarray,
        embedder: EmbedderProtocol,
        reranker: RerankerProtocol,
        rerank_threshold: float = 0.28,
        db: Any = None,
        vector_store: Any = None,
        citation_graph: Any = None,
        profiles_by_doc: dict[str, dict[str, Any]] | None = None,
    ) -> None:
        self.chunks = chunks
        self.vectors = vectors.astype(np.float32, copy=False)
        self.embedder = embedder
        self.reranker = reranker
        self.rerank_threshold = rerank_threshold
        self.db = db
        self.vector_store = vector_store
        self.citation_graph = citation_graph
        self.profiles_by_doc = profiles_by_doc or {}

        self.all_doc_ids = {c["doc_id"] for c in chunks}
        self._chunk_idx_by_id = {c["chunk_id"]: i for i, c in enumerate(chunks)}
        self._chunks_by_doc: dict[str, list[dict[str, Any]]] = {}
        for c in chunks:
            self._chunks_by_doc.setdefault(c["doc_id"], []).append(c)
        self._tokenized_corpus = [
            tokenize_academic(f"{c['short_label']} {c['title']} {c.get('section', '')} {c['text']}")
            for c in chunks
        ]
        self.bm25 = BM25Okapi(self._tokenized_corpus) if self._tokenized_corpus else None

    def reload_corpus(
        self,
        chunks: list[dict[str, Any]],
        vectors: np.ndarray,
        *,
        citation_graph: Any = None,
        profiles_by_doc: dict[str, dict[str, Any]] | None = None,
    ) -> None:
        """Atomically refresh chunk metadata, vector matrix, FTS/BM25 index, and graph/profiles."""
        tok_corpus = [
            tokenize_academic(f"{c['short_label']} {c['title']} {c.get('section', '')} {c['text']}")
            for c in chunks
        ]
        bm25 = BM25Okapi(tok_corpus) if tok_corpus else None
        self.chunks = chunks
        self.vectors = vectors.astype(np.float32, copy=False)
        self.all_doc_ids = {c["doc_id"] for c in chunks}
        self._chunk_idx_by_id = {c["chunk_id"]: i for i, c in enumerate(chunks)}
        by_doc: dict[str, list[dict[str, Any]]] = {}
        for c in chunks:
            by_doc.setdefault(c["doc_id"], []).append(c)
        self._chunks_by_doc = by_doc
        self._tokenized_corpus = tok_corpus
        self.bm25 = bm25
        if citation_graph is not None:
            self.citation_graph = citation_graph
        if profiles_by_doc is not None:
            self.profiles_by_doc = profiles_by_doc

    def _scope_mask(
        self,
        *,
        category: str | None = None,
        selected_doc_ids: list[str] | None = None,
        exclude_intro: bool = False,
    ) -> tuple[np.ndarray, int]:
        sel_set = set(selected_doc_ids or [])
        mask = np.ones(len(self.chunks), dtype=bool)
        matched_docs: set[str] = set()
        for idx, c in enumerate(self.chunks):
            ok = True
            if category and category != "all" and c["category"] != category:
                ok = False
            if sel_set and c["doc_id"] not in sel_set:
                ok = False
            if exclude_intro and c.get("section") == "Introduction":
                ok = False
            mask[idx] = ok
            if ok:
                matched_docs.add(c["doc_id"])
        return mask, len(matched_docs)

    def _metadata_affinity(
        self,
        chunk: dict[str, Any],
        q_authors: set[str],
        q_years: set[int],
    ) -> float:
        boost = 0.0
        authors_low = (chunk.get("authors") or "").lower()
        short_low = (chunk.get("short_label") or "").lower()
        author_hit = any(a in authors_low or a in short_low for a in q_authors)
        year_hit = chunk.get("year") in q_years if q_years else False
        if author_hit and year_hit:
            boost += 0.24
        elif author_hit:
            boost += 0.14
        elif year_hit:
            boost += 0.05
        return boost

    def apply_litm_order(self, hits: list[RetrievalHit]) -> list[RetrievalHit]:
        """Public Lost-in-the-Middle reordering for prompt assembly only (never alters retrieve() rank order)."""
        return self._apply_litm_order(hits)

    def _apply_litm_order(self, hits: list[RetrievalHit]) -> list[RetrievalHit]:
        """Lost-in-the-Middle reordering: strongest evidence at beginning and tail of context window."""
        if len(hits) < 4:
            return hits
        head = hits[0::2]
        tail = list(reversed(hits[1::2]))
        return head + tail

    def _enrich_v3_hits(
        self,
        query: str,
        res: RetrievalResult,
        *,
        mode: str,
        top_k: int,
        compare_mode: bool,
        category: str | None = None,
        selected_doc_ids: list[str] | None = None,
        exclude_intro: bool = False,
    ) -> RetrievalResult:
        hits = list(res.hits)
        if not hits:
            return res

        # 1. CE-gated 1-hop citation expansion ONLY when scope is not pinned to explicit selected_doc_ids
        if (
            self.citation_graph is not None
            and mode == "hybrid_rerank"
            and not selected_doc_ids
            and (compare_mode or len({h.doc_id for h in hits}) < min(top_k, 3))
        ):
            allowed_nb_docs: set[str] | None = None
            if category and category != "all":
                allowed_nb_docs = {c["doc_id"] for c in self.chunks if c.get("category") == category}
            seed_docs = list(dict.fromkeys(h.doc_id for h in hits[:4]))
            try:
                extras = self.citation_graph.ce_gated_1hop_expand(
                    seed_doc_ids=seed_docs,
                    query=query,
                    reranker=self.reranker,
                    chunks_by_doc=self._chunks_by_doc,
                    raw_ce_threshold=0.45,
                    limit=2,
                    allowed_doc_ids=allowed_nb_docs,
                    exclude_intro=exclude_intro,
                )
            except Exception:
                extras = []
            seen_cids = {h.chunk_id for h in hits}
            for c, ce_score in extras:
                if c["chunk_id"] in seen_cids:
                    continue
                seen_cids.add(c["chunk_id"])
                hits.append(
                    RetrievalHit(
                        chunk_id=c["chunk_id"],
                        doc_id=c["doc_id"],
                        filename=c["filename"],
                        rel_path=c["rel_path"],
                        category=c["category"],
                        category_label=c["category_label"],
                        title=c["title"],
                        authors=c["authors"],
                        year=c["year"],
                        year_label=c["year_label"],
                        short_label=c["short_label"],
                        page_num=int(c["page_num"]),
                        language=c["language"],
                        section_hint=c.get("section_hint", ""),
                        is_caption_or_table=bool(c.get("is_caption_or_table")),
                        text=c["text"],
                        highlight_probe=c.get("highlight_probe", ""),
                        doi=c.get("doi", ""),
                        page_start=int(c.get("page_start") or c["page_num"]),
                        page_end=int(c.get("page_end") or c["page_num"]),
                        section=c.get("section", "Body"),
                        weight=float(c.get("weight", 1.0)),
                        rerank_score=float(ce_score),
                        final_score=float(ce_score),
                        parent_id=str(c.get("parent_id") or ""),
                        asset_type=str(c.get("asset_type") or "text"),
                    )
                )

        # 2. Populate parent_id & parent_text under max_context_chars budget
        chunk_meta_map = {h.chunk_id: self._chunk_idx_by_id.get(h.chunk_id) for h in hits}
        parent_ids: list[str] = []
        for h in hits:
            ci = chunk_meta_map.get(h.chunk_id)
            if ci is not None:
                c_row = self.chunks[ci]
                if not h.parent_id:
                    h.parent_id = str(c_row.get("parent_id") or "")
                h.asset_type = str(c_row.get("asset_type") or h.asset_type)
            if h.parent_id:
                parent_ids.append(h.parent_id)

        if self.db is not None and parent_ids and hasattr(self.db, "get_parents_map"):
            try:
                pmap = self.db.get_parents_map(parent_ids)
                budget = 9500
                used = 0
                for h in hits:
                    p_obj = pmap.get(h.parent_id)
                    if p_obj and used < budget:
                        ptxt = str(p_obj.get("text") or "").strip()
                        take = ptxt[: min(len(ptxt), budget - used)]
                        h.parent_text = take
                        used += len(take)
            except Exception:
                pass

        res.hits = hits
        return res

    def retrieve(
        self,
        query: str,
        *,
        category: str | None = None,
        selected_doc_ids: list[str] | None = None,
        exclude_intro: bool = False,
        top_k: int = 6,
        compare_mode: bool = False,
        max_per_paper: int = 2,
        mode: str = "hybrid_rerank",
        score_threshold: float | None = None,
    ) -> RetrievalResult:
        res = self._retrieve_core(
            query,
            category=category,
            selected_doc_ids=selected_doc_ids,
            exclude_intro=exclude_intro,
            top_k=top_k,
            compare_mode=compare_mode,
            max_per_paper=max_per_paper,
            mode=mode,
            score_threshold=score_threshold,
        )
        return self._enrich_v3_hits(
            query,
            res,
            mode=mode,
            top_k=top_k,
            compare_mode=compare_mode,
            category=category,
            selected_doc_ids=selected_doc_ids,
            exclude_intro=exclude_intro,
        )

    def _retrieve_core(
        self,
        query: str,
        *,
        category: str | None = None,
        selected_doc_ids: list[str] | None = None,
        exclude_intro: bool = False,
        top_k: int = 6,
        compare_mode: bool = False,
        max_per_paper: int = 2,
        mode: str = "hybrid_rerank",
        score_threshold: float | None = None,
    ) -> RetrievalResult:
        if not self.chunks:
            return RetrievalResult(total_paper_count=0)

        threshold = self.rerank_threshold if score_threshold is None else score_threshold
        mask, scoped_paper_count = self._scope_mask(
            category=category,
            selected_doc_ids=selected_doc_ids,
            exclude_intro=exclude_intro,
        )
        scoped_indices = np.flatnonzero(mask)
        is_filtered = bool((category and category != "all") or selected_doc_ids or exclude_intro)

        if len(scoped_indices) == 0:
            global_passing_papers = 0
            if is_filtered and mode == "hybrid_rerank":
                global_res = self.retrieve(
                    query,
                    category="all",
                    selected_doc_ids=None,
                    exclude_intro=False,
                    top_k=top_k,
                    compare_mode=compare_mode,
                    mode="hybrid_rerank",
                    score_threshold=threshold,
                )
                global_passing_papers = len({h.doc_id for h in global_res.hits})
            return RetrievalResult(
                hits=[],
                scoped_paper_count=0,
                total_paper_count=len(self.all_doc_ids),
                global_passing_paper_count=global_passing_papers,
                mode=mode,
            )

        expanded = expand_bilingual_query(query, profiles_by_doc=self.profiles_by_doc)
        q_authors, q_years = _extract_query_author_year_hints(query)
        en_terms = " ".join(re.findall(r"[A-Za-z0-9\-_.]+", expanded)).strip()

        # 1. Exact dense cosine similarity via in-memory numpy matrix (1-5ms for personal libraries)
        q_vec = self.embedder.encode_query(query)
        vec_scores_all = self.vectors @ q_vec

        # 2. Lexical score (SQLite FTS5 + BM25Okapi blend)
        if self.bm25 is not None:
            q_tokens = tokenize_academic(expanded)
            bm25_scores_all = np.asarray(self.bm25.get_scores(q_tokens), dtype=np.float32)
            if en_terms:
                en_tokens = tokenize_academic(en_terms)
                en_bm25_scores_all = np.asarray(self.bm25.get_scores(en_tokens), dtype=np.float32)
            else:
                en_bm25_scores_all = bm25_scores_all
        else:
            bm25_scores_all = np.zeros(len(self.chunks), dtype=np.float32)
            en_bm25_scores_all = bm25_scores_all

        if self.db is not None and mode != "vector_only" and hasattr(self.db, "search_fts"):
            try:
                fts_hits = self.db.search_fts(
                    expanded,
                    allowed_doc_ids=set(selected_doc_ids) if selected_doc_ids else None,
                    exclude_intro=exclude_intro,
                    limit=max(48, top_k * 6),
                )
                if fts_hits:
                    max_b = float(np.max(bm25_scores_all)) if len(bm25_scores_all) > 0 else 1.0
                    scale = max(1.0, max_b)
                    for cid, f_sc in fts_hits.items():
                        ci = self._chunk_idx_by_id.get(cid)
                        if ci is not None:
                            bm25_scores_all[ci] = max(float(bm25_scores_all[ci]), float(f_sc) * scale)
                            if en_terms:
                                en_bm25_scores_all[ci] = max(float(en_bm25_scores_all[ci]), float(f_sc) * scale)
            except Exception:
                pass

        def _rrf_for_pool(
            pool_indices: np.ndarray,
            bm25_arr: np.ndarray,
            *,
            top_vec: int = 36,
            top_bm25: int = 36,
        ) -> dict[int, float]:
            if len(pool_indices) == 0:
                return {}
            v_sub = vec_scores_all[pool_indices]
            b_sub = bm25_arr[pool_indices]
            v_ord = np.argsort(-v_sub)
            b_ord = np.argsort(-b_sub)
            out: dict[int, float] = {}
            rrf_k = 60.0
            for rank, local_i in enumerate(v_ord[:top_vec]):
                g_i = int(pool_indices[local_i])
                out[g_i] = out.get(g_i, 0.0) + 1.0 / (rrf_k + rank + 1)
            for rank, local_i in enumerate(b_ord[:top_bm25]):
                if b_sub[local_i] <= 0:
                    continue
                g_i = int(pool_indices[local_i])
                out[g_i] = out.get(g_i, 0.0) + 1.0 / (rrf_k + rank + 1)
            return out

        is_zh_doc = lambda c: c.get("category") == "学位论文" or c.get("language") == "zh"
        scoped_en = np.array([i for i in scoped_indices if not is_zh_doc(self.chunks[i])], dtype=np.int64)
        scoped_zh = np.array([i for i in scoped_indices if is_zh_doc(self.chunks[i])], dtype=np.int64)
        is_bilingual_zh_query = bool(len(scoped_en) > 0 and len(scoped_zh) > 0 and detect_zh(query))

        if mode == "vector_only":
            vec_sub = vec_scores_all[scoped_indices]
            vec_order = np.argsort(-vec_sub)
            cand_local = vec_order[: max(top_k, 28)]
            rrf_map = {int(scoped_indices[i]): float(vec_sub[i]) for i in cand_local}
            cand_indices = [int(scoped_indices[i]) for i in cand_local][:28]
        elif mode == "bm25_only":
            bm25_sub = bm25_scores_all[scoped_indices]
            bm25_order = np.argsort(-bm25_sub)
            cand_local = bm25_order[: max(top_k, 28)]
            rrf_map = {int(scoped_indices[i]): float(bm25_sub[i]) for i in cand_local}
            cand_indices = [int(scoped_indices[i]) for i in cand_local][:28]
        elif is_bilingual_zh_query:
            en_rrf = _rrf_for_pool(scoped_en, en_bm25_scores_all, top_vec=36, top_bm25=36)
            zh_rrf = _rrf_for_pool(scoped_zh, bm25_scores_all, top_vec=24, top_bm25=24)
            en_top = sorted(en_rrf.items(), key=lambda kv: kv[1], reverse=True)[:24]
            zh_top = sorted(zh_rrf.items(), key=lambda kv: kv[1], reverse=True)[:10]
            rrf_map = {**en_rrf, **zh_rrf}
            # Interleave EN & ZH so hybrid_no_rerank represents both pools instead of ZH sweeping Top-K
            cand_indices = []
            for idx in range(max(len(en_top), len(zh_top))):
                if idx < len(en_top):
                    cand_indices.append(en_top[idx][0])
                if idx < len(zh_top):
                    cand_indices.append(zh_top[idx][0])
        else:
            rrf_map = _rrf_for_pool(scoped_indices, bm25_scores_all, top_vec=36, top_bm25=36)
            cand_indices = [idx for idx, _ in sorted(rrf_map.items(), key=lambda kv: kv[1], reverse=True)[:28]]

        if mode in {"vector_only", "bm25_only", "hybrid_no_rerank", "hybrid_rrf"}:
            scored_hits: list[RetrievalHit] = []
            for g_i in cand_indices[:top_k]:
                c = self.chunks[g_i]
                scored_hits.append(
                    self._to_hit(
                        c,
                        bm25_score=float(bm25_scores_all[g_i]),
                        vector_score=float(vec_scores_all[g_i]),
                        rrf_score=float(rrf_map[g_i]),
                        rerank_score=float(vec_scores_all[g_i]),
                        final_score=float(rrf_map[g_i]),
                    )
                )
            return RetrievalResult(
                hits=scored_hits,
                scoped_paper_count=scoped_paper_count,
                total_paper_count=len(self.all_doc_ids),
                expanded_query=expanded,
                mode=mode,
            )

        # 3. Rerank with paper identity prefix + full bilingual expanded query (preserves Chinese intent tokens)
        en_query = expanded if detect_zh(query) else (en_terms if len(en_terms) >= 4 else query)

        en_idx = [i for i in cand_indices if not is_zh_doc(self.chunks[i])]
        zh_idx = [i for i in cand_indices if is_zh_doc(self.chunks[i])]

        rerank_scores: dict[int, float] = {}
        if en_idx:
            en_passages = [
                f"{self.chunks[i]['short_label']} ({self.chunks[i]['title'][:70]}) | "
                f"{self.chunks[i].get('section', 'Body')}: {self.chunks[i]['text']}"
                for i in en_idx
            ]
            for idx, sc in zip(en_idx, self.reranker.score(en_query, en_passages)):
                rerank_scores[idx] = sc
        if zh_idx:
            zh_passages = [
                f"{self.chunks[i]['short_label']} ({self.chunks[i]['title'][:50]}) | "
                f"{self.chunks[i].get('section', 'Body')}: {self.chunks[i]['text']}"
                for i in zh_idx
            ]
            for idx, sc in zip(zh_idx, self.reranker.score(expanded, zh_passages)):
                rerank_scores[idx] = sc

        has_zh_author = any(detect_zh(a) for a in q_authors)
        wants_zh_thesis = has_zh_author or any(k in query for k in ("中文", "学位论文", "硕士论文"))

        # Calibrated score = cross-encoder + bge-m3 cross-lingual cosine + section weight + explicit author/year affinity
        final_scores: dict[int, float] = {}
        for g_i in cand_indices:
            c = self.chunks[g_i]
            rr_sc = rerank_scores.get(g_i, 0.0)
            vec_sc = max(0.0, float(vec_scores_all[g_i]))
            sec = c.get("section", "Body")
            if sec == "Methods":
                sec_mult = 1.12
            elif sec == "Results":
                sec_mult = 1.10
            elif sec == "Abstract" and not (c.get("category") == "学位论文" and int(c.get("page_num", 1)) > 6):
                sec_mult = 1.03
            elif sec == "Introduction":
                sec_mult = 0.88
            else:
                sec_mult = 1.0
            meta_boost = self._metadata_affinity(c, q_authors, q_years)
            # Calibrate ZH-EN score parity at document level unless user explicitly asks for Chinese thesis/author
            lang_cal = 0.12 if (not is_zh_doc(c) and detect_zh(query) and not wants_zh_thesis) else 0.0
            final_scores[g_i] = (0.55 * rr_sc + 0.45 * vec_sc + lang_cal) * sec_mult + meta_boost

        min_rr_floor = min(threshold, 0.05)
        passing_indices = [
            i
            for i in sorted(cand_indices, key=lambda idx: final_scores.get(idx, 0.0), reverse=True)
            if rerank_scores.get(i, 0.0) >= threshold
            or (rerank_scores.get(i, 0.0) >= min_rr_floor and final_scores.get(i, 0.0) >= (threshold + 0.14))
        ]

        if not passing_indices and is_filtered:
            global_res = self.retrieve(
                query,
                category="all",
                selected_doc_ids=None,
                exclude_intro=False,
                top_k=top_k,
                compare_mode=compare_mode,
                mode="hybrid_rerank",
                score_threshold=threshold,
            )
            return RetrievalResult(
                hits=[],
                scoped_paper_count=scoped_paper_count,
                total_paper_count=len(self.all_doc_ids),
                global_passing_paper_count=len({h.doc_id for h in global_res.hits}),
                expanded_query=expanded,
                mode=mode,
            )

        selected_hits: list[RetrievalHit] = []
        # Enforce per-doc diversity cap + bilingual ZH cap when searching global pool
        doc_cap = max_per_paper if (compare_mode or scoped_paper_count >= 3) else top_k
        enforce_zh_cap = (
            len(scoped_en) > 0
            and len(scoped_zh) > 0
            and not selected_doc_ids
            and not wants_zh_thesis
            and (not category or category == "all")
        )
        zh_cap = (1 if top_k <= 6 else 2) if enforce_zh_cap else top_k
        abs_cap = max(3, top_k // 2) if top_k >= 6 else top_k
        non_abs_avail = sum(1 for i in passing_indices if self.chunks[i].get("section") != "Abstract")
        enforce_abs_cap = non_abs_avail >= (top_k - abs_cap)
        zh_selected = 0
        abs_selected = 0
        per_doc_counts: dict[str, int] = {}
        deferred: list[int] = []
        for g_i in passing_indices:
            c = self.chunks[g_i]
            zh_doc = is_zh_doc(c)
            if zh_doc and zh_selected >= zh_cap:
                continue
            doc_id = c["doc_id"]
            eff_doc_cap = 1 if (enforce_zh_cap and zh_doc) else doc_cap
            if per_doc_counts.get(doc_id, 0) >= eff_doc_cap:
                continue
            is_abs = c.get("section") == "Abstract"
            if enforce_abs_cap and is_abs and abs_selected >= abs_cap:
                deferred.append(g_i)
                continue
            per_doc_counts[doc_id] = per_doc_counts.get(doc_id, 0) + 1
            if zh_doc:
                zh_selected += 1
            if is_abs:
                abs_selected += 1
            selected_hits.append(
                self._to_hit(
                    c,
                    bm25_score=float(bm25_scores_all[g_i]),
                    vector_score=float(vec_scores_all[g_i]),
                    rrf_score=float(rrf_map[g_i]),
                    rerank_score=float(rerank_scores.get(g_i, 0.0)),
                    final_score=float(final_scores.get(g_i, 0.0)),
                )
            )
            if len(selected_hits) >= top_k:
                break
        if len(selected_hits) < top_k and deferred:
            for g_i in deferred:
                c = self.chunks[g_i]
                zh_doc = is_zh_doc(c)
                if zh_doc and zh_selected >= zh_cap:
                    continue
                doc_id = c["doc_id"]
                eff_doc_cap = 1 if (enforce_zh_cap and zh_doc) else doc_cap
                if per_doc_counts.get(doc_id, 0) >= eff_doc_cap:
                    continue
                per_doc_counts[doc_id] = per_doc_counts.get(doc_id, 0) + 1
                if zh_doc:
                    zh_selected += 1
                selected_hits.append(
                    self._to_hit(
                        c,
                        bm25_score=float(bm25_scores_all[g_i]),
                        vector_score=float(vec_scores_all[g_i]),
                        rrf_score=float(rrf_map[g_i]),
                        rerank_score=float(rerank_scores.get(g_i, 0.0)),
                        final_score=float(final_scores.get(g_i, 0.0)),
                    )
                )
                if len(selected_hits) >= top_k:
                    break

        return RetrievalResult(
            hits=selected_hits,
            scoped_paper_count=scoped_paper_count,
            total_paper_count=len(self.all_doc_ids),
            global_passing_paper_count=len({h.doc_id for h in selected_hits}),
            expanded_query=expanded,
            mode=mode,
        )

    @staticmethod
    def _to_hit(
        c: dict[str, Any],
        *,
        bm25_score: float,
        vector_score: float,
        rrf_score: float,
        rerank_score: float,
        final_score: float,
    ) -> RetrievalHit:
        return RetrievalHit(
            chunk_id=c["chunk_id"],
            doc_id=c["doc_id"],
            filename=c["filename"],
            rel_path=c["rel_path"],
            category=c["category"],
            category_label=c["category_label"],
            title=c["title"],
            authors=c["authors"],
            year=c["year"],
            year_label=c["year_label"],
            short_label=c["short_label"],
            doi=c.get("doi", ""),
            page_num=int(c["page_num"]),
            page_start=int(c.get("page_start", c["page_num"])),
            page_end=int(c.get("page_end", c["page_num"])),
            language=c["language"],
            section=c.get("section", "Body"),
            section_hint=c.get("section_hint", c.get("section", "")),
            weight=float(c.get("weight", 1.0)),
            is_caption_or_table=bool(c["is_caption_or_table"]),
            text=c["text"],
            highlight_probe=c["highlight_probe"],
            bm25_score=round(bm25_score, 4),
            vector_score=round(vector_score, 4),
            rrf_score=round(rrf_score, 5),
            rerank_score=round(rerank_score, 4),
            final_score=round(final_score, 4),
        )


def detect_zh(text: str) -> bool:
    return any("\u4e00" <= ch <= "\u9fff" for ch in text)
