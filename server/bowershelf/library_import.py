"""Importing what somebody has at a service: their own copies, again and again.

Each row is one of the service's games. It is remembered by owner under the service's id, so a
second import adds only what is new and refreshes the playing time. An import never deletes,
never lowers a figure and never writes to a copy, a status or a title that a person has, but
for an empty service id on a title it links to for the first time.
"""

import hashlib
import json
import sqlite3
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime, tzinfo
from typing import Any
from uuid import uuid4

from bowershelf import search, store
from bowershelf.api.catalogue import NewCopy, add_title, create_copy_of
from bowershelf.categories.contract import (
    AccountImport,
    Category,
    ImportRow,
    LibrarySpec,
    Several,
)
from bowershelf.clock import format_time
from bowershelf.lookups.contract import Found
from bowershelf.matching import UNKNOWN_AGAIN
from bowershelf.store import Record
from bowershelf.writer import Writer

# The sections of a preview, in the order a row is asked which it falls into.
SECTIONS = ("same", "removed", "apart", "left_out", "choose", "joined", "unmatched", "new")
# What can be ticked, and what is ticked to begin with.
_CHOOSABLE = frozenset(SECTIONS) - {"same"}
_TICKED = frozenset({"joined", "unmatched", "new"})
OWN = "own"  # the choice of the service's own name


@dataclass(frozen=True)
class Link:
    """What an earlier import of this person made of one game."""

    id: int
    name: str
    detail: str
    copy_id: str
    title_id: str | None  # of the copy, while that is still here


@dataclass(frozen=True)
class Item:
    row: ImportRow
    section: str
    found: Found | None = None
    reason: str = ""
    title_id: str | None = None  # the title already here that it belongs to
    link: Link | None = None
    # What a person can choose between: the id of the choice and what it is.
    options: tuple[tuple[str, str], ...] = ()
    several: Several | None = None


@dataclass(frozen=True)
class Plan:
    items: list[Item]
    missing: list[Link]
    # identity -> the oldest live title that has it
    titles: dict[str, str] = field(default_factory=dict)


def _library(spec: AccountImport) -> LibrarySpec:
    assert spec.library is not None  # noqa: S101 - only called for one
    return spec.library


def _own_details(library: LibrarySpec, row: ImportRow) -> dict[str, Any]:
    return {**library.title_details, library.id_field: int(row.wants[0])}


def _links(
    connection: sqlite3.Connection, category: str, importer: str, owner: str
) -> tuple[dict[str, list[Link]], dict[str, bool]]:
    """This person's earlier rows by key, those with a copy first; and for every key that
    anybody imported, whether a copy of it is still here.
    """
    mine: dict[str, list[Link]] = {}
    anybody: dict[str, bool] = {}
    for row in connection.execute(
        "SELECT r.id, r.owner, r.row_key, r.name, r.detail, r.copy_id, c.title_id"
        " FROM import_rows r LEFT JOIN copies c ON c.id = r.copy_id AND c.deleted_at IS NULL"
        " WHERE r.category = ? AND r.importer = ? ORDER BY c.title_id IS NULL, r.id",
        (category, importer),
    ):
        key = row["row_key"]
        anybody[key] = anybody.get(key, False) or row["title_id"] is not None
        if row["owner"] == owner:
            link = Link(row["id"], row["name"], row["detail"], row["copy_id"], row["title_id"])
            mine.setdefault(key, []).append(link)
    return mine, anybody


def _catalogue(
    connection: sqlite3.Connection, category: Category, spec: AccountImport
) -> tuple[dict[str, str], dict[str, list[tuple[str, str]]]]:
    """The live titles by identity, and by folded name those owned that have no identity and
    could be one of the library's.
    """
    library = _library(spec)
    titles: dict[str, str] = {}
    unnamed: dict[str, list[tuple[str, str]]] = {}
    for row in connection.execute(
        "SELECT id, name, details, EXISTS (SELECT 1 FROM copies c WHERE c.title_id = t.id"
        " AND c.deleted_at IS NULL) AS owned FROM titles t"
        " WHERE category = ? AND deleted_at IS NULL ORDER BY created_at, rowid",
        (category.key,),
    ):
        details = json.loads(row["details"])
        identities = spec.identities(details)
        for key in identities:
            titles.setdefault(key, row["id"])
        if not identities and row["owned"] and library.fits(details):
            unnamed.setdefault(search.fold(row["name"]), []).append((row["id"], row["name"]))
    return titles, unnamed


def _title_of(
    spec: AccountImport, titles: Mapping[str, str], details: dict[str, Any]
) -> str | None:
    return next((titles[key] for key in spec.identities(details) if key in titles), None)


def _label(found: Found) -> str:
    return found.name if found.year is None else f"{found.name} ({found.year})"


def plan(
    connection: sqlite3.Connection,
    category: Category,
    spec: AccountImport,
    owner: str,
    rows: list[ImportRow],
    matches: Mapping[int, Found | Several | str],
    doubtful: tuple[str, ...],
) -> Plan:
    library = _library(spec)
    mine, anybody = _links(connection, category.key, spec.key, owner)
    skipped = {
        row[0]
        for row in connection.execute(
            "SELECT row_key FROM import_skips WHERE category = ? AND importer = ? AND owner = ?",
            (category.key, spec.key, owner),
        )
    }
    titles, unnamed = _catalogue(connection, category, spec)
    items = []
    for row in rows:
        answer = matches.get(row.line)
        found = answer if isinstance(answer, Found) else None
        several = answer if isinstance(answer, Several) else None
        reason = answer if isinstance(answer, str) else ""
        links = mine.get(row.row_key, [])
        link = links[0] if links else None
        if link is not None and link.title_id is not None:
            items.append(Item(row, "same", found, title_id=link.title_id, link=link))
            continue

        own = _own_details(library, row)
        title_id = _title_of(spec, titles, own)
        if title_id is None and found is not None:
            title_id = _title_of(spec, titles, found.details)
        options: list[tuple[str, str]] = []
        namesakes: list[tuple[str, str]] = []
        if title_id is None:
            names = {search.fold(row.name)}
            if found is not None:
                names.add(search.fold(found.name))
            namesakes = [one for name in sorted(names) for one in unnamed.get(name, [])]
            if several is not None:
                options = [(f"igdb:{one.ref}", _label(one)) for one in several.options]
            elif namesakes and found is not None:
                options = [(f"igdb:{found.ref}", _label(found))]
            options += [(f"title:{one}", f"{name}, already here") for one, name in namesakes]
            if options:
                options.append((OWN, f"Under Steam’s name: {row.name}"))

        deleted = (link is not None) or (anybody.get(row.row_key) is False and title_id is None)
        if deleted:
            section = "removed"
        elif library.apart(row.name, found):
            section = "apart"
        elif row.row_key in skipped:
            section = "left_out"
        elif options:
            section = "choose"
        elif title_id is not None:
            section = "joined"
        elif found is None:
            section = "unmatched"
        else:
            section = "new"
        items.append(Item(row, section, found, reason, title_id, link, tuple(options), several))

    here = {item.row.row_key for item in items}
    missing = []
    if "" not in doubtful:
        missing = [
            links[0]
            for key, links in mine.items()
            if key not in here and links[0].title_id is not None
        ]
    return Plan(items, missing, titles)


def _day(seconds: int | None, zone: tzinfo) -> str | None:
    return None if seconds is None else datetime.fromtimestamp(seconds, zone).date().isoformat()


def shown(found: Plan, zone: tzinfo) -> dict[str, Any]:
    """The preview as it is sent. What is there already is only counted."""
    lists: dict[str, list[Record]] = {name: [] for name in SECTIONS if name != "same"}
    for item in found.items:
        if item.section == "same":
            continue
        row = item.row
        lists[item.section].append(
            {
                "line": row.line,
                "name": row.name,
                "match": item.found.name if item.found else "",
                "minutes": row.minutes,
                "last_played": _day(row.last_played, zone),
                "reason": item.reason,
                "options": [{"id": key, "label": label} for key, label in item.options],
            }
        )
    counts = {
        "rows": len(found.items),
        "same": sum(item.section == "same" for item in found.items),
        "missing": len(found.missing),
        **{name: len(values) for name, values in lists.items()},
    }
    # No game has any time or date: the service may be hiding them all.
    untimed = not any(item.row.minutes or item.row.last_played for item in found.items)
    return {
        "counts": counts,
        **lists,
        "missing": [{"name": link.name} for link in found.missing],
        "untimed": untimed,
    }


def digest(content: str, owner: str, found: Plan) -> str:
    """Changes with what the preview relied on. Hours and dates do not make it stale."""
    relied = [
        content,
        owner,
        [
            [
                item.row.line,
                item.section,
                item.title_id,
                [key for key, _ in item.options],
                None if item.link is None else [item.link.id, item.link.title_id],
            ]
            for item in found.items
        ],
        [link.id for link in found.missing],
    ]
    return hashlib.sha256(json.dumps(relied).encode()).hexdigest()


def selectable(found: Plan, add: set[int], choices: Mapping[int, str]) -> bool:
    """Whether these rows can be brought in like this: each with a choice where one is
    needed, and no choice of something that was not offered.
    """
    by_line = {item.row.line: item for item in found.items}
    if not add <= {line for line, item in by_line.items() if item.section in _CHOOSABLE}:
        return False
    if not choices.keys() <= add:
        return False
    for line in add:
        offered = {key for key, _ in by_line[line].options}
        if (choices.get(line) in offered) if offered else (line not in choices):
            continue
        return False
    return True


@dataclass
class _Writing:
    writer: Writer
    category: Category
    spec: AccountImport
    owner: str
    currency: str
    zone: tzinfo
    batch_id: str
    titles: dict[str, str]
    missing_reason: str  # what a row says when the service of details does not know it
    titles_added: int = 0
    joined: int = 0
    unmatched: int = 0
    # title -> whether every game linked to it for the first time was never played
    new_links: dict[str, bool] = field(default_factory=dict)

    @property
    def library(self) -> LibrarySpec:
        return _library(self.spec)

    def _new_title(self, item: Item, found: Found | None, choice: str | None) -> str:
        """A title from what was found, or else under the service's own name."""
        writer, row = self.writer, item.row
        details = _own_details(self.library, row)
        if found is not None:
            details = {**found.details, **details}
        title_id = str(uuid4())
        add_title(
            writer,
            self.category,
            title_id,
            found.name if found else row.name,
            found.year if found else None,
            found.barcodes if found else [],
            details,
        )
        self.titles_added += 1
        for key in self.spec.identities(details):
            self.titles.setdefault(key, title_id)
        if found is None:
            self.unmatched += 1
            if item.reason == self.missing_reason:
                state = "unknown"
            elif choice == OWN and item.several is not None:
                state = "several"
            else:
                state = "waiting"
            writer.connection.execute(
                "INSERT OR REPLACE INTO match_jobs (title_id, importer, ref, user_id, state,"
                " next_at) VALUES (?, ?, ?, ?, ?, ?)",
                (title_id, self.spec.key, row.wants[0], writer.user.id, state,
                 int(writer.now.timestamp()) + (UNKNOWN_AGAIN if state == "unknown" else 0)),
            )  # fmt: skip
        return title_id

    def _title(self, item: Item, choice: str | None) -> str:
        """The title a ticked row belongs to, made if need be."""
        if choice is not None and choice.startswith("title:"):
            return choice.removeprefix("title:")
        found = item.found
        if choice is not None and choice.startswith("igdb:") and item.several is not None:
            found = next(
                one for one in item.several.options if one.ref == choice.removeprefix("igdb:")
            )
        elif choice == OWN:
            found = None
        # An earlier row of this import may have made it.
        own = _own_details(self.library, item.row)
        title_id = _title_of(self.spec, self.titles, own)
        if title_id is None and found is not None:
            title_id = _title_of(self.spec, self.titles, found.details)
        return title_id or self._new_title(item, found, choice)

    def _copy(self, title_id: str) -> str:
        """This person's copy from the library, made where they have none."""
        wanted = self.library.copy_details
        for copy in store.live_copies(self.writer.connection, title_id):
            if copy["owner"] == self.owner and wanted.items() <= copy["details"].items():
                return str(copy["id"])
        new = NewCopy.model_validate({"owner": self.owner, "details": dict(wanted)})
        made = create_copy_of(self.writer, self.category, title_id, new, self.currency)
        return str(made["id"])

    def _fill_id(self, title_id: str, ref: str) -> None:
        title = store.get(self.writer.connection, "title", title_id)
        assert title is not None  # noqa: S101 - planned or just made
        if title["details"].get(self.library.id_field) is None:
            details = {**title["details"], self.library.id_field: int(ref)}
            self.writer.save("title", title, {**title, "details": details})

    def bring(self, item: Item, choice: str | None) -> None:
        """One ticked row: its title, this person's copy, and the memory of both."""
        connection, row = self.writer.connection, item.row
        before = self.titles_added
        existed = choice is not None and choice.startswith("title:")
        title_id = self._title(item, choice)
        # Here before this import began.
        self.joined += before == self.titles_added and (existed or item.title_id is not None)
        copy_id = self._copy(title_id)
        self._fill_id(title_id, row.wants[0])
        values = (self.batch_id, row.row_key, row.like_key, row.name, row.detail, 1, copy_id)
        if item.link is None:
            connection.execute(
                "INSERT INTO import_rows (batch_id, row_key, like_key, name, detail, quantity,"
                " copy_id, category, importer, owner) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (*values, self.category.key, self.spec.key, self.owner),
            )
            unplayed = row.minutes == 0 and row.last_played is None
            self.new_links[title_id] = self.new_links.get(title_id, True) and unplayed
        else:  # deleted here and asked for again: the row now stands for the new copy
            connection.execute(
                "UPDATE import_rows SET batch_id = ?, row_key = ?, like_key = ?, name = ?,"
                " detail = ?, quantity = ?, copy_id = ? WHERE id = ?",
                (*values, item.link.id),
            )
        self.played(title_id, row)

    def played(self, title_id: str, row: ImportRow) -> bool:
        """Keep what the service says about the playing. Figures only ever rise."""
        day = _day(row.last_played, self.zone)
        if row.minutes is None and day is None:
            return False
        writer = self.writer
        held = writer.connection.execute(
            "SELECT id FROM playtimes WHERE title_id = ? AND user_id = ? AND source = ?"
            " AND ref = ?",
            (title_id, self.owner, self.library.source, row.wants[0]),
        ).fetchone()
        if held is None:
            writer.create(
                "playtime",
                {
                    **writer.fresh(str(uuid4())),
                    "title_id": title_id,
                    "user_id": self.owner,
                    "source": self.library.source,
                    "ref": row.wants[0],
                    "minutes": row.minutes or 0,
                    "last_played_on": day,
                    "grew_at": None,
                },
            )
            return True
        before = store.get(writer.connection, "playtime", held[0])
        assert before is not None  # noqa: S101 - just selected
        if before["deleted_at"] is not None:
            return False
        after = {**before}
        if row.minutes is not None and row.minutes > before["minutes"]:
            after["minutes"] = row.minutes
            after["grew_at"] = format_time(writer.now)
        if day is not None and day > (before["last_played_on"] or ""):
            after["last_played_on"] = day
        return writer.save("playtime", before, after) != before

    def backlog(self) -> int:
        """``unplayed`` for each game linked for the first time and never played, where the
        person has never said anything about it.
        """
        unplayed = next((one.key for one in self.category.statuses if one.unplayed), None)
        if unplayed is None:
            return 0
        writer, done = self.writer, 0
        for title_id, never in self.new_links.items():
            if not never or store.mine(writer.connection, "status", title_id, self.owner):
                continue
            if any(
                one["minutes"] or one["last_played_on"]
                for one in store.playtimes_of(writer.connection, title_id)
                if one["user_id"] == self.owner
            ):
                continue
            writer.create(
                "status",
                {
                    **writer.fresh(str(uuid4())),
                    "title_id": title_id,
                    "user_id": self.owner,
                    "status": unplayed,
                    "set_at": format_time(writer.now),
                },
            )
            done += 1
        return done


def write(
    writer: Writer,
    category: Category,
    spec: AccountImport,
    owner: str,
    currency: str,
    zone: tzinfo,
    content: str,
    found: Plan,
    add: set[int],
    choices: Mapping[int, str],
    backlog: bool,
    missing_reason: str,
) -> Record:
    """Write what was chosen, in the caller's transaction."""
    connection = writer.connection
    batch_id = str(uuid4())
    connection.execute(
        "INSERT INTO import_batches (id, at, user_id, category, importer, owner,"
        " file_digest, rows, added, changed, unmatched)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?)",
        (batch_id, format_time(writer.now), writer.user.id, category.key, spec.key, owner,
         content, len(found.items), len(add),
         sum(item.section == "unmatched" for item in found.items)),
    )  # fmt: skip
    writing = _Writing(
        writer, category, spec, owner, currency, zone, batch_id, found.titles, missing_reason
    )
    refreshed = 0
    with writer.indexing_once():
        for item in found.items:
            line, key = item.row.line, item.row.row_key
            skip = (category.key, spec.key, owner, key)
            if item.section == "same":
                assert item.title_id is not None  # noqa: S101 - what "same" means
                refreshed += writing.played(item.title_id, item.row)
            elif line in add:
                writing.bring(item, choices.get(line))
                connection.execute(
                    "DELETE FROM import_skips WHERE category = ? AND importer = ?"
                    " AND owner = ? AND row_key = ?",
                    skip,
                )
            elif item.section in _TICKED:  # ticked to begin with, and unticked
                connection.execute("INSERT OR IGNORE INTO import_skips VALUES (?, ?, ?, ?)", skip)
        in_backlog = writing.backlog() if backlog else 0
    return {
        "batch_id": batch_id,
        "titles_added": writing.titles_added,
        "added": len(add),
        "joined": writing.joined,
        "backlog": in_backlog,
        "refreshed": refreshed,
        "unmatched": writing.unmatched,
    }
