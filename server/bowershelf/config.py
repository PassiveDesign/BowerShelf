"""Settings read from the environment."""

import ipaddress
import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path

DEFAULT_PORT = 8485
DEFAULT_CURRENCY = "AUD"
PHOTO_MAX_BYTES = 25 * 1024 * 1024
# The keys of the lookup services. All are optional.
LOOKUP_KEY_NAMES = (
    "BOWERSHELF_DISCOGS_TOKEN",
    "BOWERSHELF_IGDB_CLIENT_ID",
    "BOWERSHELF_IGDB_CLIENT_SECRET",
    "BOWERSHELF_BGG_TOKEN",
)
MAX_KEY = 500
MAX_EMAIL = 254


class ConfigError(ValueError):
    """A setting is not usable. The message names the variable, never its value."""


@dataclass(frozen=True)
class Settings:
    config_dir: Path
    port: int = DEFAULT_PORT
    currency: str = DEFAULT_CURRENCY
    trusted_proxies: tuple[str, ...] = ()
    contact_email: str = ""
    # By variable name. Kept out of repr, so that a logged Settings shows no key.
    lookup_keys: Mapping[str, str] = field(default_factory=dict, repr=False)


def _port(text: str) -> int:
    if not re.fullmatch(r"[0-9]{1,5}", text) or not 1 <= int(text) <= 65535:
        raise ConfigError("BOWERSHELF_PORT must be a number from 1 to 65535")
    return int(text)


def _currency(text: str) -> str:
    if not re.fullmatch(r"[A-Z]{3}", text):
        raise ConfigError("BOWERSHELF_CURRENCY must be three capital letters")
    return text


def _proxies(text: str) -> tuple[str, ...]:
    proxies = tuple(part.strip() for part in text.split(",") if part.strip())
    for proxy in proxies:
        try:
            ipaddress.ip_network(proxy)
        except ValueError:
            raise ConfigError(
                "BOWERSHELF_TRUSTED_PROXIES must be a comma-separated list of addresses or networks"
            ) from None
    return proxies


def _email(text: str) -> str:
    address = r"[^\s@<>()]+@[^\s@<>()]+"
    if text and not (
        len(text) <= MAX_EMAIL
        and text.isascii()
        and text.isprintable()
        and re.fullmatch(address, text)
    ):
        raise ConfigError("BOWERSHELF_CONTACT_EMAIL must be an email address")
    return text


def _lookup_keys(env: Mapping[str, str]) -> dict[str, str]:
    keys = {}
    for name in LOOKUP_KEY_NAMES:
        value = env.get(name, "").strip()
        if not value:
            continue
        if len(value) > MAX_KEY or not re.fullmatch(r"[!-~]+", value):
            raise ConfigError(f"{name} must be printable ASCII without spaces")
        keys[name] = value
    return keys


def load_settings(env: Mapping[str, str], config_dir: Path) -> Settings:
    return Settings(
        config_dir=config_dir,
        port=_port(env.get("BOWERSHELF_PORT") or str(DEFAULT_PORT)),
        currency=_currency(env.get("BOWERSHELF_CURRENCY") or DEFAULT_CURRENCY),
        trusted_proxies=_proxies(env.get("BOWERSHELF_TRUSTED_PROXIES", "")),
        contact_email=_email(env.get("BOWERSHELF_CONTACT_EMAIL", "")),
        lookup_keys=_lookup_keys(env),
    )
