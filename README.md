# BowerShelf

A self-hosted catalogue for a household's collections: vinyl, CDs, video games, books, board games and Magic cards.
One container, with a web app that installs on a phone and works offline.

**Status:** 0.4.1. Sign in, browse, search and filter, add and edit, photos, locations, wishlists
and a bin; records looked up on Discogs, cards on Scryfall, covers, and a Moxfield import; an app that
installs on a phone, works offline for browsing and adding, and scans barcodes.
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

The data is in `./config`: the database, uploaded photos in `./config/photos` and fetched covers in
`./config/covers`. Photos are resized on the server and stripped of location data.

On Unraid, use the template in [unraid/bowershelf.xml](unraid/bowershelf.xml). Phones need HTTPS for
installing, offline use and the camera: see [docs/HTTPS.md](docs/HTTPS.md).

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
| `BOWERSHELF_DISCOGS_TOKEN` | none | Your Discogs token. Without it only the Discogs lookup is off |
| `BOWERSHELF_CONTACT_EMAIL` | none | Told to MusicBrainz and the Cover Art Archive, which ask for a contact |

The IGDB and BGG names in `.env.example` are for 0.5.0.

Behind a reverse proxy, set `BOWERSHELF_TRUSTED_PROXIES` to the proxy's address. Without it, everyone shares one
sign-in limit and the session cookie is not marked `Secure`.

## Lookups and covers

Looking something up only offers candidates: you choose, and nothing you typed is replaced without
being shown first. Adding by hand always works.

- **Records:** Discogs. Make a personal access token under Settings, Developers, on discogs.com
  (<https://www.discogs.com/settings/developers>) and set `BOWERSHELF_DISCOGS_TOKEN`.
- **Cards:** Scryfall. No key.
- **Covers:** from the Cover Art Archive (found through MusicBrainz) and from Scryfall, fetched in the
  background. Discogs pictures are never stored; one may be shown while you are online.

To check that the server can reach each service, once it is deployed:

```sh
docker exec bowershelf python /app/scripts/live_check.py
```

It prints one `PASS`, `FAIL` or `SKIP` line for each and no key.

Data provided by Discogs. This application uses Discogs’ API but is not affiliated with, sponsored or
endorsed by Discogs. ‘Discogs’ is a trademark of Zink Media, LLC. Card data and images from Scryfall.

## On your phone

**Install.** Over HTTPS, open BowerShelf, then choose **Add to Home screen** in the browser's menu. The
first time, wait for **Up to date**: that is when the phone holds its copy of the collection.

**Scan.** Scanning works in any current browser over HTTPS. Where the browser has no barcode reader of its
own, as in Firefox, the first sync also downloads one from BowerShelf (about 1 MB, about 430 KB
compressed), and **Up to date** waits for it.

**Offline you can** browse and search with cover pictures, scan or type a barcode to see whether you own
it, add records, copies and wishlist entries, and save a barcode for later.

**Offline you cannot** edit, delete, move, add photos or locations, look things up or import. Those
buttons stay where they are and say that they need a connection.

What you add offline is listed under **waiting to upload** and sent when the app is open and the server is
in reach. It is not sent in the background. **The browser may clear its storage, taking additions that have
not been uploaded with it, so upload soon.**

**Needs details** lists saved barcodes to finish, and records that may have been added twice. Nothing is
merged for you.

**Signing out** removes the copy of the collection from that phone. Additions not yet uploaded stay until
the same person signs in there again. A session that has ended does not remove the copy: the collection
can still be browsed on that phone. The copy is not encrypted, so lock the phone.

## Importing from Moxfield

Export your collection from Moxfield as CSV, then open **More, Import**. Choose the file, its owner, a
location and the currency the prices are in (the file does not say). You see a preview before anything
is written. Importing the same file again adds nothing, and an import never deletes. Each owner's
imports are remembered separately. Before a large import, stop the container and copy `/config`.

## Documentation

- [HTTPS](docs/HTTPS.md)
- [API](docs/API.md)
- [Adding a category](docs/CATEGORIES.md)
- [Changelog](CHANGELOG.md)

## Licences

BowerShelf is MIT licensed. This software is based in part on the work of the Independent JPEG Group.
This software is based in part on the work of the FreeType Team (https://www.freetype.org).

The notices for what it includes are in [third-party.txt](web/public/third-party.txt).
