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
from bowershelf.lookups.contract import Busy, NotFound, Refused, Vendor
from bowershelf.lookups.http import Web


def _result(web: Web, vendor: Vendor) -> str:
    if web.state(vendor) == "no_key":
        return f"SKIP {vendor.label}: {' and '.join(vendor.needs)} is not set"
    try:
        vendor.probe(web)
    except Busy:
        reason = "busy"
    except Refused:
        reason = "refused"
    except NotFound:
        reason = "not found"
    except Exception:  # the words of an error could hold anything
        reason = "failed"
    else:
        return f"PASS {vendor.label}"
    return f"FAIL {vendor.label}: {reason}"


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
            line = _result(web, vendor)
            failed = failed or line.startswith("FAIL")
            print(line)
    finally:
        web.close()
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main(os.environ))
