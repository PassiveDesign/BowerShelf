"""Turn an uploaded picture into two clean JPEG files. The only code that uses Pillow.

Only a freshly made image is ever saved, so no EXIF, location, XMP, comment or colour
profile from the upload can follow it.
"""

import struct
import threading
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path
from typing import Literal

from PIL import Image, ImageMath, ImageOps, UnidentifiedImageError

from bowershelf.errors import api_error

MAX_PIXELS = 52_000_000
LARGE_SIDE = 2000
SMALL_SIDE = 400
Size = Literal["small", "large"]
# Held while stored pictures are removed, and while a backup reads them.
FILES_LOCK = threading.Lock()
# Decoding a large photo takes a lot of memory, so one at a time.
_ONE_AT_A_TIME = threading.BoundedSemaphore(1)


@dataclass(frozen=True)
class Processed:
    large: bytes
    small: bytes
    width: int
    height: int


def _jpeg(image: Image.Image, quality: int) -> bytes:
    out = BytesIO()
    image.save(out, "JPEG", quality=quality)
    return out.getvalue()


def _eight_bit(wide: Image.Image) -> Image.Image:
    """16-bit greyscale in 8 bits. Converting it as it is clips nearly every pixel to white."""
    whole = wide.convert("I")
    grey = whole.point(lambda value: value * (1 / 256)).convert("L")
    # The one grey that is see-through is a 16-bit value too.
    see_through = wide.info.get("transparency")
    grey.info.pop("transparency", None)  # converting may carry over or change the 16-bit value
    if see_through is not None:
        alpha = ImageMath.lambda_eval(lambda a: (a["whole"] != see_through) * 255, whole=whole)
        grey.putalpha(alpha.convert("L"))
    return grey


def _convert(data: bytes, formats: tuple[str, ...]) -> Processed:
    # Not image.format: many phone JPEGs carry a second picture and report MPO.
    with Image.open(BytesIO(data), formats=formats) as opened:
        if opened.width * opened.height > MAX_PIXELS:
            raise Image.DecompressionBombError("too many pixels")
        image: Image.Image = opened
        if image.mode.startswith("I;16"):
            image = _eight_bit(image)
        # Palette images resize badly.
        if image.mode in ("1", "P", "PA", "LA"):
            image = image.convert("RGBA")
        # Never enlarges, and reads a large JPEG at a reduced size.
        image.thumbnail((LARGE_SIDE, LARGE_SIDE), Image.Resampling.LANCZOS)
        upright = ImageOps.exif_transpose(image)
        clean = Image.new("RGB", upright.size, "white")
        if upright.has_transparency_data:
            see_through = upright.convert("RGBA")
            clean.paste(see_through, mask=see_through.getchannel("A"))
        else:
            clean.paste(upright.convert("RGB"))
    small = clean.copy()
    small.thumbnail((SMALL_SIDE, SMALL_SIDE), Image.Resampling.LANCZOS)
    return Processed(_jpeg(clean, 85), _jpeg(small, 80), clean.width, clean.height)


def process(data: bytes, formats: tuple[str, ...] = ("JPEG", "PNG")) -> Processed:
    with _ONE_AT_A_TIME:
        try:
            return _convert(data, formats)
        except UnidentifiedImageError:
            raise api_error(415, "photo_type", "Use a JPEG or PNG photo") from None
        except Image.DecompressionBombError:
            raise api_error(422, "photo_too_large", "That photo has too many pixels") from None
        except (OSError, ValueError, SyntaxError, EOFError, struct.error):
            raise api_error(422, "bad_photo", "That photo cannot be read") from None


class PhotoStore:
    """``<root>/<first two of id>/<id>.jpg`` and ``<id>.small.jpg``."""

    def __init__(self, root: Path) -> None:
        self.root = root

    def path(self, photo_id: str, size: Size) -> Path:
        suffix = ".small.jpg" if size == "small" else ".jpg"
        return self.root / photo_id[:2] / f"{photo_id}{suffix}"

    def write(self, photo_id: str, processed: Processed) -> None:
        """Both files or neither, each written whole before it gets its name."""
        files: tuple[tuple[Size, bytes], ...] = (
            ("large", processed.large),
            ("small", processed.small),
        )
        try:
            for size, data in files:
                path = self.path(photo_id, size)
                path.parent.mkdir(exist_ok=True)
                part = path.with_name(path.name + ".part")
                part.write_bytes(data)
                part.replace(path)
        except BaseException:
            self.remove(photo_id)
            raise

    def remove(self, photo_id: str) -> None:
        sizes: tuple[Size, ...] = ("large", "small")
        for size in sizes:
            path = self.path(photo_id, size)
            path.unlink(missing_ok=True)
            path.with_name(path.name + ".part").unlink(missing_ok=True)
