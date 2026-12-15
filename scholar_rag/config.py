"""Configuration management for ScholarRAG."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path


def _load_env_file(path: Path) -> None:
    if not path.exists():
        return
    try:
        from dotenv import load_dotenv  # type: ignore

        load_dotenv(path, override=False)
        return
    except ImportError:
        pass
    for raw in path.read_text(encoding="utf-8", errors="ignore").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        k = k.strip()
        v = v.strip().strip('"').strip("'")
        if k and k not in os.environ:
            os.environ[k] = v


def _default_project_root() -> Path:
    return Path(__file__).resolve().parent.parent


def _resolve_hf_snapshot(env_var: str, model_folder: str) -> Path:
    explicit = os.getenv(env_var, "").strip()
    if explicit:
        return Path(explicit)
    hub_root = Path.home() / ".cache" / "huggingface" / "hub" / model_folder / "snapshots"
    if hub_root.exists():
        snapshots = sorted([p for p in hub_root.iterdir() if p.is_dir()])
        if snapshots:
            return snapshots[-1]
    return hub_root


@dataclass
class Settings:
    project_root: Path = field(default_factory=_default_project_root)
    app_name: str = "scholar-rag"
    host: str = "127.0.0.1"
    port: int = 8010

    corpus_dir: Path = field(default_factory=lambda: _default_project_root().parent / "literature_corpus")
    db_path: Path = field(default_factory=lambda: _default_project_root() / "data" / "scholar_rag.db")
    qdrant_dir: Path = field(default_factory=lambda: _default_project_root() / "data" / "qdrant")
    assets_dir: Path = field(default_factory=lambda: _default_project_root() / "data" / "assets")
    llm_cache_path: Path = field(default_factory=lambda: _default_project_root() / "data" / "llm_cache.db")
    llm_cache_enabled: bool = False
    enable_docling: bool = True
    ingestion_report_path: Path = field(
        default_factory=lambda: _default_project_root() / "data" / "ingestion_report.json"
    )

    llm_mode: str = "offline_mock"  # "offline_mock" or "live"
    llm_api_key: str = ""
    llm_base_url: str = "https://api.deepseek.com"
    llm_model: str = "deepseek-chat"
    llm_timeout_seconds: int = 90
    llm_max_tokens: int = 4096

    bge_m3_snapshot_dir: Path = field(
        default_factory=lambda: _resolve_hf_snapshot("BGE_M3_SNAPSHOT_DIR", "models--BAAI--bge-m3")
    )
    bge_reranker_snapshot_dir: Path = field(
        default_factory=lambda: _resolve_hf_snapshot(
            "BGE_RERANKER_SNAPSHOT_DIR", "models--BAAI--bge-reranker-base"
        )
    )

    rerank_score_threshold: float = 0.28
    compare_min_papers: int = 2
    max_chunks_per_paper_compare: int = 2
    max_chunks_total: int = 10

    @classmethod
    def from_env(cls, env_file: Path | None = None) -> "Settings":
        root = _default_project_root()
        target_env = env_file or (root / ".env")
        _load_env_file(target_env)

        os.environ.setdefault("HF_HUB_OFFLINE", os.getenv("HF_HUB_OFFLINE", "1"))

        def _rel(val: str, default: Path) -> Path:
            if not val.strip():
                return default
            p = Path(val.strip())
            return p if p.is_absolute() else (root / p).resolve()

        llm_key = os.getenv("LLM_API_KEY", "").strip() or os.getenv("DEEPSEEK_API_KEY", "").strip()
        llm_base = (
            os.getenv("LLM_BASE_URL", "").strip()
            or os.getenv("DEEPSEEK_BASE_URL", "").strip()
            or "https://api.deepseek.com"
        )
        llm_model = (
            os.getenv("LLM_MODEL", "").strip()
            or os.getenv("DEEPSEEK_MODEL", "").strip()
            or "deepseek-chat"
        )
        llm_mode = os.getenv("LLM_MODE", "offline_mock").strip().lower()
        if llm_mode not in {"offline_mock", "live"}:
            llm_mode = "offline_mock"

        return cls(
            project_root=root,
            app_name=os.getenv("APP_NAME", "scholar-rag"),
            host=os.getenv("HOST", "127.0.0.1"),
            port=int(os.getenv("PORT", "8010")),
            corpus_dir=_rel(os.getenv("CORPUS_DIR", ""), root.parent / "literature_corpus"),
            db_path=_rel(os.getenv("DB_PATH", ""), root / "data" / "scholar_rag.db"),
            qdrant_dir=_rel(os.getenv("QDRANT_DIR", ""), root / "data" / "qdrant"),
            assets_dir=_rel(os.getenv("ASSETS_DIR", ""), root / "data" / "assets"),
            llm_cache_path=_rel(os.getenv("LLM_CACHE_PATH", ""), root / "data" / "llm_cache.db"),
            llm_cache_enabled=os.getenv("LLM_CACHE_ENABLED", "0").strip().lower() in {"1", "true", "yes"},
            enable_docling=os.getenv("ENABLE_DOCLING", "1").strip().lower() in {"1", "true", "yes"},
            ingestion_report_path=_rel(
                os.getenv("INGESTION_REPORT_PATH", ""), root / "data" / "ingestion_report.json"
            ),
            llm_mode=llm_mode,
            llm_api_key=llm_key,
            llm_base_url=llm_base.rstrip("/"),
            llm_model=llm_model,
            llm_timeout_seconds=int(os.getenv("LLM_TIMEOUT_SECONDS", "90")),
            llm_max_tokens=int(os.getenv("LLM_MAX_TOKENS", "4096")),
            bge_m3_snapshot_dir=_resolve_hf_snapshot("BGE_M3_SNAPSHOT_DIR", "models--BAAI--bge-m3"),
            bge_reranker_snapshot_dir=_resolve_hf_snapshot(
                "BGE_RERANKER_SNAPSHOT_DIR", "models--BAAI--bge-reranker-base"
            ),
            rerank_score_threshold=float(os.getenv("RERANK_SCORE_THRESHOLD", "0.28")),
            compare_min_papers=int(os.getenv("COMPARE_MIN_PAPERS", "2")),
            max_chunks_per_paper_compare=int(os.getenv("MAX_CHUNKS_PER_PAPER_COMPARE", "2")),
            max_chunks_total=int(os.getenv("MAX_CHUNKS_TOTAL", "10")),
        )
