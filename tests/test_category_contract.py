"""Hard problem 1: a new category is one folder and one line, with no core change."""

import difflib
import hashlib
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

from bowershelf.categories.registry import MODULES, load_registry
from tests.dummy_category.stamps import CATEGORY as STAMPS

TESTS = Path(__file__).parent
SERVER = TESTS.parent / "server"
DUMMY = TESTS / "dummy_category"
REGISTRY = "bowershelf/categories/registry.py"


def hashes(root: Path) -> dict[str, str]:
    return {
        path.relative_to(root).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in root.rglob("*")
        if path.is_file() and "__pycache__" not in path.parts
    }


def test_a_new_category_needs_only_its_folder_and_one_line(tmp_path: Path) -> None:
    server = tmp_path / "server"
    skip = shutil.ignore_patterns("__pycache__")
    shutil.copytree(SERVER, server, ignore=skip)
    shutil.copytree(DUMMY / "stamps", server / "bowershelf/categories/stamps", ignore=skip)
    registry = server / REGISTRY
    original = registry.read_text("utf-8")
    anchor = '    "bowershelf.categories.vinyl",\n'
    assert anchor in original
    registry.write_text(
        original.replace(anchor, anchor + '    "bowershelf.categories.stamps",\n'), "utf-8"
    )

    before, after = hashes(SERVER), hashes(server)
    assert set(before) - set(after) == set()
    changed = {name for name in after if before.get(name) != after[name]}
    assert changed == {REGISTRY, "bowershelf/categories/stamps/__init__.py"}
    diff = list(
        difflib.unified_diff(original.splitlines(), registry.read_text("utf-8").splitlines(), n=0)
    )[2:]
    assert [line for line in diff if line.startswith("-")] == []
    assert len([line for line in diff if line.startswith("+")]) == 1

    result = subprocess.run(  # noqa: S603
        [sys.executable, str(DUMMY / "exercise.py"), str(server), str(tmp_path / "config")],
        env={**os.environ, "PYTHONPATH": str(server), "PYTHONDONTWRITEBYTECODE": "1"},
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert result.returncode == 0, result.stdout + result.stderr


def test_core_code_names_no_category() -> None:
    keys = [category.key for category in load_registry(MODULES)] + ["stamps"]
    word = re.compile(rf"\b({'|'.join(keys)})\b", re.IGNORECASE)
    package = SERVER / "bowershelf"
    found = [
        f"{path.relative_to(package)}:{number}"
        for path in sorted(package.rglob("*"))
        if path.suffix in (".py", ".sql")
        and "categories" not in path.relative_to(package).parts[:1]
        for number, line in enumerate(path.read_text("utf-8").splitlines(), start=1)
        if word.search(line)
    ]
    assert found == []


def test_the_dummy_type_works_with_neither_plays_nor_statuses() -> None:
    assert STAMPS.plays is None and STAMPS.statuses == ()
