"""Build the application."""

import asyncio
import contextlib
import logging
from collections.abc import AsyncIterator
from pathlib import Path

import argon2
from fastapi import FastAPI

from bowershelf import __version__, search
from bowershelf import bin as deleted_things
from bowershelf.api import accounts, catalogue, categories, health, overview, photos, sync, wishlist
from bowershelf.api import bin as bin_api
from bowershelf.categories.registry import MODULES, Registry, load_registry
from bowershelf.clock import Clock, SystemClock
from bowershelf.config import Settings
from bowershelf.db import Database
from bowershelf.migrate import migrate
from bowershelf.photos import PhotoStore
from bowershelf.security.body import BodyGuard
from bowershelf.security.csrf import CsrfMiddleware
from bowershelf.security.headers import SecurityHeaders
from bowershelf.security.passwords import Passwords
from bowershelf.security.ratelimit import SlidingWindowLimiter
from bowershelf.security.setup_code import SetupCode

WEB_DIR = Path(__file__).parents[2] / "web" / "dist"


logger = logging.getLogger("bowershelf")
PURGE_EVERY_SECONDS = 6 * 60 * 60


async def _purge_forever(app: FastAPI) -> None:
    """Empty old things from the bin, at start and then every six hours."""
    state = app.state
    while True:
        try:
            await asyncio.to_thread(
                deleted_things.purge, state.database, state.photos, state.clock.now()
            )
        except Exception:
            logger.exception("The bin could not be purged")
        await asyncio.sleep(PURGE_EVERY_SECONDS)


@contextlib.asynccontextmanager
async def _lifespan(app: FastAPI) -> AsyncIterator[None]:
    task = asyncio.create_task(_purge_forever(app))
    try:
        yield
    finally:
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task


def create_app(
    settings: Settings,
    *,
    registry: Registry | None = None,
    clock: Clock | None = None,
    hasher: argon2.PasswordHasher | None = None,
    web_dir: Path | None = None,
) -> FastAPI:
    app = FastAPI(
        title="BowerShelf",
        version=__version__,
        docs_url=None,
        redoc_url=None,
        openapi_url="/api/openapi.json",
        lifespan=_lifespan,
    )
    # The last one added is outermost: the cross-site check refuses first.
    app.add_middleware(BodyGuard)
    app.add_middleware(CsrfMiddleware)
    app.add_middleware(SecurityHeaders)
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
    app.include_router(bin_api.router)

    # After the routers, so that the API wins. Unknown pages get the app itself.
    built = web_dir or WEB_DIR
    if (built / "index.html").is_file():
        app.frontend("/", directory=built, fallback="index.html")

    return app
