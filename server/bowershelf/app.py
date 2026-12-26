"""Build the application."""

from pathlib import Path

import argon2
from fastapi import FastAPI
from fastapi.responses import FileResponse

from bowershelf import __version__, search
from bowershelf.api import accounts, catalogue, categories, health, overview, photos, sync, wishlist
from bowershelf.categories.registry import MODULES, Registry, load_registry
from bowershelf.clock import Clock, SystemClock
from bowershelf.config import Settings
from bowershelf.db import Database
from bowershelf.migrate import migrate
from bowershelf.photos import PhotoStore
from bowershelf.security.body import BodyGuard
from bowershelf.security.csrf import CsrfMiddleware
from bowershelf.security.passwords import Passwords
from bowershelf.security.ratelimit import SlidingWindowLimiter
from bowershelf.security.setup_code import SetupCode

WEB_INDEX = Path(__file__).parents[2] / "web" / "index.html"


def create_app(
    settings: Settings,
    *,
    registry: Registry | None = None,
    clock: Clock | None = None,
    hasher: argon2.PasswordHasher | None = None,
) -> FastAPI:
    app = FastAPI(
        title="BowerShelf",
        version=__version__,
        docs_url=None,
        redoc_url=None,
        openapi_url="/api/openapi.json",
    )
    # The last one added is outermost: the cross-site check refuses first.
    app.add_middleware(BodyGuard)
    app.add_middleware(CsrfMiddleware)
    app.state.settings = settings
    app.state.registry = registry or load_registry(MODULES)
    settings.config_dir.mkdir(parents=True, exist_ok=True)
    (settings.config_dir / "photos").mkdir(exist_ok=True)
    app.state.photos = PhotoStore(settings.config_dir / "photos")
    database = Database(settings.config_dir / "bowershelf.db")
    migrate(database.path)
    app.state.database = database
    search.fill_missing(database, app.state.registry)
    app.state.clock = clock or SystemClock()
    app.state.passwords = Passwords(hasher)
    app.state.limiter = SlidingWindowLimiter(app.state.clock)
    app.state.setup_code = SetupCode(database)
    app.include_router(health.router)
    app.include_router(accounts.router)
    app.include_router(categories.router)
    app.include_router(catalogue.router)
    app.include_router(sync.router)
    app.include_router(overview.router)
    app.include_router(wishlist.router)
    app.include_router(photos.router)

    if WEB_INDEX.is_file():

        @app.get("/", include_in_schema=False)
        def index() -> FileResponse:
            return FileResponse(WEB_INDEX)

    return app
