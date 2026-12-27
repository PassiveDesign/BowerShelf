"""ISBNs, of 10 characters or 13, kept as 13 digits."""

import re

from bowershelf.barcodes import BarcodeError, normalise

_SHAPE = re.compile(r"[0-9]{9}[0-9X]|97[89][0-9]{10}")
_WRONG = "The check digit is wrong, so a digit was mistyped"


def isbn13(text: str) -> str:
    """The 13 digits of an ISBN, or ``ValueError`` in words plain enough to show."""
    code = text.replace(" ", "").replace("-", "").upper()
    if not _SHAPE.fullmatch(code):
        raise ValueError("An ISBN has 10 characters or 13 digits, the latter from 978 or 979")
    if len(code) == 13:
        try:
            return normalise(code)
        except BarcodeError as error:
            raise ValueError(str(error)) from None
    digits = [10 if c == "X" else int(c) for c in code]
    if sum(digit * (10 - place) for place, digit in enumerate(digits)) % 11:
        raise ValueError(_WRONG)
    body = "978" + code[:9]
    total = sum(int(c) * (1 if place % 2 == 0 else 3) for place, c in enumerate(body))
    return body + str((10 - total % 10) % 10)
