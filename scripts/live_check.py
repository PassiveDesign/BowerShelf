"""Call each lookup service once and say whether it answered. For whoever deploys.

    docker exec bowershelf python /app/scripts/live_check.py

It reads the settings from the environment and opens no database. A line names a service
and one of a few fixed words; never a key, an address or anything the service sent.
Exit code 1 means a service failed, 2 that the settings cannot be used.
"""

import logging
import os
import sys
import time
from collections.abc import Callable, Mapping
from pathlib import Path

import httpx2

from bowershelf.categories.registry import MODULES, load_registry
from bowershelf.clock import SystemClock
from bowershelf.config import ConfigError, load_settings
from bowershelf.covers import FORMATS
from bowershelf.lookups.contract import Busy, NotFound, Refused, Vendor
from bowershelf.lookups.http import Web
from bowershelf.photos import process


def _result(web: Web, vendor: Vendor, name: str, ask: Callable[[], object]) -> str:
    if web.state(vendor) == "no_key":
        return f"SKIP {name}: {' and '.join(vendor.needs)} is not set"
    try:
        ask()
    except Busy:
        reason = "busy"
    except Refused:
        reason = "refused"
    except NotFound:
        reason = "not found"
    except Exception:  # the words of an error could hold anything
        reason = "failed"
    else:
        return f"PASS {name}"
    return f"FAIL {name}: {reason}"


def _lines(web: Web, vendor: Vendor, stored: tuple[str, ...]) -> list[str]:
    """The service's line and, where its covers may be kept, one for a picture."""
    lines = [_result(web, vendor, vendor.label, lambda: vendor.probe(web))]
    fetch = vendor.cover_probe
    if fetch is not None:
        name = f"{vendor.label} covers"
        if vendor.key not in stored:
            lines.append(f"SKIP {name}: BOWERSHELF_STORE_COVERS does not name {vendor.key}")
        else:  # the picture must be one that would be kept
            lines.append(_result(web, vendor, name, lambda: process(fetch(web), FORMATS)))
    return lines


def main(
    env: Mapping[str, str],
    transport: httpx2.BaseTransport | None = None,
    sleep: Callable[[float], None] = time.sleep,
) -> int:
    # Without a handler, warnings would be printed among the results.
    logging.getLogger("bowershelf").addHandler(logging.NullHandler())
    try:
        settings = load_settings(env, Path("/config"))
    except ConfigError as error:
        print(f"Configuration error: {error}", file=sys.stderr)
        return 2
    web = Web(settings.lookup_keys, settings.contact_email, SystemClock(), sleep, transport)
    failed = False
    try:
        for vendor in load_registry(MODULES).vendors():
            for line in _lines(web, vendor, settings.store_covers):
                failed = failed or line.startswith("FAIL")
                print(line)
    finally:
        web.close()
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main(os.environ))
