"""Build the application."""

from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse

from bowershelf import __version__
from bowershelf.api import health
from bowershelf.config import Settings

WEB_INDEX = Path(__file__).parents[2] / "web" / "index.html"


def create_app(
    settings: Settings,
    *,
    registry: object | None = None,
    clock: object | None = None,
    hasher: object | None = None,
) -> FastAPI:
    app = FastAPI(
        title="BowerShelf",
        version=__version__,
        docs_url=None,
        redoc_url=None,
        openapi_url="/api/openapi.json",
    )
    app.state.settings = settings
    app.include_router(health.router)

    if WEB_INDEX.is_file():

        @app.get("/", include_in_schema=False)
        def index() -> FileResponse:
            return FileResponse(WEB_INDEX)

    return app
