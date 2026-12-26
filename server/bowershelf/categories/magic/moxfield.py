"""A collection exported by Moxfield, as CSV. One row becomes one stack."""

import csv
import json
import re
from io import StringIO
from typing import Any

from bowershelf.categories.contract import ImportRow
from bowershelf.categories.magic import lookup
from bowershelf.lookups import scryfall
from bowershelf.lookups.contract import Access, BadQuery, Found
from bowershelf.search import fold

MAX_ROWS = 10_000
_REQUIRED = (
    "Count",
    "Name",
    "Edition",
    "Condition",
    "Language",
    "Foil",
    "Collector Number",
)
_TEXT = 500
_NOTES = 10_000
_MOST = 1_000_000
_FINISHES = {"": "nonfoil", "foil": "foil", "etched": "etched"}
# Moxfield writes conditions in words. The codes themselves are taken too.
_CONDITIONS = {
    "": None,
    "mint": "M",
    "near mint": "NM",
    "good (lightly played)": "LP",
    "played": "MP",
    "heavily played": "HP",
    "damaged": "DMG",
    **{code.casefold(): code for code in ("M", "NM", "LP", "MP", "HP", "DMG")},
}
_LANGUAGES = {
    "": "en",
    "english": "en",
    "spanish": "es",
    "french": "fr",
    "german": "de",
    "italian": "it",
    "portuguese": "pt",
    "japanese": "ja",
    "korean": "ko",
    "russian": "ru",
    "chinese": "zhs",
    "chinese simplified": "zhs",
    "simplified chinese": "zhs",
    "chinese traditional": "zht",
    "traditional chinese": "zht",
}


class _Unusable(Exception):
    """A value in a row cannot be used. The message names the column."""


def _count(text: str) -> int:
    if not re.fullmatch(r"[0-9]{1,7}", text) or not 1 <= int(text) <= _MOST:
        raise _Unusable("Count is not a whole number from 1 to 1000000")
    return int(text)


def _cents(text: str) -> int | None:
    """Without floating point, so that no cent is lost."""
    if not text:
        return None
    price = re.fullmatch(r"([0-9]{1,10})(?:\.([0-9]{1,2}))?", text)
    if price is None:
        raise _Unusable("Purchase Price is not an amount such as 1.50")
    return int(price[1]) * 100 + int((price[2] or "").ljust(2, "0"))


def _text(row: dict[str, str], column: str) -> str:
    value = row.get(column, "").strip()
    if not value:
        raise _Unusable(f"{column} is empty")
    if len(value) > _TEXT:
        raise _Unusable(f"{column} is too long")
    return value


def _notes(row: dict[str, str]) -> str | None:
    words = [
        word
        for column, word in (("Alter", "Altered."), ("Proxy", "Proxy."))
        if row.get(column, "").strip().casefold() == "true"
    ]
    tags = [tag.strip() for tag in row.get("Tags", "").split(",") if tag.strip()]
    if tags:
        words.append(f"Tags: {', '.join(tags)}")
    return " ".join(words)[:_NOTES] or None


def _row(line: int, cells: dict[str, str]) -> ImportRow:
    try:
        name = _text(cells, "Name")
        set_code = _text(cells, "Edition").lower()
        number = _text(cells, "Collector Number")
        quantity = _count(cells["Count"].strip())
        finish = _FINISHES.get(cells["Foil"].strip().casefold())
        if finish is None:
            raise _Unusable("Foil is not empty, foil or etched")
        word = cells["Condition"].strip().casefold()
        if word not in _CONDITIONS:
            raise _Unusable("Condition is not one that is known")
        condition = _CONDITIONS[word]
        written = cells["Language"].strip()
        language = _LANGUAGES.get(written.casefold(), written)
        if len(language) > _TEXT:
            raise _Unusable("Language is too long")
        price = _cents(cells.get("Purchase Price", "").strip())
    except _Unusable as problem:
        return ImportRow(line, cells, problem=str(problem))
    altered, proxy = (
        cells.get(column, "").strip().casefold() == "true" for column in ("Alter", "Proxy")
    )
    alike = [*scryfall.pair(set_code, number), finish, language, condition, altered, proxy]
    copy_details: dict[str, Any] = {"finish": finish, "language": language}
    if condition is not None:
        copy_details["condition"] = condition
    return ImportRow(
        line,
        cells,
        name=name,
        detail=" \u00b7 ".join(
            part for part in (f"{set_code.upper()} {number}", finish, language, condition) if part
        ),
        row_key=json.dumps([*alike, price]),
        like_key=json.dumps(alike),
        quantity=quantity,
        price_cents=price,
        copy_details=copy_details,
        notes=_notes(cells),
        wants=(set_code, number),
    )


def read(text: str) -> list[ImportRow]:
    reader = csv.DictReader(StringIO(text.removeprefix("\ufeff"), newline=""))
    try:
        columns = reader.fieldnames or []
        missing = [column for column in _REQUIRED if column not in columns]
        if missing:
            raise BadQuery(f"This is not a Moxfield export. It has no {', '.join(missing)} column")
        rows: list[ImportRow] = []
        for line, raw in enumerate(reader, start=1):
            if line > MAX_ROWS:
                raise BadQuery(f"A file can have {MAX_ROWS} rows at most")
            # A short row has None for what is missing; a long one has a key of None.
            cells = {name: value or "" for name, value in raw.items() if name is not None}
            rows.append(_row(line, cells))
    except csv.Error:
        raise BadQuery("That file cannot be read as CSV") from None
    return rows


def _named(card: scryfall.Card, name: str) -> bool:
    """Whether the file's name is the whole name or one face of it."""
    return fold(name) in {fold(card.name), *(fold(face.name) for face in card.faces)}


def match(access: Access, rows: list[ImportRow]) -> dict[int, Found | str]:
    """Each usable row's printing, by set and number. Never by name alone."""
    usable = [row for row in rows if not row.problem]
    cards = scryfall.printings(access, [(row.wants[0], row.wants[1]) for row in usable])
    matched: dict[int, Found | str] = {}
    for row in usable:
        card = cards.get(scryfall.pair(row.wants[0], row.wants[1]))
        finish = row.copy_details["finish"]
        if card is None:
            matched[row.line] = "There is no card with that number in that set"
        elif not _named(card, row.name):
            matched[row.line] = f"Scryfall calls that number {card.name}"
        elif finish not in card.finishes:
            matched[row.line] = f"That card does not come in {finish}"
        else:
            matched[row.line] = scryfall.found(card, lookup.details(card))
    return matched


def identities(details: dict[str, Any]) -> tuple[str, ...]:
    """A printing is known by its Scryfall id, or by set and number when typed by hand."""
    found = []
    if card_id := details.get("scryfall_id"):
        found.append(f"id:{card_id}".lower())
    set_code, number = details.get("set_code"), details.get("collector_number")
    if set_code and number:
        found.append(f"print:{set_code}/{number}".lower())
    return tuple(found)
