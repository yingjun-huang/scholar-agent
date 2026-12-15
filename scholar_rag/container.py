"""Central dependency injection container (AppContainer) managing v3 lifecycle & resources."""

from __future__ import annotations

import logging
import threading
from pathlib import Path
from typing import Any

from scholar_rag.config import Settings
from scholar_rag.db import ScholarDB
from scholar_rag.embeddings import LocalBgeM3OnnxEmbedder, LocalBgeReranker
from scholar_rag.graph_agent import ScholarLangGraphAgent
from scholar_rag.graph_agent.contracts import HarnessConfig
from scholar_rag.graph_agent.skill_loader import SkillLoader
from scholar_rag.llm import OpenAICompatLLM
from scholar_rag.pdf_render import PdfPageRenderer
from scholar_rag.pipeline import ScholarRAGPipeline
from scholar_rag.providers.gpu_guard import release_cuda_cache
from scholar_rag.providers.llm_cache import SqliteLLMCache
from scholar_rag.retrieval import HybridAcademicRetriever
from scholar_rag.citation_graph import CitationGraph
from scholar_rag.workbench import build_library_citation_graph
from scholar_rag.services.event_bus import EventBus
from scholar_rag.services.ingest_worker import IngestWorker
from scholar_rag.services.memory_service import SessionMemoryService
from scholar_rag.storage.fts import ensure_fts_populated

logger = logging.getLogger(__name__)


class AppContainer:
    """Unified DI container holding SQLite repository, exact numpy vector index, EventBus, IngestWorker & LangGraph pipeline."""

    def __init__(
        self,
        *,
        settings: Settings,
        db: ScholarDB,
        retriever: HybridAcademicRetriever,
        pipeline: ScholarRAGPipeline,
        renderer: PdfPageRenderer,
        vector_store: Any = None,
        event_bus: EventBus | None = None,
        memory_service: SessionMemoryService | None = None,
        llm_cache: SqliteLLMCache | None = None,
        ingest_worker: IngestWorker | None = None,
        uploads_root: Path | None = None,
        in_memory_qdrant: bool = False,
    ) -> None:
        self.settings = settings
        self.db = db
        self.retriever = retriever
        self.pipeline = pipeline
        self.renderer = renderer
        self.uploads_root = uploads_root or (settings.db_path.parent / "uploads")
        if self.uploads_root not in getattr(self.renderer, "extra_roots", []):
            self.renderer.extra_roots.append(self.uploads_root)
        self._index_lock = threading.Lock()
        self.library_graph = build_library_citation_graph(db)

        self.db.init_schema()
        with self.db.connection(write=True) as conn:
            try:
                ensure_fts_populated(conn)
            except Exception as exc:
                logger.warning("FTS5 backfill skipped: %s", exc)

        self.event_bus = event_bus or EventBus()
        self.memory_service = memory_service or SessionMemoryService(self.db, embedder=self.retriever.embedder)
        if getattr(self.memory_service, "embedder", None) is None and getattr(self.retriever, "embedder", None) is not None:
            self.memory_service.embedder = self.retriever.embedder
        eff_cache_path = (
            settings.llm_cache_path
            if settings.llm_cache_path.parent == settings.db_path.parent
            else (settings.db_path.parent / "llm_cache.db")
        )
        self.llm_cache = llm_cache or SqliteLLMCache(eff_cache_path, enabled=settings.llm_cache_enabled)

        live_llm = getattr(self.pipeline, "live_llm", None)
        if live_llm is not None and hasattr(live_llm, "attach_cache"):
            live_llm.attach_cache(self.llm_cache)

        # Pure SQLite + in-memory numpy exact cosine retrieval (zero Qdrant lock overhead for personal libraries)
        self.vector_store = vector_store

        # Wire v3 hybrid retrieval deps (SQLite + numpy exact vectors + BM25/FTS5 + CitationGraph + PaperProfiles)
        self.citation_graph = self._build_citation_graph()
        self.retriever.db = self.db
        self.retriever.citation_graph = self.citation_graph
        self.retriever.profiles_by_doc = self.db.list_paper_profiles()

        self.graph_agent = ScholarLangGraphAgent(
            db=self.db,
            retriever=self.retriever,
            citation_graph=self.citation_graph,
            llm_mode=self.pipeline.llm_mode,
            live_llm=live_llm,
            memory_service=self.memory_service,
            harness_config=HarnessConfig(),
            skill_loader=SkillLoader(),
        )

        self.ingest_worker = ingest_worker or IngestWorker(
            db=self.db,
            uploads_root=self.uploads_root,
            embedder=self.retriever.embedder,
            event_bus=self.event_bus,
            index_lock=self._index_lock,
            on_indexed=self._after_doc_indexed,
        )

    def _build_citation_graph(self) -> CitationGraph:
        papers_map = {p["doc_id"]: p for p in self.db.list_papers()}
        return CitationGraph(self.db.list_paper_citations(), papers_map)

    def _after_doc_indexed(self, _persisted: dict[str, Any] | None = None) -> None:
        self.reload_index()

    def reload_index(self) -> None:
        """Reload SQLite chunks, exact numpy vectors, retriever, CitationGraph & GraphAgent."""
        chunks, vectors = self.db.load_all_chunks_with_papers()
        self.citation_graph = self._build_citation_graph()
        profiles = self.db.list_paper_profiles()
        self.retriever.reload_corpus(
            chunks,
            vectors,
            citation_graph=self.citation_graph,
            profiles_by_doc=profiles,
        )
        self.graph_agent.citation_graph = self.citation_graph
        self.library_graph = build_library_citation_graph(self.db)

    def start(self) -> None:
        self.ingest_worker.start()

    def close(self) -> None:
        try:
            self.ingest_worker.stop(timeout=5.0)
        except Exception:
            pass
        release_cuda_cache()

    @classmethod
    def from_settings(cls, settings: Settings | None = None, *, in_memory_qdrant: bool = False) -> AppContainer:
        cfg = settings or Settings.from_env()
        db = ScholarDB(cfg.db_path)
        db.init_schema()
        chunks, vectors = db.load_all_chunks_with_papers()

        embedder = LocalBgeM3OnnxEmbedder(cfg.bge_m3_snapshot_dir)
        reranker = LocalBgeReranker(cfg.bge_reranker_snapshot_dir)
        retriever = HybridAcademicRetriever(
            chunks=chunks,
            vectors=vectors,
            embedder=embedder,
            reranker=reranker,
            rerank_threshold=cfg.rerank_score_threshold,
        )
        live_llm = None
        if cfg.llm_mode == "live" and cfg.llm_api_key:
            live_llm = OpenAICompatLLM(
                api_key=cfg.llm_api_key,
                base_url=cfg.llm_base_url,
                model=cfg.llm_model,
                timeout_seconds=cfg.llm_timeout_seconds,
                max_tokens=cfg.llm_max_tokens,
            )
        pipeline = ScholarRAGPipeline(
            db=db,
            retriever=retriever,
            llm_mode=cfg.llm_mode,
            live_llm=live_llm,
            compare_min_papers=cfg.compare_min_papers,
            max_chunks_per_paper_compare=cfg.max_chunks_per_paper_compare,
            max_chunks_total=cfg.max_chunks_total,
        )
        uploads_root = cfg.db_path.parent / "uploads"
        renderer = PdfPageRenderer(cfg.corpus_dir, extra_roots=[uploads_root])
        return cls(
            settings=cfg,
            db=db,
            retriever=retriever,
            pipeline=pipeline,
            renderer=renderer,
            uploads_root=uploads_root,
            in_memory_qdrant=in_memory_qdrant,
        )
