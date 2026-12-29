"""Invented replies in the shapes the vendors document. Nothing here is real data."""

from typing import Any

BARCODE = "4006381333931"
UPC = "036000291452"
THUMB = "https://i.discogs.com/signed/thumb-1.jpeg"
PRIMARY = "https://i.discogs.com/signed/primary-1.jpeg"


def card_id(number: int) -> str:
    return f"00000000-0000-4000-8000-{number:012d}"


def pictures(name: str) -> dict[str, str]:
    base = "https://cards.scryfall.io"
    return {
        "small": f"{base}/small/{name}.jpg?1",
        "normal": f"{base}/normal/{name}.jpg?1",
        "art_crop": f"{base}/art_crop/{name}.jpg?1",
    }


def scryfall_card(
    number: int = 1, set_code: str = "abc", collector_number: str | None = None, **changed: Any
) -> dict[str, Any]:
    """A one-sided card. A key changed to ``None`` is left out, as Scryfall leaves it out."""
    reply: dict[str, Any] = {
        "object": "card",
        "id": card_id(number),
        "name": f"Card {number}",
        "set": set_code,
        "set_name": "Set One",
        "collector_number": collector_number or str(number),
        "released_at": "2011-09-30",
        "rarity": "rare",
        "mana_cost": "{1}{U}",
        "type_line": "Creature",
        "colors": ["U"],
        "finishes": ["nonfoil", "foil"],
        "image_status": "highres_scan",
        "image_uris": pictures(f"front/{number}"),
        "prices": {"usd": "1.23"},
    }
    reply.update(changed)
    return {name: value for name, value in reply.items() if value is not None}


def two_sided_card(number: int = 2, **changed: Any) -> dict[str, Any]:
    faces = [
        {
            "name": name,
            "mana_cost": cost,
            "type_line": kind,
            "colors": colours,
            "image_uris": pictures(f"{side}/{number}"),
        }
        for name, cost, kind, colours, side in (
            ("Front One", "{1}{U}", "Creature", ["U"], "front"),
            ("Back One", "", "Creature, Other", ["R", "W"], "back"),
        )
    ]
    reply = scryfall_card(
        number, name="Front One // Back One", mana_cost=None, colors=None, image_uris=None
    )
    return {**reply, "layout": "transform", "card_faces": faces, **changed}


def card_list(*cards: dict[str, Any], **changed: Any) -> dict[str, Any]:
    return {"object": "list", "has_more": False, "data": list(cards), **changed}


def mbid(number: int) -> str:
    return f"11111111-1111-4111-8111-{number:012d}"


def linked_releases(*numbers: int) -> dict[str, Any]:
    """MusicBrainz's answer about an address: the releases that link to it."""
    return {
        "id": mbid(0),
        "resource": "https://www.discogs.com/release/1",
        "relations": [
            {"type": "discogs", "target-type": "release", "release": {"id": mbid(number)}}
            for number in numbers
        ],
    }


def release_in_group(number: int, group: int | None) -> dict[str, Any]:
    """MusicBrainz's answer about one release with its release group."""
    reply: dict[str, Any] = {"id": mbid(number), "title": "Album One"}
    if group is not None:
        reply["release-group"] = {"id": mbid(group)}
    return reply


def linked_groups(*numbers: int) -> dict[str, Any]:
    """MusicBrainz's answer about a master page: the release groups that link to it."""
    return {
        "id": mbid(0),
        "resource": "https://www.discogs.com/master/1",
        "relations": [
            {"type": "discogs", "target-type": "release_group", "release_group": {"id": mbid(n)}}
            for n in numbers
        ],
    }


def discogs_release(number: int = 1, **changed: Any) -> dict[str, Any]:
    reply: dict[str, Any] = {
        "id": number,
        "title": "Album One",
        "year": 1987,
        "country": "Nowhere",
        "released": "1987-05-00",
        "artists": [{"name": "Artist One (2)", "anv": "", "join": "", "role": ""}],
        "labels": [{"name": "Label One", "catno": "CAT 1", "entity_type": "1"}],
        "formats": [
            {
                "name": "Vinyl",
                "qty": "2",
                "text": "Red",
                "descriptions": ["LP", "Album", '12"', "33 \u2153 RPM"],
            }
        ],
        "genres": ["Genre One"],
        "styles": ["Style One"],
        "tracklist": [
            {"position": "", "title": "Side One", "duration": "", "type_": "heading"},
            {"position": "A1", "title": "Track One", "duration": "3:00", "type_": "track"},
            {"position": "A2", "title": "Track Two", "duration": ""},
        ],
        "identifiers": [
            {"type": "Barcode", "value": "4 006381 333931"},
            {"type": "Barcode", "value": "not a code"},
            {"type": "Matrix / Runout", "value": BARCODE},
        ],
        "images": [
            {"type": "secondary", "uri": "https://i.discogs.com/signed/back.jpeg"},
            {"type": "primary", "uri": PRIMARY},
        ],
        "thumb": THUMB,
        "uri": f"https://www.discogs.com/Artist-One-Album-One/release/{number}",
        "lowest_price": 12.34,
        "num_for_sale": 7,
        "community": {"have": 5, "want": 6},
    }
    return {**reply, **changed}


def discogs_result(number: int = 1, **changed: Any) -> dict[str, Any]:
    reply: dict[str, Any] = {
        "id": number,
        "type": "release",
        "title": "Artist One - Album One",
        "year": "1987",
        "country": "Nowhere",
        "format": ["Vinyl", "LP"],
        "label": ["Label One", "Label One"],
        "catno": "CAT 1",
        "barcode": [BARCODE, "MATRIX 1"],
        "thumb": THUMB,
        "cover_image": PRIMARY,
        "community": {"have": 5, "want": 6},
    }
    return {**reply, **changed}


def discogs_search(*results: dict[str, Any], pages: int = 1) -> dict[str, Any]:
    return {
        "pagination": {"page": 1, "pages": pages, "per_page": 50, "items": len(results)},
        "results": list(results),
    }


def runout(
    value: str, description: str | None = None, kind: str = "Matrix / Runout"
) -> dict[str, str]:
    """An identifier. Without a description the key is left out."""
    described = {} if description is None else {"description": description}
    return {"type": kind, "value": value, **described}


def nine_pressings() -> list[dict[str, Any]]:
    """Nine releases that share one barcode, label and catalogue number.

    Releases 1 to 3 have no year, release 4 has no codes, release 5 has six variants a side,
    release 6 files its codes as barcodes, and releases 7 and 8 carry the same codes.
    """
    found = []
    for number in range(1, 10):
        codes = [
            runout(f"INV-{1000 + number}-A", "Side A runout"),
            runout(f"INV-{1000 + number}-B", "Side B runout"),
        ]
        if number == 4:
            codes = []
        if number == 5:
            codes = [
                runout(f"INV-1005-{side}{variant}", f"Side {side} runout, variant {variant}")
                for side in "AB"
                for variant in range(1, 7)
            ]
        if number == 6:
            codes = [runout(f"INV-1006-{side}", kind="Barcode") for side in "AB"]
        if number == 8:
            codes = [runout("INV-1007-A", "Side A runout"), runout("INV-1007-B", "Side B runout")]
        changed: dict[str, Any] = {
            "identifiers": [{"type": "Barcode", "value": BARCODE}, *codes],
            "released": f"{1980 + number}-03-01",
            "year": 1980 + number,
        }
        if number <= 3:
            changed |= {"year": 0, "released": ""}
        found.append(discogs_release(number, **changed))
    return found


def ol_edition(number: int = 1, **changed: Any) -> dict[str, Any]:
    """One row of Open Library's ``/query.json``."""
    reply: dict[str, Any] = {
        "key": f"/books/OL{number}M",
        "title": "Volume One",
        "publishers": ["Press One"],
        "publish_date": "2011",
        "physical_format": "Paperback",
        "number_of_pages": 400 + number,
        "covers": [-1, 100 + number],
        "languages": [{"key": "/languages/eng"}],
    }
    return {**reply, **changed}


def ol_details(number: int = 1, **changed: Any) -> dict[str, Any]:
    """Open Library's ``/api/books`` with ``jscmd=details``."""
    details: dict[str, Any] = {
        **ol_edition(number),
        "subtitle": "Part One",
        "publish_date": "March 5, 1997",
        "series": ["Series One (2)"],
        "authors": [{"key": "/authors/OL1A", "name": "Writer One"}],
        "isbn_13": ["9780261103573"],
        **changed,
    }
    return {f"OLID:OL{number}M": {"bib_key": f"OLID:OL{number}M", "details": details}}


TOKEN = {"access_token": "invented-token", "expires_in": 3600, "token_type": "bearer"}


def igdb_game(number: int = 1, **changed: Any) -> dict[str, Any]:
    reply: dict[str, Any] = {
        "id": number,
        "name": "Quest One",
        "first_release_date": 946_684_800,
        "platforms": [{"id": 1, "name": "Console One"}, {"id": 2, "name": "Console Two"}],
        "genres": [{"name": "Puzzle"}],
        "cover": {"image_id": "co1abc"},
        "involved_companies": [
            {"company": {"name": "Publisher One"}, "publisher": True, "developer": False},
            {"company": {"name": "Studio One"}, "developer": True},
        ],
        "release_dates": [
            {"platform": {"name": "Console One"}, "y": 2001, "m": 3, "d": 4},
            {"platform": {"name": "Console One"}, "y": 2000, "m": 2},
            {"platform": {"name": "Console Two"}, "y": 2002},
        ],
    }
    return {**reply, **changed}


def bgg_search(*numbers: int) -> str:
    items = "".join(
        f'<item type="boardgame" id="{number}"><name type="primary" value="Tableau {number}"/>'
        '<yearpublished value="1995"/></item>'
        for number in numbers
    )
    return f'<?xml version="1.0" encoding="utf-8"?><items total="{len(numbers)}">{items}</items>'


def bgg_thing(number: int = 13) -> str:
    return (
        f'<?xml version="1.0" encoding="utf-8"?><items><item type="boardgame" id="{number}">'
        "<thumbnail>https://cf.geekdo-images.com/thumb.jpg</thumbnail>"
        f'<name type="primary" sortindex="1" value="Tableau {number}"/>'
        '<name type="alternate" value="Other"/><yearpublished value="1995"/>'
        '<minplayers value="3"/><maxplayers value="4"/><playingtime value="120"/>'
        '<minage value="10"/>'
        '<link type="boardgamedesigner" id="1" value="Designer One"/>'
        '<link type="boardgamepublisher" id="2" value="Publisher One"/>'
        '<link type="boardgameexpansion" id="3" value="Base One" inbound="true"/>'
        '<link type="boardgameexpansion" id="4" value="Its Expansion"/>'
        "</item></items>"
    )


def bgg_entry(
    number: int | str | None = 1,
    *,
    name: str | None = None,
    year: str = "1995",
    collid: int | None = None,
    own: str = "1",
    kind: str = "thing",
    subtype: str = "boardgame",
    versions: tuple[str, ...] = (),
    marks: str = 'prevowned="0" wishlist="0" fortrade="0"',
) -> str:
    """One entry of a collection. ``None`` for the number leaves out its id."""
    objectid = "" if number is None else f' objectid="{number}"'
    entry = "" if collid is None else f' collid="{collid}"'
    version = "".join(
        f'<item type="boardgameversion" id="{900 + place}">'
        f'<name type="primary" value="{each}"/></item>'
        for place, each in enumerate(versions)
    )
    return (
        f'<item objecttype="{kind}"{objectid} subtype="{subtype}"{entry}>'
        f'<name sortindex="1">{name or f"Tableau {number}"}</name>'
        f"<yearpublished>{year}</yearpublished>"
        f'<status own="{own}" {marks}/><numplays>3</numplays><comment>Invented</comment>'
        + (f"<version>{version}</version>" if versions else "")
        + "</item>"
    )


def bgg_collection(*entries: str, total: int | str | None = -1) -> str:
    """A collection reply. ``total``: what it says it holds; the entries unless given."""
    said = len(entries) if total == -1 else total
    head = "" if said is None else f' totalitems="{said}"'
    return f'<?xml version="1.0" encoding="utf-8"?><items{head}>{"".join(entries)}</items>'


def bgg_errors(message: str) -> str:
    return f"<errors><error><message>{message}</message></error></errors>"


def bgg_things(*numbers: int) -> str:
    """One ``/thing`` reply about several games."""
    items = "".join(
        bgg_thing(number).partition("<items>")[2].removesuffix("</items>") for number in numbers
    )
    return f'<?xml version="1.0" encoding="utf-8"?><items>{items}</items>'
