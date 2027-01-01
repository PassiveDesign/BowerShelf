# BowerShelf

A self-hosted catalogue for a household's collections: vinyl, CDs, books, video games, board games and MTG (Magic: The Gathering).
One container, with a web app that installs on a phone and works offline.

Sign in, browse, search and filter, add and edit, with photos, locations, wishlists and a bin. Look things up
or type them in, scan barcodes, import a Magic collection from Moxfield, and export everything. It backs itself
up every night.

**Home** has a tile for each type (Vinyl, CDs, Books, Video games, Board games, MTG), a search of all of them
and the combined wishlist. Inside a type, **Collection**, **Add** and **Wishlist** show that type only.

## What you need

- A machine that runs Docker (x86-64), with a folder on a local disk for its data.
- For phones: HTTPS in front of it, such as a reverse proxy.

## Start it

With `docker-compose.yml` from this repository in an empty folder:

<!-- check: compose -->
```sh
docker compose up -d
docker logs bowershelf
```

On Unraid, use the template in [unraid/bowershelf.xml](unraid/bowershelf.xml).

The data is in `./config`: the database, uploaded photos in `./config/photos`, fetched covers in
`./config/covers` and backups in `./config/backups`. Photos are resized on the server and stripped of location
data.

**Keep `/config` on a local disk.** SQLite in WAL mode can be corrupted on a network share or a FUSE mount.

## The first account

The log holds a line `BowerShelf setup code: ...`. Open `http://localhost:8485` and use that code to
create the first account. A restart before then makes a new code. The first account adds the others in
Settings.

## HTTPS and phones

Installing, offline use and the camera need HTTPS: see [docs/HTTPS.md](docs/HTTPS.md).

**Install.** Over HTTPS, open BowerShelf, then choose **Add to Home screen** in the browser's menu. The
first time, wait for **Up to date**: that is when the phone holds its copy of the collection.

**Scan.** Scanning works in any current browser over HTTPS. Where the browser has no barcode reader of its
own, as in Firefox, the first sync also downloads one from BowerShelf (about 1 MB, about 430 KB
compressed), and **Up to date** waits for it.

**Offline you can** (also when the connection goes while the app is open) browse and search with cover pictures, scan or type a barcode to see whether you own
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
| `BOWERSHELF_IGDB_CLIENT_ID` | none | The client ID of your Twitch application, for video games |
| `BOWERSHELF_IGDB_CLIENT_SECRET` | none | The secret of the same application |
| `BOWERSHELF_BGG_TOKEN` | none | Your BoardGameGeek token, for board games |
| `BOWERSHELF_STEAM_API_KEY` | none | Your Steam Web API key, for **Import from Steam** |
| `BOWERSHELF_CONTACT_EMAIL` | none | Told to Open Library, MusicBrainz and the Cover Art Archive, which ask for a contact |
| `BOWERSHELF_STORE_COVERS` | none | `openlibrary`, `bgg` or both, comma-separated: keep their covers. Without `bgg`, no BoardGameGeek picture is loaded at all. See [Saved covers](#saved-covers) |

Behind a reverse proxy, set `BOWERSHELF_TRUSTED_PROXIES` to the proxy's address. Without it, everyone shares one
sign-in limit and the session cookie is not marked `Secure`.

## Backups

BowerShelf backs itself up every night, and before an upgrade changes the database, into `/config/backups`.
That is the same disk as your data, so copy them somewhere else as well. How to do that, and how to restore,
is in [docs/BACKUP.md](docs/BACKUP.md).

## Export

Under **Settings**, download everything as one file (JSON and photos), or one type as CSV for a
spreadsheet. An export holds no passwords. A CSV cell that a spreadsheet would run as a formula gets a `'` in
front: to read it back, drop one `'` from a cell that starts with `'` and then, after any further `'` or
spaces, `=`, `+`, `-`, `@`, their full-width forms, a tab or a line break. No form of CSV is safe in every
program, so treat a file of somebody else's text with care.

## Plays, ratings and statuses

- **Played** (books: **Finished reading**) on a title's page records today for you, with Undo. **Another day or people**
  sets the date and who took part. It works with no connection and uploads later. The page says when it was last
  played, how often and by whom; either of you can correct or delete a play.
- **My rating:** half a star to five stars, on every type. Both of you see both.
- **My status** for video games: Backlog, Active, Shelved, Finished or Abandoned. Nothing has one until you set it.
  **Go through them**, above the Video games collection, shows the games without one, one at a time.
- Collections can be sorted by last played and by my rating, and filtered by rating and status.

Ratings, statuses and changes to a play need a connection.

## App keys

Another program, such as a score keeper, can be given a key of its own in **Settings → App keys**, in place of
anybody's password.

- **Make one:** **New key**, give it the program's name and choose what it may do. The key is shown once, with
  **Copy**; only a fingerprint of it is kept.
- **What it can see:** board games that are or were owned (name, year, players, time, BoardGameGeek number and a
  stored cover), the names of the people here and the plays of board games. It can record plays, and change or
  delete only those it recorded. A play from it says **From the app** and the key's name.
- **What it cannot:** prices, notes, wishlists, who is on a wish, photos, backups, export, settings, accounts or
  keys.
- **Revoke** it in the same place. It stops working at once and its plays stay. A key does not expire by itself.
  Each of you can revoke your own, and the first account any.

Restoring a backup removes every app key. [docs/API.md](docs/API.md#from-another-program) says how a program
uses one.

## Pick one for me

Each type but MTG has **Pick one for me** beside its filters. It shows one of your titles at random, with
where each copy is, and can be narrowed by what the type offers, by owner, location and search. Board games
narrow by number of players and time available; expansions are never picked, and games that do not say are
counted and skipped. Nothing comes up twice until everything that matches has been shown. That is remembered
on the device only, for each account and type, and forgotten on signing out. It works offline.

**Favour what was not played lately** is on to begin with: the longer ago something was played, the likelier it comes
up, never played counting as longest ago. It is chance, not a fixed order, and nothing comes up twice in a round either
way. The switch is remembered on the device.

## Lookups and covers

Looking something up only offers candidates: you choose, and nothing you typed is replaced without
being shown first. Adding by hand always works.

- **Records and CDs:** Discogs. Make a personal access token under Settings, Developers, on discogs.com
  (<https://www.discogs.com/settings/developers>) and set `BOWERSHELF_DISCOGS_TOKEN`.
- **Books:** Open Library. No key.
- **Video games:** IGDB, for non-commercial use. With a Twitch account that has two-factor sign-in,
  register an application at <https://dev.twitch.tv/console/apps/create>: redirect `localhost`, type
  Confidential. Copy the client ID, make a secret, and set both IGDB variables.
- **Board games:** BoardGameGeek. Register at <https://boardgamegeek.com/using_the_xml_api>. Approval may
  take a week or more. Then copy the token into `BOWERSHELF_BGG_TOKEN`.
- **Shop titles:** UPCitemdb, to name a game from its barcode. No key, 100 a day. A scanned game then shows
  its matches without another tap, for video games or board games as the shop's category says, or both.
- **Cards:** Scryfall. No key.
- **Covers:** from the Cover Art Archive (found through MusicBrainz) and from Scryfall, fetched in the
  background. When the Cover Art Archive has nothing for your pressing, the album's cover is used, and the
  title's page says "Album cover: your pressing may look different". Books and board games get stored covers
  only if you switch them on: see [Saved covers](#saved-covers). Pictures from Discogs, IGDB and shop lists are
  never stored; one may be shown while you are online. Titles you already have are looked through once after an
  upgrade or a new switch, slowly and in the background: a large collection takes hours. While a service
  cannot be reached its covers go on waiting, and are tried again by themselves at least every six hours.

To check that the server can reach each service, once it is deployed:

```sh
docker exec bowershelf python /app/scripts/live_check.py
```

It prints one `PASS`, `FAIL` or `SKIP` line for each and no key.

Data provided by Discogs. This application uses Discogs’ API but is not affiliated with, sponsored or
endorsed by Discogs. ‘Discogs’ is a trademark of Zink Media, LLC. Card data and images from Scryfall.
Book data and covers from Open Library. Game data from IGDB.com and BoardGameGeek (Powered by BGG).

## Saved covers

Off unless you switch it on. `BOWERSHELF_STORE_COVERS=openlibrary,bgg` keeps covers of books and board games
on your server, so that they show in lists and offline.

**Open Library** asks that its cover service is not crawled or used for bulk download, and likes a link back.
It does not say whether a copy may be kept.

**BoardGameGeek** allows non-commercial use of its data with credit and without changes. Its terms do not
mention keeping pictures, and the licence of a picture belongs to whoever uploaded it.

Switching either on is your decision.

Without `bgg`, no BoardGameGeek picture is loaded at all, in searches or on a game's page: BoardGameGeek asks
that its pictures are not linked to directly. The credit and the link stay. Without `openlibrary`, a book's cover
is still shown while you are online.

One cover can be removed on the title's page. Switching a service off stops new fetches and keeps what is
stored. To remove all of its covers, take its word out of the variable, then run this (`bgg` or
`openlibrary`):

```sh
docker stop bowershelf && docker run --rm --volumes-from bowershelf "$(docker inspect -f '{{.Image}}' bowershelf)" remove-covers bgg && docker start bowershelf
```

Backups made earlier still hold them until 14 newer ones exist.

## Importing from Moxfield

Export your collection from Moxfield as CSV, then open **MTG**, then **Add**, **Import from Moxfield CSV instead**. Choose the file, its owner, a
location and the currency the prices are in (the file does not say). You see a preview before anything
is written. Importing the same file again adds nothing, and an import never deletes. Each owner's
imports are remembered separately. Before a large import, choose **Back up now** under
Settings.

## Importing from BoardGameGeek

This needs the BoardGameGeek token above, registered by your own household, for non-commercial use.

On BoardGameGeek, mark the games you have as **owned**. In BowerShelf open **Board games**, then **Add**,
**Import from BoardGameGeek instead**, type your username, choose the owner and a location, look at the preview and confirm.

- **What comes in:** games and expansions marked as owned. Not the wishlist, previously owned, for trade,
  ratings, plays or **comments**.
- A version you chose there goes into **Edition** only on a title the import creates, and only if
  BoardGameGeek's reply is clear.
- Games are matched by their BoardGameGeek ID, never by name. A game you typed without one is pointed out by
  name and left unticked, but not joined. A game you already have is shown as "you have 1" and left unticked.
- It takes a while: BoardGameGeek prepares a collection when asked, and allows one request every 5 seconds.
  200 games take about a minute or more. You can leave the page and come back.
- An import never deletes. Games that are gone from BoardGameGeek are listed. The same import again adds
  nothing.
- Your username is sent only to BoardGameGeek. It is not stored or logged. If BowerShelf restarts before the
  collection has arrived, start again.
- At most 2,000 entries.

## Importing from Steam

Get a key at <https://steamcommunity.com/dev/apikey> (it asks for a domain name) and set it as
`BOWERSHELF_STEAM_API_KEY`. It is personal and confidential, and one key serves everybody on your server. Then
open **Video games**, **Add**, **Import from Steam instead**, and give your Steam id, profile address or custom
name. Your game details must be public while the import runs. Never enter a Steam password.

- **What comes in:** the PC games you own, played free ones included, as your own digital copies, with hours
  played and last played. A game that is here already, boxed, gets a digital copy beside it.
- **What is stored:** the games, hours, dates and Steam's numbers, on your server only. Not your account.
- A game never played gets the status Backlog, unless you set one before. The rest wait on the quick screen.
- Importing again adds new games and refreshes hours. It never deletes and never overwrites what you changed.
- Digital copies from other shops (GOG, Epic, Xbox, PlayStation, Nintendo, another) are chosen by hand, under
  **Digital from** on a copy.

More in [docs/STEAM.md](docs/STEAM.md). BowerShelf is not affiliated with, or endorsed by, Valve.

## Upgrading

See [docs/UPGRADE.md](docs/UPGRADE.md). BowerShelf makes a backup before it changes the database.

## Documentation

- [HTTPS](docs/HTTPS.md)
- [Backup and restore](docs/BACKUP.md)
- [Upgrading](docs/UPGRADE.md)
- [Steam: what is fetched and kept](docs/STEAM.md)
- [API](docs/API.md)
- [Adding a type](docs/CATEGORIES.md)
- [Changelog](CHANGELOG.md)

## Licences

BowerShelf is MIT licensed. This software is based in part on the work of the Independent JPEG Group.
This software is based in part on the work of the FreeType Team (https://www.freetype.org).

The notices for what it includes are in [third-party.txt](web/public/third-party.txt).
