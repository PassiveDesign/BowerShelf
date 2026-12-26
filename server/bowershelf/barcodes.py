"""Product barcodes: EAN-13, UPC-A and EAN-8 (hard problem 6)."""

import re

_DIGITS = re.compile(r"[0-9]+")


class BarcodeError(ValueError):
    """Not a usable barcode. The message is plain enough to show."""


def normalise(raw: str) -> str:
    """Return the one stored form of a code, or raise ``BarcodeError``."""
    code = raw.replace(" ", "").replace("-", "")
    if not _DIGITS.fullmatch(code):
        raise BarcodeError("A barcode holds only the digits 0 to 9")
    if len(code) not in (8, 12, 13):
        raise BarcodeError("A barcode has 8, 12 or 13 digits")
    # GS1: weights 3, 1, 3, ... starting beside the check digit.
    total = sum(
        int(digit) * (3 if place % 2 == 0 else 1) for place, digit in enumerate(reversed(code[:-1]))
    )
    if (total + int(code[-1])) % 10:
        raise BarcodeError("The check digit is wrong, so a digit was mistyped")
    # UPC-A is the EAN-13 with a leading zero. EAN-8 stays as it is.
    return "0" + code if len(code) == 12 else code
