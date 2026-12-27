"""A date that may stop at the year or the month."""

from datetime import date
from typing import Annotated

from pydantic import AfterValidator, StringConstraints


def _real_date(value: str) -> str:
    if len(value) == 10:
        date.fromisoformat(value)
    return value


# YYYY, YYYY-MM or YYYY-MM-DD.
PartialDate = Annotated[
    str,
    StringConstraints(pattern=r"^[0-9]{4}(-(0[1-9]|1[0-2])(-(0[1-9]|[12][0-9]|3[01]))?)?$"),
    AfterValidator(_real_date),
]
