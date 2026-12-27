"""Books: ISBNs that are checked, editions that are all offered, and hand entry with no key."""

from typing import Any

import httpx2
import pytest
from fastapi.testclient import TestClient

from bowershelf.categories.book.isbn import isbn13
from bowershelf.categories.book.openlibrary import publish_date
from bowershelf.config import Settings
from tests.conftest import Account, FakeVendors
from tests.records import add, copy
from tests.vendor_replies import ol_details, ol_edition

HOST = "openlibrary.org"
BOOK = {"category": "book", "lookup": "openlibrary"}
ISBN = "9780261103573"
SEARCH = "/api/v1/lookups/search"
FETCH = "/api/v1/lookups/fetch"


def body(name: str = "Volume One", **fields: Any) -> dict[str, Any]:
    details = {"authors": ["Writer One"], "publisher": "Press One"}
    return {"category": "book", "name": name, "details": details, "copies": [copy()], **fields}


@pytest.mark.parametrize(
    ("typed", "kept"),
    [
        ("978-0-261-10357-3", ISBN),
        ("0-261-10357-1", ISBN),
        ("080442957x", "9780804429573"),
        ("9791090636071", "9791090636071"),
    ],
)
def test_an_isbn_is_kept_as_13_digits(typed: str, kept: str) -> None:
    assert isbn13(typed) == kept


@pytest.mark.parametrize("typed", ["9780261103574", "0261103572", "4006381333931", "978", "X" * 10])
def test_a_bad_isbn_is_refused(typed: str) -> None:
    with pytest.raises(ValueError, match="ISBN|check digit"):
        isbn13(typed)


def test_a_wrong_check_digit_asks_nobody(
    client: TestClient, account: Account, vendors: FakeVendors
) -> None:
    reply = client.post(SEARCH, json={**BOOK, "by": "isbn", "text": "9780261103574"})
    assert reply.status_code == 422
    assert "check digit" in reply.json()["detail"]["message"]
    assert vendors.calls == []


@pytest.mark.parametrize(
    ("listed", "read"),
    [
        ("1997", "1997"),
        ("1997-03-05", "1997-03-05"),
        ("March 1997", "1997-03"),
        ("March 5, 1997", "1997-03-05"),
        ("February 30, 1997", "1997"),
        ("c1997.", "1997"),
        ("1997, 2002", None),
        ("", None),
    ],
)
def test_dates(listed: str, read: str | None) -> None:
    assert publish_date(listed) == read


def test_two_editions_for_one_isbn_are_both_offered(
    client: TestClient, account: Account, vendors: FakeVendors, settings: Settings
) -> None:
    vendors.json(HOST, "/query.json", [ol_edition(1), ol_edition(2), {"key": "/works/OL1W"}])
    reply = client.post(SEARCH, json={**BOOK, "by": "isbn", "text": ISBN}).json()
    assert [item["ref"] for item in reply["candidates"]] == ["OL1M", "OL2M"]
    assert reply["candidates"][0]["detail"] == (
        "Press One \u00b7 2011 \u00b7 Paperback \u00b7 401 pages"
    )
    assert reply["candidates"][0]["image"] == "https://covers.openlibrary.org/b/id/101-M.jpg"
    [call] = vendors.calls
    assert call.url.params["isbn_13"] == ISBN and "( " in call.headers["user-agent"]
    assert list((settings.config_dir / "covers").iterdir()) == []


def test_a_typed_isbn_is_asked_again_in_its_older_form(
    client: TestClient, account: Account, vendors: FakeVendors
) -> None:
    vendors.json(HOST, "/query.json", [])
    reply = client.post(SEARCH, json={**BOOK, "by": "isbn", "text": ISBN}).json()
    assert reply["candidates"] == []
    assert [call.url.params.get("isbn_10") for call in vendors.calls] == [None, "0261103571"]
    vendors.calls.clear()
    scanned = client.post("/api/v1/scan", json={"code": "9791090636071"}).json()
    assert scanned["found"][0]["candidates"] == []
    assert len(vendors.calls) == 1


def test_a_search_by_name(client: TestClient, account: Account, vendors: FakeVendors) -> None:
    edition = {
        "key": "/books/OL7M",
        "title": "Volume One",
        "publisher": ["Press One"],
        "publish_date": ["1967"],
    }
    work = {"author_name": ["Writer One"], "title": "Volume", "editions": {"docs": [edition]}}
    vendors.json(HOST, "/search.json", {"numFound": 60, "docs": [work, {"title": "No edition"}]})
    reply = client.post(SEARCH, json={**BOOK, "by": "text", "text": "volume"}).json()
    assert reply["more"] is True
    [found] = reply["candidates"]
    assert (found["ref"], found["detail"]) == ("OL7M", "Writer One \u00b7 Press One \u00b7 1967")
    assert vendors.calls[0].url.params["limit"] == "50"


def test_a_fetch_fills_the_fields(
    client: TestClient, account: Account, vendors: FakeVendors
) -> None:
    vendors.json(HOST, "/api/books", ol_details(1))
    reply = client.post(FETCH, json={**BOOK, "ref": "OL1M"}).json()
    assert reply["draft"] == {
        "name": "Volume One: Part One",
        "year": 1997,
        "barcodes": [ISBN],
        "details": {
            "authors": ["Writer One"],
            "publisher": "Press One",
            "format": "Paperback",
            "language": "English",
            "series": "Series One",
            "series_number": "2",
            "isbn": ISBN,
            "pages": 401,
            "publish_date": "1997-03-05",
            "open_library_id": "OL1M",
        },
    }
    client.post(FETCH, json={**BOOK, "ref": "OL1M"})
    assert len(vendors.calls) == 1  # kept


def test_the_author_is_asked_for_when_the_details_name_none(
    client: TestClient, account: Account, vendors: FakeVendors
) -> None:
    named = {"OLID:OL2M": {"authors": [{"name": "Writer Two"}]}}
    bare = ol_details(
        2,
        authors=None,
        series=None,
        isbn_13=["123"],
        languages=[{"key": "/languages/swe"}],
        publish_date="someday",
        number_of_pages="many",
    )
    vendors.register(
        "GET",
        HOST,
        "/api/books",
        lambda request: httpx2.Response(
            200, json=named if request.url.params["jscmd"] == "data" else bare
        ),
    )
    draft = client.post(FETCH, json={**BOOK, "ref": "OL2M"}).json()["draft"]
    assert draft["details"]["authors"] == ["Writer Two"]
    assert (draft["barcodes"], draft["year"], draft["details"]["language"]) == ([], None, "swe")
    assert "pages" not in draft["details"] and "isbn" not in draft["details"]


@pytest.mark.parametrize("ref", ["OL1W", "../x", "OL1M&jscmd=data"])
def test_only_an_edition_can_be_fetched(
    client: TestClient, account: Account, vendors: FakeVendors, ref: str
) -> None:
    assert client.post(FETCH, json={**BOOK, "ref": ref}).status_code == 422
    assert vendors.calls == []


@pytest.mark.parametrize(
    "fields",
    [
        {"details": {"artists": ["x"]}},
        {"details": {"isbn": "9780261103574"}},
        {"details": {"pages": 0}},
        {"details": {"open_library_id": "OL1W"}},
        {"copies": [copy(details={"signed": "maybe"})]},
        {"copies": [copy(details={"media_condition": "NM"})]},
    ],
)
def test_an_unknown_key_or_value_is_refused(
    client: TestClient, account: Account, fields: dict[str, Any]
) -> None:
    assert client.post("/api/v1/titles", json=body(**fields)).status_code == 422


def test_by_hand_with_filters_sorts_and_duplicates(
    client: TestClient, account: Account, vendors: FakeVendors
) -> None:
    held = copy(details={"condition": "very_good", "signed": "yes"})
    add(client, body("Second", details={"authors": ["Zed"], "series": "B"}, copies=[held]))
    add(client, body("First", details={"authors": ["Abe"], "series": "A", "isbn": ISBN}))
    listed = client.get("/api/v1/titles", params={"category": "book", "sort": "author"}).json()
    assert [item["name"] for item in listed["items"]] == ["First", "Second"]
    signed = client.get("/api/v1/titles", params={"category": "book", "filter": "signed:yes"})
    assert [item["name"] for item in signed.json()["items"]] == ["Second"]
    data = {
        **body("Again", details={"isbn": "0261103571"}),
        "copies": [{"id": "33333333-3333-4333-8333-333333333333", **copy()}],
    }
    entry = {"type": "title", "id": "22222222-2222-4222-8222-222222222222", "data": data}
    reply = client.post(
        "/api/v1/sync/additions", json={"user_id": account.user_id, "entries": [entry]}
    ).json()
    assert reply["results"][0]["possible_duplicates"] != [], reply
    assert vendors.calls == []
