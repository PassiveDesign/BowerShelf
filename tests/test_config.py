from pathlib import Path

import pytest

from bowershelf.config import ConfigError, Settings, load_settings


def test_lookup_settings_are_read_and_kept_out_of_repr(tmp_path: Path) -> None:
    env = {
        "BOWERSHELF_CONTACT_EMAIL": "owner@example.test",
        "BOWERSHELF_DISCOGS_TOKEN": "  invented-key ",
        "BOWERSHELF_IGDB_CLIENT_ID": "",
        "BOWERSHELF_IGDB_CLIENT_SECRET": "   ",
        "BOWERSHELF_BGG_TOKEN": "other-invented",
        "BOWERSHELF_STEAM_API_KEY": "more-invented",
    }
    settings = load_settings(env, tmp_path)
    assert settings.contact_email == "owner@example.test"
    assert settings.lookup_keys == {
        "BOWERSHELF_DISCOGS_TOKEN": "invented-key",
        "BOWERSHELF_BGG_TOKEN": "other-invented",
        "BOWERSHELF_STEAM_API_KEY": "more-invented",
    }
    assert "invented" not in repr(settings)


def test_defaults(tmp_path: Path) -> None:
    assert load_settings({}, tmp_path) == Settings(tmp_path, 8485, "AUD", ())


def test_empty_values_mean_default(tmp_path: Path) -> None:
    env = {"BOWERSHELF_PORT": "", "BOWERSHELF_CURRENCY": "", "BOWERSHELF_TRUSTED_PROXIES": ""}
    assert load_settings(env, tmp_path) == Settings(tmp_path)


@pytest.mark.parametrize(
    ("value", "words"),
    [
        ("", ()),
        (" , ,", ()),
        ("bgg", ("bgg",)),
        ("openlibrary,bgg", ("openlibrary", "bgg")),
        (" OpenLibrary , BGG ", ("openlibrary", "bgg")),
        ("bgg,bgg,Bgg", ("bgg",)),
        ("nonsense;;", ("nonsense;;",)),
    ],
)
def test_store_covers(tmp_path: Path, value: str, words: tuple[str, ...]) -> None:
    assert load_settings({"BOWERSHELF_STORE_COVERS": value}, tmp_path).store_covers == words


def test_values_are_read(tmp_path: Path) -> None:
    env = {
        "BOWERSHELF_PORT": "9000",
        "BOWERSHELF_CURRENCY": "NZD",
        "BOWERSHELF_TRUSTED_PROXIES": "192.0.2.1, 198.51.100.0/24",
    }
    settings = load_settings(env, tmp_path)
    assert settings.port == 9000
    assert settings.currency == "NZD"
    assert settings.trusted_proxies == ("192.0.2.1", "198.51.100.0/24")


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("BOWERSHELF_PORT", "0"),
        ("BOWERSHELF_PORT", "65536"),
        ("BOWERSHELF_PORT", "eighty"),
        ("BOWERSHELF_CURRENCY", "aud"),
        ("BOWERSHELF_CURRENCY", "DOLLARS"),
        ("BOWERSHELF_TRUSTED_PROXIES", "*"),
        ("BOWERSHELF_TRUSTED_PROXIES", "192.0.2.1,proxy.example.test"),
        ("BOWERSHELF_CONTACT_EMAIL", "owner"),
        ("BOWERSHELF_CONTACT_EMAIL", "Owner <owner@example.test>"),
        ("BOWERSHELF_CONTACT_EMAIL", "owner@example.test\n"),
        ("BOWERSHELF_CONTACT_EMAIL", "o" * 250 + "@example.test"),
        ("BOWERSHELF_DISCOGS_TOKEN", "two words"),
        ("BOWERSHELF_BGG_TOKEN", "k\u00e9y"),
        ("BOWERSHELF_IGDB_CLIENT_ID", "k" * 501),
    ],
)
def test_bad_values_name_the_variable_only(tmp_path: Path, name: str, value: str) -> None:
    with pytest.raises(ConfigError) as caught:
        load_settings({name: value}, tmp_path)
    assert name in str(caught.value)
    if len(value) > 1:
        assert value not in str(caught.value)
