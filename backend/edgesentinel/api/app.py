"""FastAPI application factory."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from edgesentinel.api.routes import live, model, sessions
from edgesentinel.api.schemas import ErrorResponse
from edgesentinel.container import Container, build_container, load_model
from edgesentinel.domain.errors import (
    ConflictError,
    EdgeSentinelError,
    ModelLoadError,
    NotFoundError,
    RuleViolationError,
)

_HTTP_STATUS: dict[type[EdgeSentinelError], int] = {
    NotFoundError: 404,
    ConflictError: 409,
    RuleViolationError: 422,
    ModelLoadError: 422,
}


def create_app(container: Container | None = None, run_worker: bool = True) -> FastAPI:
    container = container or build_container()

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        load_model(container)
        if run_worker:
            container.worker.start()
        yield
        container.worker.stop()
        container.database.close()

    app = FastAPI(
        title="EdgeSentinel host API",
        version="0.1.0",
        lifespan=lifespan,
        docs_url="/api/docs",
        openapi_url="/api/openapi.json",
        responses={code: {"model": ErrorResponse} for code in (404, 409)},
    )
    app.state.container = container
    app.add_exception_handler(EdgeSentinelError, _on_domain_error)
    for module in (live, sessions, model):
        app.include_router(module.router, prefix="/api")
    _mount_frontend(app, container.settings.frontend_dist)
    return app


async def _on_domain_error(_: Request, error: Exception) -> JSONResponse:
    assert isinstance(error, EdgeSentinelError)
    return JSONResponse(
        status_code=_HTTP_STATUS.get(type(error), 500),
        content={"error": {"code": error.code, "message": str(error)}},
    )


def _mount_frontend(app: FastAPI, dist: Path) -> None:
    """Serve the built dashboard, so the demo needs one process and no internet."""
    index = dist / "index.html"
    if not index.exists():
        return
    app.mount("/assets", StaticFiles(directory=dist / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    def spa(path: str) -> FileResponse:
        if path.startswith("api/"):
            raise HTTPException(404)
        return FileResponse(index)  # client-side routes such as /history/3
