"""FastAPI entrypoint wiring AppContainer, modular /api routers, and static frontend SPA."""

from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from scholar_rag.api_routers import build_legacy_v1_router
from scholar_rag.config import Settings
from scholar_rag.container import AppContainer
from scholar_rag.pa_compat import build_pa_router

# Backward-compatible symbol preserved for existing tests & scripts
AppRuntime = AppContainer


def build_default_runtime(settings: Settings | None = None, *, in_memory_qdrant: bool = False) -> AppContainer:
    return AppContainer.from_settings(settings, in_memory_qdrant=in_memory_qdrant)


def create_app(runtime: AppContainer | None = None) -> FastAPI:
    holder: dict[str, AppContainer | None] = {"rt": runtime}

    def get_rt() -> AppContainer:
        if holder["rt"] is None:
            holder["rt"] = build_default_runtime()
            holder["rt"].start()
        application.state.runtime = holder["rt"]
        return holder["rt"]  # type: ignore[return-value]

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        if holder["rt"] is None:
            holder["rt"] = build_default_runtime()
        _app.state.runtime = holder["rt"]
        holder["rt"].start()
        try:
            yield
        finally:
            if holder["rt"] is not None:
                holder["rt"].close()

    application = FastAPI(title="ScholarAgent Local API", lifespan=lifespan)
    if runtime is not None:
        application.state.runtime = runtime
    application.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_methods=["*"],
        allow_headers=["*"],
    )
    application.include_router(build_legacy_v1_router(get_rt))
    application.include_router(build_pa_router(get_rt))

    frontend_dist = Path(__file__).resolve().parent.parent / "frontend" / "dist"
    assets_dir = frontend_dist / "assets"
    if assets_dir.exists():
        application.mount("/assets", StaticFiles(directory=str(assets_dir)), name="frontend-assets")

    if frontend_dist.exists():
        @application.get("/{full_path:path}")
        def spa_fallback(full_path: str) -> Any:
            if full_path.startswith("api/"):
                raise HTTPException(status_code=404, detail="API endpoint not found")
            cand = (frontend_dist / full_path).resolve()
            if full_path and cand.is_relative_to(frontend_dist.resolve()) and cand.exists() and cand.is_file():
                return FileResponse(str(cand))
            index_html = frontend_dist / "index.html"
            if index_html.exists():
                return FileResponse(str(index_html))
            raise HTTPException(status_code=404, detail="Frontend bundle not found")

    return application


app = create_app()
