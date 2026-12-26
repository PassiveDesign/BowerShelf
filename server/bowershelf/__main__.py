"""Run the server: ``python -m bowershelf``."""

import argparse
import logging
import os
import sys
from pathlib import Path

import uvicorn

from bowershelf.app import create_app
from bowershelf.config import ConfigError, load_settings


def main() -> None:
    parser = argparse.ArgumentParser(prog="bowershelf")
    parser.add_argument("--config-dir", type=Path, default=Path("/config"))
    args = parser.parse_args()
    try:
        settings = load_settings(os.environ, args.config_dir)
    except ConfigError as error:
        print(f"Configuration error: {error}", file=sys.stderr)
        raise SystemExit(2) from None
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    # At INFO, the HTTP client logs every address it calls.
    for name in ("httpx2", "httpcore2"):
        logging.getLogger(name).setLevel(logging.WARNING)
    proxies = list(settings.trusted_proxies)
    uvicorn.run(
        create_app(settings),
        host="0.0.0.0",  # noqa: S104 - the container publishes this port
        port=settings.port,
        workers=1,
        timeout_graceful_shutdown=8,
        server_header=False,
        proxy_headers=bool(proxies),
        # Always explicit, so an inherited FORWARDED_ALLOW_IPS has no effect.
        forwarded_allow_ips=proxies if proxies else "",
    )


if __name__ == "__main__":
    main()
