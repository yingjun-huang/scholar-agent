"""NetworkX directed citation graph with Cross-Encoder gated 1-hop evidence expansion."""

from __future__ import annotations

from collections import Counter
from typing import Any

import networkx as nx


class CitationGraph:
    """In-library citation graph built from SQLite paper_citations & papers metadata."""

    def __init__(self, edges: list[dict[str, str]], papers_by_doc: dict[str, dict[str, Any]]) -> None:
        self.graph = nx.DiGraph()
        self.papers_by_doc = papers_by_doc
        for did, meta in papers_by_doc.items():
            self.graph.add_node(
                did,
                paper_id=int(meta.get("paper_id") or meta.get("id") or 0),
                short_label=str(meta.get("short_label") or did),
                title=str(meta.get("title") or ""),
                year=meta.get("year"),
            )
        for e in edges:
            src = e.get("src_doc_id") or ""
            dst = e.get("dst_doc_id") or ""
            if src and dst and src != dst:
                self.graph.add_edge(
                    src,
                    dst,
                    raw_ref=str(e.get("raw_ref") or ""),
                    match_type=str(e.get("match_type") or "author_year"),
                )

    def cites(self, doc_id: str) -> list[dict[str, Any]]:
        if doc_id not in self.graph:
            return []
        return [
            {
                "doc_id": dst,
                "paper_id": int(self.graph.nodes[dst].get("paper_id") or 0),
                "short_label": self.graph.nodes[dst].get("short_label", dst),
                "title": self.graph.nodes[dst].get("title", ""),
                "match_type": self.graph.edges[doc_id, dst].get("match_type", ""),
            }
            for dst in self.graph.successors(doc_id)
        ]

    def cited_by(self, doc_id: str) -> list[dict[str, Any]]:
        if doc_id not in self.graph:
            return []
        return [
            {
                "doc_id": src,
                "paper_id": int(self.graph.nodes[src].get("paper_id") or 0),
                "short_label": self.graph.nodes[src].get("short_label", src),
                "title": self.graph.nodes[src].get("title", ""),
                "match_type": self.graph.edges[src, doc_id].get("match_type", ""),
            }
            for src in self.graph.predecessors(doc_id)
        ]

    def top_cited(self, limit: int = 10) -> list[dict[str, Any]]:
        """Return library-wide top most-cited papers sorted by in-degree inside the local corpus."""
        scored: list[tuple[int, int, str]] = []
        for did in self.graph.nodes:
            indeg = int(self.graph.in_degree(did))
            outdeg = int(self.graph.out_degree(did))
            if indeg > 0 or outdeg > 0:
                scored.append((indeg, outdeg, did))
        scored.sort(key=lambda x: (-x[0], -x[1], x[2]))
        out: list[dict[str, Any]] = []
        for indeg, outdeg, did in scored[: max(1, limit)]:
            node = self.graph.nodes[did]
            citers = [
                str(self.graph.nodes[src].get("short_label") or src)
                for src in self.graph.predecessors(did)
            ][:6]
            out.append(
                {
                    "doc_id": did,
                    "paper_id": int(node.get("paper_id") or 0),
                    "short_label": node.get("short_label", did),
                    "title": node.get("title", ""),
                    "year": node.get("year"),
                    "cited_by_count": indeg,
                    "cites_count": outdeg,
                    "sample_citers": citers,
                }
            )
        return out

    def co_cited(self, doc_id: str, limit: int = 5) -> list[dict[str, Any]]:
        """Find papers frequently co-cited with doc_id (bibliographic coupling + co-citation)."""
        if doc_id not in self.graph:
            return []
        counts: Counter[str] = Counter()
        for citer in self.graph.predecessors(doc_id):
            for sib in self.graph.successors(citer):
                if sib != doc_id:
                    counts[sib] += 1
        for ref in self.graph.successors(doc_id):
            for sib in self.graph.predecessors(ref):
                if sib != doc_id:
                    counts[sib] += 1
        out: list[dict[str, Any]] = []
        for did, freq in counts.most_common(limit):
            node = self.graph.nodes.get(did, {})
            out.append(
                {
                    "doc_id": did,
                    "paper_id": int(node.get("paper_id") or 0),
                    "short_label": node.get("short_label", did),
                    "title": node.get("title", ""),
                    "shared_links": freq,
                }
            )
        return out

    def one_hop_neighbors(self, seed_doc_ids: list[str], *, exclude_docs: set[str] | None = None) -> list[str]:
        seen = set(exclude_docs or set()) | set(seed_doc_ids)
        neighbors: list[str] = []
        for sd in seed_doc_ids:
            if sd not in self.graph:
                continue
            for nb in list(self.graph.successors(sd)) + list(self.graph.predecessors(sd)):
                if nb not in seen:
                    seen.add(nb)
                    neighbors.append(nb)
        return neighbors

    def ce_gated_1hop_expand(
        self,
        *,
        seed_doc_ids: list[str],
        query: str,
        reranker: Any,
        chunks_by_doc: dict[str, list[dict[str, Any]]],
        raw_ce_threshold: float = 0.0,
        limit: int = 2,
        allowed_doc_ids: set[str] | None = None,
        exclude_intro: bool = False,
    ) -> list[tuple[dict[str, Any], float]]:
        """Score top chunks from 1-hop citation neighbors with Cross-Encoder and admit ONLY above raw gate."""
        neighbors = self.one_hop_neighbors(seed_doc_ids)
        if allowed_doc_ids is not None:
            neighbors = [d for d in neighbors if d in allowed_doc_ids]
        if not neighbors:
            return []
        cands: list[dict[str, Any]] = []
        for did in neighbors[:10]:
            doc_chunks = [
                c
                for c in (chunks_by_doc.get(did) or [])
                if float(c.get("weight", 1.0)) > 0.0
                and c.get("section") != "References"
                and (not exclude_intro or c.get("section") != "Introduction")
            ]
            # Prefer Methods / Results chunks cleanly
            doc_chunks.sort(key=lambda c: (0 if c.get("section") in {"Methods", "Results"} else 1, c.get("chunk_index", 0)))
            cands.extend(doc_chunks[:2])
        if not cands:
            return []

        passages = [f"{c.get('short_label', '')} | {c.get('section', '')} | {c.get('text', '')[:900]}" for c in cands]
        if hasattr(reranker, "score_raw_logits"):
            raw_scores = reranker.score_raw_logits(query, passages)
        else:
            raw_scores = reranker.score(query, passages)

        admitted: list[tuple[dict[str, Any], float]] = []
        for c, raw_sc in zip(cands, raw_scores):
            if float(raw_sc) >= raw_ce_threshold:
                admitted.append((c, float(raw_sc)))
        admitted.sort(key=lambda x: x[1], reverse=True)
        return admitted[:limit]
