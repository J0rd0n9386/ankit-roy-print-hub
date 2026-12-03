"""FastAPI application factory for Ankit Roy Print Cloud Server."""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from server.config import ServerSettings, load_settings
from server.db import ServerDatabase
from server.routes import admin, agent, auth, membership, public, shop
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

    app = FastAPI(title=cfg.app_name, version="2.0.0", lifespan=lifespan)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[cfg.base_url] if cfg.app_env == "production" else ["http://127.0.0.1:3000", "http://localhost:3000"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.state.settings = cfg
    app.state.db = db
    app.state.ws_hub = hub

    app.include_router(membership.router)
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

    next_out_dir = Path(__file__).resolve().parent.parent / "web" / "out"
    legacy_web_dir = Path(__file__).resolve().parent / "web"
    use_next = (next_out_dir / "index.html").is_file()
    static_root = next_out_dir if use_next else legacy_web_dir

    def _register_page_aliases(slug: str, target_file: Path) -> None:
        @app.api_route(f"/{slug}", methods=["GET", "HEAD"], include_in_schema=False)
        @app.api_route(f"/{slug}/", methods=["GET", "HEAD"], include_in_schema=False)
        @app.api_route(f"/{slug}.html", methods=["GET", "HEAD"], include_in_schema=False)
        def _serve_page() -> FileResponse:
            return FileResponse(target_file)

        if use_next:
            @app.api_route(
                f"/{slug}/__next.{slug}.__PAGE__.txt",
                methods=["GET", "HEAD"],
                include_in_schema=False,
            )
            def _serve_rsc_leaf() -> FileResponse:
                candidate = next_out_dir / slug / f"__next.{slug}" / "__PAGE__.txt"
                if candidate.is_file():
                    return FileResponse(candidate, media_type="text/plain; charset=utf-8")
                return FileResponse(next_out_dir / slug / "index.txt", media_type="text/plain; charset=utf-8")

    for page_slug in ("dashboard", "admin", "setup-account", "p", "register"):
        page_file = (
            next_out_dir / page_slug / "index.html"
            if use_next
            else legacy_web_dir / (
                "index.html" if page_slug == "p" else f"{page_slug}.html"
            )
        )
        _register_page_aliases(page_slug, page_file)

    p_target = next_out_dir / "p" / "index.html" if use_next else legacy_web_dir / "index.html"

    @app.api_route("/p/{shop_slug}", methods=["GET", "HEAD"], include_in_schema=False)
    @app.api_route("/p/{shop_slug}/", methods=["GET", "HEAD"], include_in_schema=False)
    def serve_public_shop_qr_page(shop_slug: str) -> FileResponse:
        return FileResponse(p_target)

    @app.api_route("/", methods=["GET", "HEAD"])
    def root_page() -> FileResponse:
        return FileResponse(static_root / "index.html")

    app.mount("/", StaticFiles(directory=str(static_root), html=True), name="web")
    return app


app = create_app()
