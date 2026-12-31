"""Importing an account's collection: start a job, watch it, look, then confirm.

The account's name arrives in the body that starts the job and is never written down. A job
is only ever shown to the person who started it.
"""

import json
import sqlite3
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import Field, StringConstraints

from bowershelf import imports, search
from bowershelf.api.catalogue import Body, CategoryKey, Owner
from bowershelf.api.imports import (
    check_location,
    check_owner,
    check_selection,
    preview_changed,
    write_chosen,
)
from bowershelf.api.lookups import AccessDep, answering
from bowershelf.categories.contract import AccountImport, Category, Several
from bowershelf.categories.registry import Registry, RegistryDep
from bowershelf.clock import ClockDep
from bowershelf.db import DatabaseDep
from bowershelf.errors import api_error
from bowershelf.import_jobs import ImportJobs, NotReady, Taken, Working
from bowershelf.security.sessions import CurrentUser
from bowershelf.store import Record
from bowershelf.writer import Writer

router = APIRouter(prefix="/api/v1/imports/jobs")

_Key = Annotated[str, StringConstraints(max_length=64)]
_Account = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True, min_length=1, max_length=100, pattern=r"^[^\x00-\x1f\x7f-\x9f]*$"
    ),
]
_Lines = Annotated[list[int], Field(max_length=10_000)]


class Start(Body):
    id: UUID
    category: CategoryKey
    importer: _Key
    account: _Account
    owner: Owner
    location_id: UUID | None = None


class Confirm(Body):
    location_id: UUID | None = None
    digest: Annotated[str, StringConstraints(max_length=64)]
    add: _Lines = Field(default_factory=list)
    change: _Lines = Field(default_factory=list)


def _jobs(request: Request) -> ImportJobs:
    jobs: ImportJobs = request.app.state.import_jobs
    return jobs


JobsDep = Annotated[ImportJobs, Depends(_jobs)]


def _importer(registry: Registry, category_key: str, key: str) -> tuple[Category, AccountImport]:
    category = registry.get(category_key)
    if category is None:
        raise api_error(422, "unknown_category", "There is no such type")
    spec = next((item for item in category.accounts if item.key == key), None)
    if spec is None:
        raise api_error(422, "unknown_import", "There is no such import")
    return category, spec


def _not_found() -> HTTPException:
    return api_error(404, "not_found", "There is no such import")


def _mine(
    jobs: ImportJobs, connection: sqlite3.Connection, user_id: str, job_id: UUID
) -> dict[str, Any]:
    job = jobs.view(connection, user_id)
    if job is None or job["id"] != str(job_id):
        raise _not_found()
    return job


def _not_ready() -> HTTPException:
    return api_error(409, "import_not_ready", "That import is not ready")


@router.post("", status_code=201)
def start(
    body: Start,
    response: Response,
    user: CurrentUser,
    database: DatabaseDep,
    registry: RegistryDep,
    access: AccessDep,
    jobs: JobsDep,
) -> Record:
    job_id = str(body.id)
    location_id = None if body.location_id is None else str(body.location_id)
    with database.read() as connection:
        held = jobs.view(connection, user.id)
    if held is not None and held["id"] == job_id:  # sent twice
        response.status_code = 200
        return held
    category, spec = _importer(registry, body.category, body.importer)
    with answering():
        for name in spec.vendor.needs:
            access.web.key(name)
    with database.read() as connection:
        check_owner(connection, str(body.owner))
        check_location(connection, location_id)
    try:
        made = jobs.start(
            job_id, user.id, category, spec, body.account, str(body.owner), location_id
        )
    except Working:
        with database.read() as connection:
            working = jobs.view(connection, user.id)
        raise api_error(
            409, "import_running", "Another import of yours is still at work", job=working
        ) from None
    except Taken:
        raise api_error(409, "id_taken", "That import id is already in use") from None
    if not made:
        response.status_code = 200
    with database.read() as connection:
        return _mine(jobs, connection, user.id, body.id)


@router.get("/current")
def current(user: CurrentUser, database: DatabaseDep, jobs: JobsDep) -> Record | None:
    with database.read() as connection:
        return jobs.view(connection, user.id)


def _planned(
    jobs: ImportJobs,
    connection: sqlite3.Connection,
    registry: Registry,
    job: dict[str, Any],
    currency: str,
) -> tuple[Category, AccountImport, imports.Plan, Record]:
    """The preview against the collection as it is now, with its digest."""
    category, spec = _importer(registry, job["category"], job["importer"])
    stored = connection.execute(
        "SELECT notes, doubtful, content FROM import_jobs WHERE id = ?", (job["id"],)
    ).fetchone()
    rows, loaded = jobs.load(connection, job["id"])
    matches = {line: value for line, value in loaded.items() if not isinstance(value, Several)}
    doubtful = tuple(json.loads(stored["doubtful"]))
    found = imports.plan(connection, category, spec, job["owner"], rows, matches, doubtful)
    shown = imports.shown(spec, found)

    unnamed = {
        search.fold(row["name"])
        for row in connection.execute(
            "SELECT name, details FROM titles t WHERE category = ? AND deleted_at IS NULL"
            " AND EXISTS (SELECT 1 FROM copies c WHERE c.title_id = t.id AND c.deleted_at IS NULL)",
            (category.key,),
        )
        if not spec.identities(json.loads(row["details"]))
    }
    names = {
        item.row.line: {search.fold(item.row.name), search.fold(item.found.name)}
        for item in found.rows
        if item.found is not None
    }
    for row in shown["new"]:
        row["namesake"] = not names[row["line"]].isdisjoint(unnamed)

    shown["notes"] = [
        note
        for prefix, note in json.loads(stored["notes"])
        if prefix is None or any(key.startswith(prefix) for key in found.unsaid)
    ]
    shown["again"] = sum(isinstance(value, str) for value in matches.values())
    # Another's copy added meanwhile makes the preview stale, not a second copy.
    relied = [[row["line"], row["have"], row["namesake"]] for row in shown["new"]]
    content = json.dumps([stored["content"], relied])
    shown["digest"] = imports.digest(content, job["owner"], currency, found)
    shown["currency"] = currency
    shown["earlier"] = [
        dict(row)
        for row in connection.execute(
            "SELECT owner, at FROM import_batches WHERE file_digest = ? AND category = ?"
            " AND importer = ? AND owner <> ? ORDER BY at",
            (stored["content"], category.key, spec.key, job["owner"]),
        )
    ]
    return category, spec, found, shown


@router.get("/{job_id}/preview")
def preview(
    job_id: UUID,
    request: Request,
    user: CurrentUser,
    database: DatabaseDep,
    registry: RegistryDep,
    jobs: JobsDep,
) -> Record:
    with database.read() as connection:
        job = _mine(jobs, connection, user.id, job_id)
        if job["state"] != "ready":
            raise _not_ready()
        return _planned(jobs, connection, registry, job, request.app.state.settings.currency)[3]


@router.post("/{job_id}/again")
def again(job_id: UUID, user: CurrentUser, database: DatabaseDep, jobs: JobsDep) -> Record:
    with database.read() as connection:
        _mine(jobs, connection, user.id, job_id)
    try:
        jobs.again(str(job_id), user.id)
    except NotReady:
        raise _not_ready() from None
    with database.read() as connection:
        return _mine(jobs, connection, user.id, job_id)


@router.post("/{job_id}/confirm", status_code=201)
def confirm(
    job_id: UUID,
    body: Confirm,
    request: Request,
    user: CurrentUser,
    database: DatabaseDep,
    clock: ClockDep,
    registry: RegistryDep,
    jobs: JobsDep,
) -> Record:
    """All chosen rows and the job's end in one transaction. No service is called."""
    add, change = set(body.add), set(body.change)
    location_id = None if body.location_id is None else str(body.location_id)
    currency = request.app.state.settings.currency
    with database.write() as connection:
        job = _mine(jobs, connection, user.id, job_id)
        if job["state"] == "done":  # asked twice, or the reply was lost
            result: Record = job["result"]
            return result
        if job["state"] != "ready":
            raise _not_ready()
        category, spec, found, shown = _planned(jobs, connection, registry, job, currency)
        if shown["digest"] != body.digest:
            raise preview_changed()
        check_selection(found, add, change)
        check_location(connection, location_id)
        content = connection.execute(
            "SELECT content FROM import_jobs WHERE id = ?", (job["id"],)
        ).fetchone()[0]
        writer = Writer(connection, user, clock.now(), registry)
        result = write_chosen(
            writer,
            category,
            spec,
            job["owner"],
            currency,
            content,
            found,
            add,
            change,
            location_id,
        )
        connection.execute(
            "UPDATE import_jobs SET state = 'done', result = ?, changed_at = ? WHERE id = ?",
            (json.dumps(result), int(clock.now().timestamp()), job["id"]),
        )
        connection.execute("DELETE FROM import_job_rows WHERE job_id = ?", (job["id"],))
    return result


@router.delete("/{job_id}", status_code=204)
def drop(job_id: UUID, user: CurrentUser, jobs: JobsDep) -> None:
    if not jobs.drop(str(job_id), user.id):
        raise _not_found()
