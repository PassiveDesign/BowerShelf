# BowerShelf

A self-hosted catalogue for a household's collections: vinyl, CDs, video games, books, board games and Magic cards.
One container, with a web app that installs on a phone and works offline.

**Status:** 0.2.0, the web app. Sign in, browse, search and filter, add and edit by hand, photos,
locations, wishlists and a bin. Lookups and offline use arrive in later versions.
See [BRIEF.md](BRIEF.md) for the plan.

## Start it

With `docker-compose.yml` from this repository in an empty folder:

```sh
docker compose up -d
docker logs bowershelf
```

The log holds a line `BowerShelf setup code: ...`. Open `http://localhost:8485` and use that code to
create the first account. A restart before then makes a new code. The first account adds the others in
Settings.

The data is in `./config`: the database, and uploaded photos in `./config/photos`. Photos are resized
on the server and stripped of location data.

On Unraid, use the template in [unraid/bowershelf.xml](unraid/bowershelf.xml). Phones need HTTPS for
installing and, later, offline use: see [docs/HTTPS.md](docs/HTTPS.md).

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

- [HTTPS](docs/HTTPS.md)
- [API](docs/API.md)
- [Adding a category](docs/CATEGORIES.md)
- [Changelog](CHANGELOG.md)

## Licences

BowerShelf is MIT licensed. This software is based in part on the work of the Independent JPEG Group.
This software is based in part on the work of the FreeType Team (https://www.freetype.org).

The notices for what it includes are in [third-party.txt](web/public/third-party.txt).
