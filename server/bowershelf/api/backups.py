"""Backups: how they stand, and "Back up now"."""

from typing import Annotated, Any, cast

from fastapi import APIRouter, Depends, Request

from bowershelf.backups import Backups
from bowershelf.errors import api_error
from bowershelf.security.sessions import CurrentUser

router = APIRouter(prefix="/api/v1")


def _backups(request: Request) -> Backups:
    return cast(Backups, request.app.state.backups)


BackupsDep = Annotated[Backups, Depends(_backups)]


@router.get("/backups")
def get_backups(user: CurrentUser, backups: BackupsDep) -> dict[str, Any]:
    return backups.status()


@router.post("/backups", status_code=202)
def back_up_now(user: CurrentUser, backups: BackupsDep) -> dict[str, Any]:
    if not backups.start("asked"):
        raise api_error(409, "backup_running", "A backup is already being made")
    return backups.status()
