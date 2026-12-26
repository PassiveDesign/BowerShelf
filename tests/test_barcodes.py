import pytest

from bowershelf.barcodes import BarcodeError, normalise


def with_check(body: str) -> str:
    """An independent GS1 helper: pad to 17 digits, then weight from the left."""
    padded = body.rjust(17, "0")
    total = sum(int(digit) * (1 if place % 2 else 3) for place, digit in enumerate(padded))
    return body + str(-total % 10)


EAN13 = with_check("500123456789")
UPCA = with_check("03600029145")
EAN8 = with_check("9638507")


def test_valid_codes() -> None:
    assert normalise(EAN13) == EAN13
    assert normalise(EAN8) == EAN8
    assert normalise(UPCA) == "0" + UPCA


def test_upc_a_and_its_ean13_form_are_one_code() -> None:
    assert normalise(UPCA) == normalise("0" + UPCA)


@pytest.mark.parametrize("code", [EAN13, UPCA, EAN8])
def test_every_single_digit_error_is_refused(code: str) -> None:
    for place, digit in enumerate(code):
        for other in "0123456789".replace(digit, ""):
            with pytest.raises(BarcodeError, match="check digit"):
                normalise(code[:place] + other + code[place + 1 :])


@pytest.mark.parametrize("length", [0, 1, 7, 9, 11, 14])
def test_wrong_length(length: int) -> None:
    with pytest.raises(BarcodeError):
        normalise("0" * length)


def test_separators_are_ignored() -> None:
    assert normalise(f" {EAN13[0]}-{EAN13[1:7]} {EAN13[7:]} ") == EAN13


@pytest.mark.parametrize(
    "raw",
    [
        EAN8[:-1] + "\u0661",  # Arabic-Indic digit
        "\uff10" * 8,  # full-width digits
        EAN8[:-1] + "\u00b2",  # superscript two
        EAN8 + "\n",
        "abcdefgh",
    ],
)
def test_only_ascii_digits(raw: str) -> None:
    with pytest.raises(BarcodeError, match="digits 0 to 9"):
        normalise(raw)
