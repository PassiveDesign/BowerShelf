"""Put stored covers, or many photos, straight into a running container's data.

Piped in: ``docker exec -i -u <uid> <name> python - <covers|photos> <count> < furnish.py``.
No vendor is asked for anything.
"""

import sys
from io import BytesIO
from pathlib import Path
from uuid import uuid4

from PIL import Image

from bowershelf.categories.registry import MODULES, load_registry
from bowershelf.clock import SystemClock
from bowershelf.db import Database
from bowershelf.photos import PhotoStore, process
from bowershelf.security.sessions import SignedInUser
from bowershelf.writer import Writer


def picture(number: int) -> bytes:
    image = Image.effect_noise((300, 300), 40).convert("RGB")
    image.putpixel((0, 0), (number % 256, number // 256, 7))
    out = BytesIO()
    image.save(out, "JPEG", quality=90)
    return out.getvalue()


def main() -> None:
    kind, count = sys.argv[1], int(sys.argv[2])
    database = Database(Path("/config/bowershelf.db"))
    registry = load_registry(MODULES)
    files = PhotoStore(Path("/config") / kind)
    with database.write() as connection:
        user_id = connection.execute("SELECT id FROM users ORDER BY created_at").fetchone()[0]
        writer = Writer(
            connection, SignedInUser(user_id, "", "", False, 0, ""), SystemClock().now(), registry
        )
        titles = [
            r[0] for r in connection.execute("SELECT id FROM titles WHERE deleted_at IS NULL")
        ]
        copies = [
            r[0] for r in connection.execute("SELECT id FROM copies WHERE deleted_at IS NULL")
        ]
        for number in range(count):
            record_id = str(uuid4())
            made = process(picture(number))
            files.write(record_id, made)
            record = {**writer.fresh(record_id), "width": made.width, "height": made.height}
            if kind == "covers":
                record |= {"title_id": titles[number], "source": "coverart", "ref": str(number)}
                writer.create("cover", record)
            else:
                writer.create("photo", record | {"copy_id": copies[number % len(copies)]})


if __name__ == "__main__":
    main()
