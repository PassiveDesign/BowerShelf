"""Build the application."""

import asyncio
import contextlib
import logging
import time
from collections.abc import AsyncIterator, Callable
from pathlib import Path

import argon2
import httpx2
from fastapi import FastAPI

from bowershelf import __version__, duplicates, export, memory, search
from bowershelf import bin as deleted_things
from bowershelf.api import (
    accounts,
    additions,
    apps,
    backups,
    catalogue,
    categories,
    covers,
    health,
    import_jobs,
    imports,
    keys,
    lookups,
    needs,
    opinions,
    overview,
    photos,
    pick,
    plays,
    scan,
    sync,
    wishlist,
)
from bowershelf.api import bin as bin_api
from bowershelf.api import export as export_api
from bowershelf.backups import Backups
from bowershelf.categories.registry import MODULES, Registry, load_registry
from bowershelf.clock import Clock, SystemClock
from bowershelf.config import Settings, zone
from bowershelf.covers import Covers
from bowershelf.db import Database
from bowershelf.import_jobs import ImportJobs
from bowershelf.lookups.cache import Cache
from bowershelf.lookups.contract import Access
from bowershelf.lookups.http import Web
from bowershelf.matching import Matching
from bowershelf.migrate import migrate
from bowershelf.photos import PhotoStore
from bowershelf.scan_answers import ScanAnswers
from bowershelf.security.app_keys import KeyGate
from bowershelf.security.body import BodyGuard
from bowershelf.security.csrf import CsrfMiddleware
from bowershelf.security.headers import SecurityHeaders
from bowershelf.security.passwords import Passwords
from bowershelf.security.ratelimit import SlidingWindowLimiter
from bowershelf.security.setup_code import SetupCode

WEB_DIR = Path(__file__).parents[2] / "web" / "dist"


logger = logging.getLogger("bowershelf")
PURGE_EVERY_SECONDS = 6 * 60 * 60
COVERS_IDLE_SECONDS = 5
MATCHING_IDLE_SECONDS = 30
BACKUP_CHECK_SECONDS = 60


async def _purge_forever(app: FastAPI) -> None:
    """Empty old things from the bin, at start and then every six hours."""
    state = app.state
    while True:
        try:
            await asyncio.to_thread(
                deleted_things.purge,
                state.database,
                state.photos,
                state.covers.files,
                state.clock.now(),
            )
        except Exception:
            logger.exception("The bin could not be purged")
        await asyncio.sleep(PURGE_EVERY_SECONDS)


async def _fetch_covers_forever(app: FastAPI) -> None:
    """One job after another, resting when there is none."""
    while True:
        worked = False
        try:
            worked = await asyncio.to_thread(app.state.covers.step)
        except Exception:
            logger.exception("The cover queue could not be read")
        if not worked:
            await asyncio.sleep(COVERS_IDLE_SECONDS)


async def _import_forever(app: FastAPI) -> None:
    """One call after another for the imports at work, looking again at least every second."""
    while True:
        wait = None
        try:
            wait = await asyncio.to_thread(app.state.import_jobs.step)
        except Exception as error:
            # The type only: a message could hold an address that was called.
            logger.error("The imports could not be worked on: %s", type(error).__name__)
        await asyncio.sleep(1 if wait is None else min(1, wait))


async def _match_forever(app: FastAPI) -> None:
    """Look up what a library import brought in without details, however long it takes."""
    while True:
        worked = False
        try:
            worked = await asyncio.to_thread(app.state.matching.step)
        except Exception as error:
            # The type only: a message could hold an address that was called.
            logger.error("Games could not be matched: %s", type(error).__name__)
        if not worked:
            await asyncio.sleep(MATCHING_IDLE_SECONDS)


async def _back_up_nightly(app: FastAPI) -> None:
    """At 03:30, and within a minute of a start when a night was missed."""
    while True:
        try:
            if await asyncio.to_thread(app.state.backups.due):
                app.state.backups.start("nightly")
        except Exception:
            logger.exception("Whether a backup is due could not be told")
        await asyncio.sleep(BACKUP_CHECK_SECONDS)


@contextlib.asynccontextmanager
async def _lifespan(app: FastAPI) -> AsyncIterator[None]:
    tasks = [asyncio.create_task(_purge_forever(app))]
    if app.state.background:
        tasks.append(asyncio.create_task(_fetch_covers_forever(app)))
        tasks.append(asyncio.create_task(_back_up_nightly(app)))
        tasks.append(asyncio.create_task(_import_forever(app)))
        tasks.append(asyncio.create_task(_match_forever(app)))
    try:
        yield
    finally:
        # A backup on its way ends between two pictures and counts for nothing.
        await asyncio.to_thread(app.state.backups.stop)
        # First, so that a fetch on its way ends and counts for nothing.
        app.state.lookups.web.close()
        for task in tasks:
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
    transport: httpx2.BaseTransport | None = None,
    sleep: Callable[[float], None] = time.sleep,
    background: bool = True,
) -> FastAPI:
    app = FastAPI(
        title="BowerShelf",
        version=__version__,
        docs_url=None,
        redoc_url=None,
        openapi_url="/api/openapi.json",
        lifespan=_lifespan,
    )
    registry = registry or load_registry(MODULES)
    known = registry.cover_words()
    if set(settings.store_covers) - set(known):
        logger.warning(
            "BOWERSHELF_STORE_COVERS has a word that is not known, which is ignored. Known: %s",
            ", ".join(known),
        )
    registry = registry.storing(settings.store_covers)
    image_hosts = sorted(
        {
            host
            for vendor in registry.vendors()
            if registry.shows_pictures(vendor)
            for host in vendor.image_hosts
        }
    )
    # The last one added is outermost. A program's key is decided first, then the cross-site
    # check refuses.
    app.add_middleware(BodyGuard)
    app.add_middleware(CsrfMiddleware)
    app.add_middleware(KeyGate)
    app.add_middleware(SecurityHeaders, image_hosts=image_hosts)
    app.state.settings = settings
    app.state.registry = registry
    app.state.background = background
    settings.config_dir.mkdir(parents=True, exist_ok=True)
    (settings.config_dir / "photos").mkdir(exist_ok=True)
    app.state.photos = PhotoStore(settings.config_dir / "photos")
    export.clean_up(settings.config_dir)
    app.state.exports = export.Places()
    database = Database(settings.config_dir / "bowershelf.db")
    app.state.clock = clock or SystemClock()
    app.state.backups = Backups(
        settings.config_dir, app.state.clock, zone(settings.time_zone), settings.time_zone
    )
    migrate(database.path, before=lambda: app.state.backups.take("upgrade"))
    app.state.database = database
    search.fill_missing(database, app.state.registry)
    memory.fill_missing(database, app.state.registry)
    duplicates.fill_missing(database, app.state.registry)
    web = Web(settings.lookup_keys, settings.contact_email, app.state.clock, sleep, transport)
    app.state.lookups = Access(web, Cache(database, app.state.clock))
    app.state.scan_answers = ScanAnswers(app.state.clock)
    app.state.import_jobs = ImportJobs(database, app.state.clock, registry, app.state.lookups)
    app.state.matching = Matching(database, app.state.clock, registry, app.state.lookups)
    (settings.config_dir / "covers").mkdir(exist_ok=True)
    app.state.covers = Covers(
        database,
        app.state.clock,
        registry,
        app.state.lookups,
        PhotoStore(settings.config_dir / "covers"),
    )
    app.state.covers.catch_up()
    app.state.passwords = Passwords(hasher)
    app.state.limiter = SlidingWindowLimiter(app.state.clock)
    app.state.setup_code = SetupCode(database)
    app.include_router(health.router)
    app.include_router(accounts.router)
    app.include_router(categories.router)
    app.include_router(catalogue.router)
    app.include_router(sync.router)
    app.include_router(additions.router)
    app.include_router(needs.router)
    app.include_router(overview.router)
    app.include_router(pick.router)
    app.include_router(wishlist.router)
    app.include_router(plays.router)
    app.include_router(opinions.router)
    app.include_router(photos.router)
    app.include_router(bin_api.router)
    app.include_router(lookups.router)
    app.include_router(scan.router)
    app.include_router(covers.router)
    app.include_router(imports.router)
    app.include_router(import_jobs.router)
    app.include_router(backups.router)
    app.include_router(export_api.router)
    app.include_router(keys.router)
    app.include_router(apps.router)

    # After the routers, so that the API wins. Unknown pages get the app itself.
    built = web_dir or WEB_DIR
    if (built / "index.html").is_file():
        app.frontend("/", directory=built, fallback="index.html")

    return app
