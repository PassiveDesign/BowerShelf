"""A BoardGameGeek account's owned games, as rows to import.

The account's name goes to BoardGameGeek and nowhere else: nothing here logs or keeps it.
Only what is marked as owned is read; no other mark, no comment and no picture.
"""

from collections.abc import Mapping
from dataclasses import replace
from xml.etree import ElementTree

from bowershelf.categories.board_game.bgg import BGG, get, number_of
from bowershelf.categories.contract import Collected, ImportRow, Listing
from bowershelf.lookups.contract import Access, Hidden, NoAccount, NotFound, Unreadable

BASE, EXPANSION = "base", "expansion"
PARTS = (BASE, EXPANSION)
_EXPANSIONS = "boardgameexpansion"
_TEXT = 500
_NO_ID = "BoardGameGeek gave no id for this entry"


def _unreadable() -> Unreadable:
    return Unreadable(f"{BGG.label} sent a reply that cannot be read")


def ask(access: Access, account: str, part: str) -> Listing:
    """One call. BoardGameGeek files expansions rightly only when asked for them alone."""
    which = "excludesubtype" if part == BASE else "subtype"
    params: dict[str, str | int] = {
        "username": account,
        "own": 1,
        "version": 1,
        which: _EXPANSIONS,
    }
    try:
        root = get(access.web, "/collection", params, queues=True, reads=frozenset({200, 400}))
    except NotFound:
        raise NoAccount(f"{BGG.label} does not know that account") from None
    return _listing(root, part)


def _said(root: ElementTree.Element) -> int | None:
    text = root.get("totalitems", "")
    return int(text) if text.isascii() and text.isdecimal() and len(text) <= 9 else None


def _listing(root: ElementTree.Element, part: str) -> Listing:
    if root.tag == "errors":
        if any("username" in (one.text or "").casefold() for one in root.iter("message")):
            raise NoAccount(f"{BGG.label} does not know that account")
        raise Hidden(f"{BGG.label} did not show that collection")
    if root.tag != "items":
        raise _unreadable()
    items = root.findall("item")
    said = _said(root)
    if not items and said is None:
        raise _unreadable()  # never taken to mean that nothing is owned
    rows: list[ImportRow] = []
    unread = 0
    seen: set[str] = set()
    for item in items:
        if item.get("objecttype", "thing") != "thing":
            unread += 1
            continue
        status = item.find("status")
        if status is not None and status.get("own", "1") != "1":
            continue
        entry = item.get("collid")
        if entry is not None:
            if entry in seen:
                continue
            seen.add(entry)
        row = _row(item, part)
        if row.problem:
            unread += 1
        rows.append(row)
    return Listing(rows, len(items), said, unread)


def _edition(item: ElementTree.Element) -> str:
    """The version's name, or "" when the entry does not say clearly."""
    versions = [
        one for one in item.findall("version/item") if one.get("type") == "boardgameversion"
    ]
    if len(versions) != 1:
        return ""
    names = [one for one in versions[0].findall("name") if one.get("type") == "primary"]
    if len(names) != 1:
        return ""
    name = (names[0].get("value") or "").strip()
    return name if len(name) <= _TEXT else ""


def _detail(year: str, part: str, edition: str) -> str:
    words = (year, "Expansion" if part == EXPANSION else "", edition)
    return " \u00b7 ".join(word for word in words if word)


def _row(item: ElementTree.Element, part: str) -> ImportRow:
    """One entry. Its line is given when the parts are joined."""
    number = number_of(item.get("objectid"))
    name = (item.findtext("name") or "").strip()[:_TEXT]
    year = str(number_of((item.findtext("yearpublished") or "").strip(), 9999) or "")
    cells = {"Name": name, "BGG ID": str(number or ""), "Year": year}
    if number is None:
        return ImportRow(0, cells, problem=_NO_ID, name=name)
    edition = _edition(item)
    return ImportRow(
        0,
        cells,
        name=name or f"BGG {number}",
        detail=_detail(year, part, edition),
        row_key=f"bgg:{number}",
        like_key=f"{part}:{number}",
        quantity=1,
        wants=(str(number),),
        title_details={"edition": edition} if edition else {},
    )


def _agreed(rows: list[ImportRow]) -> list[ImportRow]:
    """Without an edition for a game whose entries do not give the same one."""
    editions: dict[tuple[str, ...], set[str]] = {}
    for row in rows:
        editions.setdefault(row.wants, set()).add(row.title_details.get("edition", ""))
    return [
        replace(
            row,
            title_details={},
            detail=_detail(row.cells["Year"], row.like_key.partition(":")[0], ""),
        )
        if row.wants and len(editions[row.wants]) > 1
        else row
        for row in rows
    ]


def join(listings: Mapping[str, Listing]) -> Collected:
    # Both replies can hold an expansion: the one that was asked for expansions decides.
    expansions = {row.wants for row in listings[EXPANSION].rows if row.wants}
    rows = [row for row in listings[BASE].rows if row.wants not in expansions]
    rows = _agreed(rows + listings[EXPANSION].rows)
    rows = [replace(row, line=line) for line, row in enumerate(rows, start=1)]

    short = [one for one in listings.values() if one.said is not None and one.said > one.sent]
    unread = sum(one.unread for one in listings.values())
    if not rows and (short or unread):
        raise _unreadable()
    notes = []
    if short:
        said = sum(one.said or 0 for one in short)
        sent = sum(one.sent for one in short)
        notes.append(
            f"BoardGameGeek said {said} entries and sent {sent}."
            " What is missing is not listed as gone"
        )
    if unread:
        notes.append(
            f"BoardGameGeek sent {unread} entries that could not be read."
            " What is missing is not listed as gone"
        )
    if notes:
        return Collected(rows, tuple(notes), doubtful=("",))
    empty = [part for part in PARTS if not listings[part].sent]
    words = {BASE: "base games", EXPANSION: "expansions"}
    absent = tuple(
        (
            f"{part}:",
            f"BoardGameGeek listed no {words[part]} this time,"
            " so those imported before are not listed as gone",
        )
        for part in empty
    )
    return Collected(rows, doubtful=tuple(f"{part}:" for part in empty), absent=absent)
