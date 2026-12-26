"""Invented replies in the shapes the vendors document. Nothing here is real data."""

from typing import Any

BARCODE = "4006381333931"
UPC = "036000291452"
THUMB = "https://i.discogs.com/signed/thumb-1.jpeg"
PRIMARY = "https://i.discogs.com/signed/primary-1.jpeg"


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
