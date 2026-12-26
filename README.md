# BowerShelf

A self-hosted catalogue for a household's collections: vinyl, CDs, video games, books, board games and Magic cards.
One container, with a web app that installs on a phone and works offline.

**Status:** 0.1.0, the foundation. It has an API only, with vinyl records and Magic cards entered by hand.
The web app arrives in the next version. See [BRIEF.md](BRIEF.md) for the plan.

## Start it

With `docker-compose.yml` from this repository in an empty folder:

```sh
docker compose up -d
docker logs bowershelf
```

The log holds a line `BowerShelf setup code: ...`. Use that code to create the first account
(see [docs/API.md](docs/API.md)). A restart before then makes a new code. The first account adds the others.

The data is in `./config`.

**Keep `/config` on a local disk.** SQLite in WAL mode can be corrupted on a network share or a FUSE mount.

## Settings

Set these in the environment, or copy `.env.example` to `.env` beside `docker-compose.yml`.

| Variable | Default | Meaning |
|---|---|---|
| `BOWERSHELF_PORT` | `8485` | Port the server listens on |
| `BOWERSHELF_PUID` | `1000` | User the server runs as (not 0) |
| `BOWERSHELF_PGID` | `1000` | Group the server runs as (not 0) |
| `BOWERSHELF_TZ` | `UTC` | Time zone of the container |
| `BOWERSHELF_CURRENCY` | `AUD` | Currency of a price given without one |
| `BOWERSHELF_TRUSTED_PROXIES` | none | Addresses or networks of your reverse proxies, comma-separated |

The other variables in `.env.example` are for later versions.

Behind a reverse proxy, set `BOWERSHELF_TRUSTED_PROXIES` to the proxy's address. Without it, everyone shares one
sign-in limit and the session cookie is not marked `Secure`.

## Documentation

- [API](docs/API.md)
- [Adding a category](docs/CATEGORIES.md)
- [Changelog](CHANGELOG.md)

MIT licensed.
