"""Modular FastAPI routers replacing the monolithic pa_compat.py & api.py closures."""

from scholar_rag.api_routers.chat import build_chat_router
from scholar_rag.api_routers.commons import ensure_pa_schema
from scholar_rag.api_routers.papers import build_papers_router
from scholar_rag.api_routers.system import build_legacy_v1_router, build_system_router
from scholar_rag.api_routers.writing import build_writing_router

__all__ = [
    "ensure_pa_schema",
    "build_papers_router",
    "build_chat_router",
    "build_writing_router",
    "build_system_router",
    "build_legacy_v1_router",
]
