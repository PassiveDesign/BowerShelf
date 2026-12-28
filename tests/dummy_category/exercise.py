"""Use the invented category over HTTP, against a copy of the server.

Run by ``tests/test_category_contract.py`` with ``PYTHONPATH`` set to the copy.
Arguments: the copy's server folder and an empty config folder.
"""

import sys
from pathlib import Path
from uuid import uuid4

from fastapi.testclient import TestClient

import bowershelf
from bowershelf.app import create_app
from bowershelf.config import Settings
from bowershelf.security.csrf import HEADER


def check(condition: bool, what: object) -> None:
    if not condition:
        raise SystemExit(f"failed: {what}")


def main(server: Path, config_dir: Path) -> None:
    check(Path(bowershelf.__file__).is_relative_to(server), "the copy is not the code under test")
    app = create_app(Settings(config_dir=config_dir))
    client = TestClient(app, headers={HEADER: "1"})
    setup = client.post(
        "/api/v1/setup",
        json={
            "code": app.state.setup_code._code,
            "username": "first",
            "display_name": "First",
            "password": "x" * 20,
        },
    )
    check(setup.status_code == 201, setup.text)
    client.headers[HEADER] = setup.json()["csrf_token"]

    listed = {item["key"] for item in client.get("/api/v1/categories").json()}
    check("stamps" in listed, listed)
    asked = {"category": "stamps", "lookup": "catalogue"}
    search = client.post("/api/v1/lookups/search", json={**asked, "by": "text", "text": "Nowhere"})
    check(search.status_code == 200, search.text)
    [candidate] = search.json()["candidates"]
    fetched = client.post("/api/v1/lookups/fetch", json={**asked, "ref": candidate["ref"]})
    check(fetched.status_code == 200, fetched.text)
    check(fetched.json()["draft"]["details"] == {"country": "Nowhere"}, fetched.text)

    body = {
        "category": "stamps",
        "name": "Stamp One",
        "barcodes": ["96385074"],
        "details": {"country": "Nowhere", "face_value": "5"},
        "copies": [{"owner": "shared"}],
    }
    created = client.post("/api/v1/titles", json=body)
    check(created.status_code == 201, created.text)
    path = f"/api/v1/titles/{created.json()['id']}"

    edit = {"version": 1, "changes": {"name": "Stamp Two"}}
    check(client.patch(path, json=edit).status_code == 200, "edit")
    stack = client.post(
        "/api/v1/copies",
        json={"title_id": created.json()["id"], "owner": "shared", "quantity": 3},
    )
    check(stack.status_code == 201 and stack.json()["quantity"] == 3, stack.text)
    for query in (
        "barcode=96385074",
        "category=stamps&filter=country:Nowhere",
        "category=stamps&sort=face_value",
    ):
        found = client.get(f"/api/v1/titles?{query}")
        check(found.status_code == 200 and found.json()["total"] == 1, (query, found.text))

    unknown = {"version": 2, "changes": {"details": {"perforations": "12"}}}
    check(client.patch(path, json=unknown).status_code == 422, "unknown field")
    check(client.patch(path, json=edit).status_code == 409, "stale save")
    feed = client.get("/api/v1/sync").json()["changes"]
    check(
        any(item["type"] == "title" and item["data"]["category"] == "stamps" for item in feed),
        "sync feed",
    )
    queued = {
        "type": "title",
        "id": "0f7d7c1a-4b9e-4a53-9a57-2f0f1d6f7b11",
        "data": {**body, "copies": [{"owner": "shared", "id": str(uuid4())}]},
    }
    additions = {"user_id": setup.json()["user"]["id"], "entries": [queued]}
    sent = client.post("/api/v1/sync/additions", json=additions)
    check(sent.json()["results"][0]["status"] == "added", sent.text)

    table = client.get("/api/v1/export/stamps.csv")
    check(table.status_code == 200 and '"Stamp Two"' in table.text, "export")
    check(table.text.count("\r\n") == 4, table.text)  # the header and three copies

    check(client.delete(f"{path}?version=2").status_code == 204, "delete")
    check(client.get(path).status_code == 404, "deleted")


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]))
