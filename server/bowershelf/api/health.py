"""Health check."""

from fastapi import APIRouter

from bowershelf import __version__

router = APIRouter()


@router.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok", "version": __version__}
