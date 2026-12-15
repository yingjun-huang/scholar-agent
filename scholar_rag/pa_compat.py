"""Thin compatibility facade preserving build_pa_router and ensure_pa_schema imports."""

from __future__ import annotations

from typing import Any, Callable

from fastapi import APIRouter

from scholar_rag.api_routers import (
    build_chat_router,
    build_papers_router,
    build_system_router,
    build_writing_router,
    ensure_pa_schema,
)
from scholar_rag.api_routers.commons import _clean_nfkc, _format_ref_entry


def build_pa_router(get_runtime: Callable[[], Any]) -> APIRouter:
    """Assemble modular v3 Paper-Agent compatibility routers under /api/*."""
    router = APIRouter()
    router.include_router(build_papers_router(get_runtime))
    router.include_router(build_chat_router(get_runtime))
    router.include_router(build_writing_router(get_runtime))
    router.include_router(build_system_router(get_runtime))
    return router


__all__ = ["build_pa_router", "ensure_pa_schema", "_format_ref_entry", "_clean_nfkc"]
