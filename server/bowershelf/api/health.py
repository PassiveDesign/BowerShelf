"""Health check."""

import sqlite3

from fastapi import APIRouter, HTTPException

from bowershelf import __version__
from bowershelf.db import DatabaseDep

router = APIRouter()


@router.get("/api/health")
def health(database: DatabaseDep) -> dict[str, str]:
    try:
        with database.read() as connection:
            connection.execute("SELECT 1").fetchone()
    except sqlite3.Error:
        raise HTTPException(
            503, {"code": "database_unavailable", "message": "The database cannot be read"}
        ) from None
    return {"status": "ok", "version": __version__}
