"""FastAPI application factory for Ankit Roy Print Cloud Server."""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles

from server.config import ServerSettings, load_settings
from server.db import ServerDatabase
from server.routes import admin, agent, auth, membership, public, shop
from server.services.files import purge_expired_files
from server.services.weekly_codes import ensure_weekly_free_code
from server.services.ws_hub import AgentWebSocketHub

_ACTIVE_WS_HUB: AgentWebSocketHub | None = None


def ws_hub_ref() -> AgentWebSocketHub | None:
    return _ACTIVE_WS_HUB


def _find_local_agent_zip(repo_root: Path) -> Path | None:
    for candidate in (
        repo_root / "web" / "out" / "downloads" / "Ankit_Roy_Print_Agent.zip",
        repo_root / "web" / "public" / "downloads" / "Ankit_Roy_Print_Agent.zip",
        repo_root / "dist" / "Ankit_Roy_Print_Agent.zip",
    ):
        if candidate.is_file():
            return candidate
    return None


def create_app(settings: ServerSettings | None = None) -> FastAPI:
    """Create and configure the Ankit Roy Print FastAPI server."""
    global _ACTIVE_WS_HUB
    cfg = settings or load_settings()
    cfg.upload_dir.mkdir(parents=True, exist_ok=True)
    db = ServerDatabase(cfg.database_path, database_url=cfg.database_url)
    bootstrap_shop = (
        {
            "name": cfg.bootstrap_shop_name,
            "owner": cfg.bootstrap_shop_owner,
            "mobile": cfg.bootstrap_shop_mobile,
            "password": cfg.bootstrap_shop_password,
            "free_days": cfg.bootstrap_shop_free_days,
        }
        if cfg.bootstrap_shop_name and cfg.bootstrap_shop_mobile and cfg.bootstrap_shop_password
        else None
    )
    db.seed_defaults(
        admin_mobile=cfg.admin_mobile,
        admin_password=cfg.admin_password,
        admin_name=cfg.admin_name,
        admin_email=cfg.admin_email,
        bootstrap_shop=bootstrap_shop,
    )
    ensure_weekly_free_code(db, secret_key=cfg.secret_key, grant_days=30)
    hub = AgentWebSocketHub()
    _ACTIVE_WS_HUB = hub

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        stop_event = asyncio.Event()

        async def ttl_reaper() -> None:
            while not stop_event.is_set():
                try:
                    purge_expired_files(db, cfg.upload_dir, ttl_minutes=cfg.file_ttl_minutes)
                    ensure_weekly_free_code(db, secret_key=cfg.secret_key, grant_days=30)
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
            db.close()

    app = FastAPI(title=cfg.app_name, version="2.0.0", lifespan=lifespan)
    allowed_origins = (
        list(dict.fromkeys([cfg.base_url, *cfg.cors_origins]))
        if cfg.app_env == "production"
        else list(
            dict.fromkeys(
                ["http://127.0.0.1:3000", "http://localhost:3000", cfg.base_url, *cfg.cors_origins]
            )
        )
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=allowed_origins,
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

    @app.api_route("/health", methods=["GET", "HEAD"])
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.api_route("/healthz", methods=["GET", "HEAD"])
    def healthz() -> dict[str, str]:
        return {"status": "ok", "service": "Ankit Roy Print"}

    @app.api_route("/readyz", methods=["GET", "HEAD"])
    def readyz() -> dict[str, str]:
        with db.connect() as conn:
            conn.execute("SELECT 1").fetchone()
        return {"status": "ready"}

    repo_root = Path(__file__).resolve().parent.parent

    @app.api_route("/downloads/Ankit_Roy_Print_Agent.zip", methods=["GET", "HEAD"], include_in_schema=False)
    def download_agent_archive():
        if cfg.agent_download_url:
            return RedirectResponse(
                url=cfg.agent_download_url,
                status_code=302,
                headers={"Cache-Control": "no-store"},
            )
        local_zip = _find_local_agent_zip(repo_root)
        if local_zip is not None:
            return FileResponse(
                local_zip,
                media_type="application/zip",
                filename="Ankit_Roy_Print_Agent.zip",
            )
        raise HTTPException(
            status_code=404,
            detail="Agent download archive not found. Configure AGENT_DOWNLOAD_URL.",
        )

    next_out_dir = repo_root / "web" / "out"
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

    for page_slug in ("dashboard", "admin", "superadmin", "setup-account", "p", "register"):
        page_file = (
            next_out_dir / page_slug / "index.html"
            if use_next
            else legacy_web_dir / (
                "index.html"
                if page_slug == "p"
                else ("admin.html" if page_slug == "superadmin" else f"{page_slug}.html")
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
