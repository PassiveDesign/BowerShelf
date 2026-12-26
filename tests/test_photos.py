"""Photos are resized on the server and carry nothing over from the upload."""

import struct
import zlib
from io import BytesIO
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from PIL import Image
from PIL.PngImagePlugin import PngInfo

from bowershelf.config import PHOTO_MAX_BYTES, Settings
from bowershelf.photos import process
from bowershelf.writer import Writer
from tests.conftest import Account
from tests.records import add, copy, record_body

MARKERS = (b"MARK-EXIF", b"MARK-GPS", b"MARK-XMP", b"MARK-COMMENT")
RED, BLUE = (220, 30, 30), (30, 30, 220)


def picture(
    size: tuple[int, int] = (60, 40),
    kind: str = "JPEG",
    mode: str = "RGB",
    colour: Any = RED,
    **options: Any,
) -> bytes:
    out = BytesIO()
    Image.new(mode, size, colour).save(out, kind, **options)
    return out.getvalue()


def upload(client: TestClient, copy_id: str, data: bytes, media: str = "image/jpeg") -> Any:
    return client.post(
        f"/api/v1/copies/{copy_id}/photos", content=data, headers={"Content-Type": media}
    )


def files(settings: Settings) -> list[Path]:
    return [path for path in (settings.config_dir / "photos").rglob("*") if path.is_file()]


def near(pixel: Any, colour: tuple[int, int, int], within: int = 40) -> bool:
    return all(abs(int(a) - b) < within for a, b in zip(pixel, colour, strict=True))


@pytest.mark.parametrize("size", [(100, 100), (3000, 100)])
def test_sixteen_bit_grey_keeps_its_shade(size: tuple[int, int]) -> None:
    made = process(picture(size, "PNG", "I;16", 30000))
    for data in (made.large, made.small):
        assert near(Image.open(BytesIO(data)).getpixel((20, 5)), (117, 117, 117), within=3)


def test_sixteen_bit_grey_keeps_its_see_through_shade_and_turn() -> None:
    image = Image.new("I;16", (60, 40), 30000)
    # An image, not a number: pasting a number into this mode writes a different value.
    image.paste(Image.new("I;16", (30, 40), 10000), (0, 0))
    assert (image.getpixel((5, 5)), image.getpixel((45, 5))) == (10000, 30000)
    exif = Image.Exif()
    exif[0x0112] = 6
    out = BytesIO()
    image.save(out, "PNG", transparency=10000, exif=exif.tobytes())
    made = process(out.getvalue())
    large = Image.open(BytesIO(made.large))
    assert (made.width, made.height) == (40, 60)
    assert near(large.getpixel((20, 10)), (255, 255, 255), within=3)
    assert near(large.getpixel((20, 50)), (117, 117, 117), within=3)


@pytest.fixture
def title(client: TestClient, account: Account) -> dict[str, Any]:
    return add(client, record_body(copies=[copy(), copy()]))


def stored(client: TestClient, photo_id: str, size: str = "large") -> tuple[bytes, Image.Image]:
    response = client.get(f"/api/v1/photos/{photo_id}?size={size}")
    assert response.status_code == 200, response.text
    assert response.headers["content-type"] == "image/jpeg"
    assert response.headers["cache-control"] == "private, max-age=31536000, immutable"
    return response.content, Image.open(BytesIO(response.content))


def test_the_folder_exists_from_the_start(app: FastAPI, settings: Settings) -> None:
    assert (settings.config_dir / "photos").is_dir()


def test_nothing_hidden_survives_and_the_photo_is_upright(
    client: TestClient, title: dict[str, Any]
) -> None:
    image = Image.new("RGB", (600, 300), BLUE)
    image.paste(RED, (0, 0, 300, 300))
    exif = Image.Exif()
    exif[0x0112] = 6  # turn a quarter clockwise to view
    exif[0x010F] = "MARK-EXIF"
    exif[0x8825] = {29: "MARK-GPS"}
    out = BytesIO()
    image.save(
        out,
        "JPEG",
        exif=exif.tobytes(),
        xmp=b"<x:xmpmeta>MARK-XMP</x:xmpmeta>",
        comment=b"MARK-COMMENT",
    )
    data = out.getvalue()
    assert all(marker in data for marker in MARKERS)

    response = upload(client, title["copies"][0]["id"], data)
    assert response.status_code == 201, response.text
    photo = response.json()
    assert (photo["width"], photo["height"], photo["version"]) == (300, 600, 1)
    for size, expected in (("large", (300, 600)), ("small", (200, 400))):
        content, result = stored(client, photo["id"], size)
        assert result.size == expected
        assert near(result.getpixel((10, 10)), RED)
        assert near(result.getpixel((10, expected[1] - 10)), BLUE)
        assert b"Exif" not in content and b"GPS" not in content
        assert not any(marker in content for marker in MARKERS)
        assert not {"exif", "xmp", "comment", "icc_profile"} & set(result.info)


def test_a_two_picture_file_keeps_the_first(client: TestClient, title: dict[str, Any]) -> None:
    out = BytesIO()
    Image.new("RGB", (50, 50), RED).save(
        out, "MPO", save_all=True, append_images=[Image.new("RGB", (50, 50), BLUE)]
    )
    response = upload(client, title["copies"][0]["id"], out.getvalue())
    assert response.status_code == 201, response.text
    _, result = stored(client, response.json()["id"])
    assert near(result.getpixel((25, 25)), RED)
    assert getattr(result, "n_frames", 1) == 1


def test_png_text_and_transparency(client: TestClient, title: dict[str, Any]) -> None:
    text = PngInfo()
    text.add_text("Comment", "MARK-COMMENT")
    clear = picture(kind="PNG", mode="RGBA", colour=(0, 0, 0, 0), pnginfo=text)
    response = upload(client, title["copies"][0]["id"], clear, "image/png")
    assert response.status_code == 201, response.text
    content, result = stored(client, response.json()["id"])
    assert b"MARK-COMMENT" not in content
    assert near(result.getpixel((5, 5)), (255, 255, 255))


def test_a_palette_png(client: TestClient, title: dict[str, Any]) -> None:
    out = BytesIO()
    Image.new("RGB", (2400, 1200), BLUE).convert("P").save(out, "PNG")
    response = upload(client, title["copies"][0]["id"], out.getvalue(), "image/png")
    assert response.status_code == 201, response.text
    assert (response.json()["width"], response.json()["height"]) == (2000, 1000)
    _, result = stored(client, response.json()["id"], "small")
    assert result.size == (400, 200)
    assert near(result.getpixel((5, 5)), BLUE)


def test_small_photos_are_not_enlarged(client: TestClient, title: dict[str, Any]) -> None:
    photo = upload(client, title["copies"][0]["id"], picture((30, 20))).json()
    assert (photo["width"], photo["height"]) == (30, 20)
    assert stored(client, photo["id"], "small")[1].size == (30, 20)


def png_header(width: int, height: int) -> bytes:
    """A PNG that claims a size without holding the pixels."""

    def chunk(name: bytes, data: bytes) -> bytes:
        return (
            struct.pack(">I", len(data)) + name + data + struct.pack(">I", zlib.crc32(name + data))
        )

    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", header)
        + chunk(b"IDAT", zlib.compress(b"\0" * 100))
        + chunk(b"IEND", b"")
    )


@pytest.mark.parametrize(
    ("data", "media", "status", "code"),
    [
        (b"GIF89a not a photo", "image/jpeg", 415, "photo_type"),
        (picture(kind="GIF", mode="L", colour=0), "image/png", 415, "photo_type"),
        (picture(kind="WEBP"), "image/jpeg", 415, "photo_type"),
        (picture(), "image/webp", 415, "photo_type"),
        (picture(), "application/json", 415, "photo_type"),
        (picture((200, 200))[:400], "image/jpeg", 422, "bad_photo"),
        (png_header(8000, 8000), "image/png", 422, "photo_too_large"),
        (png_header(100_000, 100_000), "image/png", 422, "photo_too_large"),
    ],
    ids=["junk", "gif", "webp", "webp-type", "json-type", "truncated", "large", "huge"],
)
def test_refused_uploads(
    client: TestClient,
    settings: Settings,
    title: dict[str, Any],
    data: bytes,
    media: str,
    status: int,
    code: str,
) -> None:
    response = upload(client, title["copies"][0]["id"], data, media)
    assert response.status_code == status, response.text
    assert response.json()["detail"]["code"] == code
    assert files(settings) == []


@pytest.mark.parametrize("announced", [True, False], ids=["with-length", "without-length"])
def test_too_many_bytes(client: TestClient, title: dict[str, Any], announced: bool) -> None:
    data = b"\0" * (PHOTO_MAX_BYTES + 1)
    response = client.post(
        f"/api/v1/copies/{title['copies'][0]['id']}/photos",
        content=data if announced else iter([data]),
        headers={"Content-Type": "image/jpeg"},
    )
    assert response.status_code == 413
    assert response.json()["detail"]["code"] == "too_large"


def test_sign_in_is_required(client: TestClient, title: dict[str, Any]) -> None:
    copy_id = title["copies"][0]["id"]
    photo = upload(client, copy_id, picture()).json()
    client.cookies.clear()
    assert upload(client, copy_id, picture()).status_code == 401
    assert client.get(f"/api/v1/photos/{photo['id']}").status_code == 401


def test_cover_choice_and_fallback(client: TestClient, title: dict[str, Any]) -> None:
    first_copy, second_copy = (item["id"] for item in title["copies"])
    path = f"/api/v1/titles/{title['id']}"

    def cover() -> str | None:
        [item] = client.get("/api/v1/titles").json()["items"]
        found = item["summary"]["cover"]
        assert found is None or found["type"] == "photo"
        return None if found is None else str(found["id"])

    def choose(version: int, photo_id: str | None) -> Any:
        return client.patch(
            path, json={"version": version, "changes": {"cover_photo_id": photo_id}}
        )

    assert cover() is None
    first = upload(client, first_copy, picture()).json()["id"]
    second = upload(client, second_copy, picture()).json()["id"]
    assert cover() == first
    assert [photo["id"] for photo in client.get(path).json()["photos"]].count(second) == 1
    assert choose(1, second).status_code == 200
    assert cover() == second
    gone = client.delete(f"/api/v1/photos/{second}?version=1")
    assert gone.status_code == 204 and gone.headers["X-BowerShelf-Deletion-Id"]
    assert client.get(f"/api/v1/photos/{second}").status_code == 404
    assert cover() == first
    other = add(client, record_body("Other"))
    foreign = upload(client, other["copies"][0]["id"], picture()).json()["id"]
    for unusable in (second, foreign):
        refused = choose(2, unusable)
        assert refused.status_code == 422
        assert refused.json()["detail"]["code"] == "unknown_photo"
    assert choose(2, None).status_code == 200


def test_deleting_a_copy_takes_its_photos(client: TestClient, title: dict[str, Any]) -> None:
    copy_id = title["copies"][0]["id"]
    photo = upload(client, copy_id, picture()).json()["id"]
    assert client.delete(f"/api/v1/copies/{copy_id}?version=1").status_code == 204
    assert client.get(f"/api/v1/photos/{photo}").status_code == 404
    assert upload(client, copy_id, picture()).status_code == 404


def test_twenty_to_a_copy(client: TestClient, title: dict[str, Any]) -> None:
    copy_id = title["copies"][0]["id"]
    for _ in range(20):
        assert upload(client, copy_id, picture((4, 4))).status_code == 201
    response = upload(client, copy_id, picture((4, 4)))
    assert response.status_code == 422
    assert response.json()["detail"]["code"] == "too_many_photos"


def test_a_failed_write_leaves_no_files(
    client: TestClient,
    settings: Settings,
    title: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def broken(*_: object) -> None:
        assert len(files(settings)) == 2
        raise RuntimeError("the database is gone")

    monkeypatch.setattr(Writer, "create", broken)
    with pytest.raises(RuntimeError):
        upload(client, title["copies"][0]["id"], picture())
    assert files(settings) == []
