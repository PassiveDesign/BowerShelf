"""Draw the app icon: three shelves with one teal item. Standard library only.

Run from the repository root: ``python scripts/make_icons.py``.
"""

import struct
import zlib
from pathlib import Path

GROUND = (17, 17, 19)
SHELF = (133, 133, 141)
ITEM = (231, 231, 234)
TEAL = (63, 208, 201)
OUT = Path(__file__).resolve().parents[1] / "web" / "public" / "icons"

Box = tuple[float, float, float, float, tuple[int, int, int]]


def _boxes() -> list[Box]:
    """Rectangles on a 100 by 100 field: left, top, right, bottom, colour."""
    boxes: list[Box] = [(12, top, 88, top + 4, SHELF) for top in (34, 58, 82)]
    widths = (((9, 18), (8, 14), (12, 16)), ((14, 16), (7, 19), (7, 13)), ((8, 13), (8, 17)))
    for shelf, items in enumerate(widths):
        left, floor = 16.0, 34 + shelf * 24
        for width, height in items:
            colour = TEAL if (shelf, width) == (1, 7) and height == 19 else ITEM
            boxes.append((left, floor - height, left + width, floor, colour))
            left += width + 4
    return boxes


def _chunk(name: bytes, data: bytes) -> bytes:
    return struct.pack(">I", len(data)) + name + data + struct.pack(">I", zlib.crc32(name + data))


def png(size: int, scale: float) -> bytes:
    """A square icon with the drawing scaled about its middle."""
    boxes = _boxes()
    rows = bytearray()
    for y in range(size):
        rows.append(0)  # no filter
        down = 50 + ((y + 0.5) / size * 100 - 50) / scale
        line = [box for box in boxes if box[1] <= down < box[3]]
        for x in range(size):
            across = 50 + ((x + 0.5) / size * 100 - 50) / scale
            colour = GROUND
            for left, _, right, _, fill in line:
                if left <= across < right:
                    colour = fill
            rows.extend(colour)
    header = struct.pack(">IIBBBBB", size, size, 8, 2, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + _chunk(b"IHDR", header)
        + _chunk(b"IDAT", zlib.compress(bytes(rows), 9))
        + _chunk(b"IEND", b"")
    )


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "icon-192.png").write_bytes(png(192, 1.0))
    (OUT / "icon-512.png").write_bytes(png(512, 1.0))
    # A maskable icon may be cropped to a circle, so the drawing stays well inside.
    (OUT / "icon-maskable-512.png").write_bytes(png(512, 0.72))


if __name__ == "__main__":
    main()
