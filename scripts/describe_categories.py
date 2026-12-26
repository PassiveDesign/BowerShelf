"""Print what ``/api/v1/categories`` answers, for the web app's tests.

Run from the repository root::

    PYTHONPATH=server python scripts/describe_categories.py > web/tests/categories.json
"""

import json

from bowershelf.api.categories import describe
from bowershelf.categories.registry import MODULES, load_registry


def described() -> str:
    listed = [describe(category) for category in load_registry(MODULES)]
    return json.dumps(listed, indent=2) + "\n"


if __name__ == "__main__":
    print(described(), end="")
