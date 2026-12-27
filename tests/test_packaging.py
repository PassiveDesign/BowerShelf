"""The Unraid template agrees with what the container actually reads."""

import re
from pathlib import Path
from xml.etree import ElementTree

import pytest

ROOT = Path(__file__).resolve().parents[1]
TEMPLATE = ROOT / "unraid" / "bowershelf.xml"


def configs(kind: str) -> list[ElementTree.Element]:
    root = ElementTree.parse(TEMPLATE).getroot()  # noqa: S314 - our own file
    assert (root.tag, root.attrib["version"]) == ("Container", "2")
    return [item for item in root.findall("Config") if item.attrib["Type"] == kind]


def test_port_path_and_link_agree() -> None:
    root = ElementTree.parse(TEMPLATE).getroot()  # noqa: S314 - our own file
    [port] = configs("Port")
    [path] = configs("Path")
    assert port.attrib["Target"] == port.text == "8485"
    assert root.findtext("WebUI") == "http://[IP]:[PORT:8485]/"
    assert path.attrib["Target"] == "/config"
    assert path.text == "/mnt/cache/appdata/bowershelf"
    assert root.findtext("Repository") == "ghcr.io/passivedesign/bowershelf:latest"


def test_every_variable_is_one_the_container_reads() -> None:
    read = (ROOT / "server" / "bowershelf" / "config.py").read_text("utf-8") + (
        ROOT / "docker" / "entrypoint.sh"
    ).read_text("utf-8")
    names = [item.attrib["Target"] for item in configs("Variable")]
    assert names, "the template sets nothing"
    for name in names:
        assert re.search(rf"\b{name}\b", read), name
    assert "BOWERSHELF_PORT" not in names


@pytest.mark.parametrize(
    "name",
    [
        "BOWERSHELF_DISCOGS_TOKEN",
        "BOWERSHELF_IGDB_CLIENT_ID",
        "BOWERSHELF_IGDB_CLIENT_SECRET",
        "BOWERSHELF_BGG_TOKEN",
    ],
)
def test_the_lookup_keys_are_masked_and_empty(name: str) -> None:
    [key] = [c for c in configs("Variable") if c.attrib["Target"] == name]
    assert (key.attrib["Mask"], key.attrib["Required"]) == ("true", "false")
    assert not key.attrib["Default"] and not key.text
