"""FastAPI application factory for Ankit Roy Print Cloud Server."""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from server.config import ServerSettings, load_settings
from server.db import ServerDatabase
from server.routes import admin, agent, auth, public, shop
from server.services.files import purge_expired_files
from server.services.ws_hub import AgentWebSocketHub

_ACTIVE_WS_HUB: AgentWebSocketHub | None = None


def ws_hub_ref() -> AgentWebSocketHub | None:
    return _ACTIVE_WS_HUB


def create_app(settings: ServerSettings | None = None) -> FastAPI:
    """Create and configure the Ankit Roy Print FastAPI server."""
    global _ACTIVE_WS_HUB
    cfg = settings or load_settings()
    cfg.upload_dir.mkdir(parents=True, exist_ok=True)
    db = ServerDatabase(cfg.database_path)
    db.seed_defaults(
        admin_mobile=cfg.admin_mobile,
        admin_password=cfg.admin_password,
        admin_name=cfg.admin_name,
    )
    hub = AgentWebSocketHub()
    _ACTIVE_WS_HUB = hub

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        stop_event = asyncio.Event()

        async def ttl_reaper() -> None:
            while not stop_event.is_set():
                try:
                    purge_expired_files(db, cfg.upload_dir)
                except Exception:
                    pass
                try:
                    await asyncio.wait_for(stop_event.wait(), timeout=300.0)
                except TimeoutError:
                    continue

        task = asyncio.create_task(ttl_reaper())
        try:
            yield
        finally:
            stop_event.set()
            task.cancel()

    app = FastAPI(title="Ankit Roy Print Cloud SaaS", version="2.0.0", lifespan=lifespan)
    app.state.settings = cfg
    app.state.db = db
    app.state.ws_hub = hub

    app.include_router(auth.router)
    app.include_router(admin.router)
    app.include_router(shop.router)
    app.include_router(agent.router)
    app.include_router(public.router)

    @app.get("/healthz")
    def healthz() -> dict[str, str]:
        return {"status": "ok", "service": "Ankit Roy Print"}

    @app.get("/readyz")
    def readyz() -> dict[str, str]:
        with db.connect() as conn:
            conn.execute("SELECT 1").fetchone()
        return {"status": "ready"}

    web_dir = Path(__file__).resolve().parent / "web"

    @app.get("/")
    def root_page() -> FileResponse:
        return FileResponse(web_dir / "index.html")

    app.mount("/", StaticFiles(directory=str(web_dir), html=True), name="web")
    return app


app = create_app()
