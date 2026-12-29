# BRIEF BOWERSHELF · Self-hosted catalogue for a household's collections

**KIND:** BUILD
**STATUS:** Approved by the owner on 2026-12-26 ("Go public.").
**REQ (owner, verbatim):** "A collection cataloging app. It will cover a range of collectibles. Including vinyl record,
video games, books, board games, cds, trading cards (mtg) etc. Different categories will have different attributes, so we
should build it modularily. I want an android app that can sync to a docker container. The container will also have a web UI."
**REQ (owner, follow-up):** "Is it worth just making a installable web page at first and then work on a full phone app
after 1.0?" The answer was yes. This brief covers 1.0 only: the server and an installable web app. There is no Android app in it.

## Role and mission

Build BowerShelf: one container that holds everything two people in one house own and want, with a web app they install on
their phones. Think "a Discogs collection page, crossed with a home inventory, for every shelf in the house".

It must answer two questions quickly, including in a shop with no signal: "do we already own this?" and "is it on a wishlist?"

A native Android app may follow 1.0. It will use the same API, so the web app gets no private routes.

## For the orchestrator: how to route this

This is a program of six units, BS-1 to BS-6. Each unit is one normal chain (research → planner [gate 1] → coder [gate 2] →
close-out) in workspace `/mnt/code/bowershelf`. Titles read `RESEARCH · BS-n · …`, `PLAN · BS-n · …`, `BUILD · BS-n · …` and
`CLOSE-OUT · BS-n · …`.

1. From this brief card, create the four BS-1 cards only.
2. When a close-out's verdict is DONE, first create the next unit's four cards, with its research card parented on that close-out,
   then complete the close-out. If the verdict is BLOCKED, create nothing.
3. **Owner checkpoint: never create BS-5 from the BS-4 close-out.** Finish with "waiting for the owner to try v0.4.0". The owner
   must use it on a phone and say to continue, because four more categories are about to be built on that structure.
   Lifted by the owner on 2026-12-28, after trying v0.4.1.
4. Every card body names its unit, tells the seat to read `/mnt/code/bowershelf/BRIEF.md` in full, and quotes that unit's acceptance
   block unchanged. Close-out cards also give the ID of this brief card, so you can read it again with `kanban_show`.
5. Each unit writes its plan to `plan-bs-n.md` and its research to `research/bs-n.md`. Both stay untracked.
6. **What needs the owner.** This is a new project, so the planner decides libraries, API names, tables, file layout and migrations
   wherever this brief is silent, and records why. Dependencies need no approval if their licence is permissive (MIT,
   MIT-0, MIT-CMU, BSD, Apache, ISC, PSF, IJG, FTL, zlib and similar), MPL (unmodified) or, for fonts, OFL. The same goes for
   libraries bundled inside them. Ship the notices they require. GPL, LGPL, AGPL, other copyleft, non-commercial or paid
   licences still need the owner. Ask only to change a decision above, scope or acceptance, to add a paid service or
   account, or to use any other licence.
7. **Who pushes.** The coder pushes branch `bs-n` and gets CI green there before asking for review. When code-review is satisfied,
   it fast-forwards `main`, pushes the version tag, confirms CI on `main` and the published image, and then approves with the
   digest. The orchestrator has no terminal and pushes nothing.
8. Owner questions go in the close-out with a recommended answer. A question that stops the work blocks the card.

The public repo `PassiveDesign/BowerShelf` already exists, holding this brief, the licence and stubs. The owner authorises pushing
branches, `main` and version tags to it, and publishing its container image. Nothing else outside the workspace is authorised.

`LOCAL-ENV.md` in the workspace holds the owner's addresses, ports and data facts. It is never committed.

## Decisions already made (do not reopen)

| # | Decision |
|---|---|
| 1 | Built from scratch. DVinyl (MIT) may be read for ideas. Shelf and Your-Loot are AGPL-3.0: do not copy their code |
| 2 | Two people, two logins, one shared collection. Every copy is marked as one person's or shared. Wishlists are personal and visible to both |
| 3 | Offline: browse everything and add new things. Changing or deleting something that exists needs the server |
| 4 | A title's details are stored once. Each copy has its own condition, owner, location, price, date, photos and notes. Identical cards are one stack with a quantity |
| 5 | Categories are code modules, not user-defined. Each has its own fields, screens and lookups |
| 6 | All six categories ship in 1.0. Vinyl and MTG are built first to prove the structure |
| 7 | Name: BowerShelf |

## Verified facts (2026-12-26)

"Probed" means called live today. "Docs" means read in the vendor's documentation only, because it needs a key we did not
have: research must confirm those field names, and the live check happens after deployment.

| Source | Facts |
|---|---|
| Scryfall (probed) | No key. `GET /cards/{set}/{number}` and `POST /cards/collection` with `{"set","collector_number"}` identifiers. I sent 75 per request. The reply has `data` and `not_found`. Fields: `id`, `oracle_id`, `name`, `set`, `set_name`, `collector_number`, `lang`, `rarity`, `finishes`, `mana_cost`, `cmc`, `type_line`, `colors`, `color_identity`, `layout`, `image_uris` |
| Scryfall images (probed) | Two-sided cards have no top-level `image_uris`; use `card_faces[].image_uris`. In a 25-card sample `small` averaged 15 KB and `normal` 113 KB |
| Scryfall rules (docs) | Must send `User-Agent` and `Accept`. `/cards/search`, `/cards/named` and `/cards/collection` allow 2 requests a second, most others 10. A 429 locks you out for 30 seconds. Do not crop, recolour, stretch or watermark card images, or cover the artist or copyright line |
| Discogs access (probed) | Release and search calls both return 401 without a token |
| Discogs (docs) | 60 requests a minute with a token. A unique `User-Agent` is required. `GET /database/search` and `GET /releases/{id}`. Image URLs are signed and must not be altered |
| Discogs terms (docs) | Titles, formats, track lists, labels and barcodes are CC0. **Images and prices are restricted.** The terms also say content more than six hours old may not be displayed or stored longer than needed. Each page using the data must show "Data provided by Discogs." with a link to the release, and the app must show their non-affiliation notice |
| Cover Art Archive (docs) | `https://coverartarchive.org/release/{mbid}/front-500`, 404 when there is none. It needs a MusicBrainz release ID. MusicBrainz answered 503 "busy" to most calls today, so retry gently. How many of the owner's records it covers is not measured |
| Open Library (probed) | No key. `GET /api/books?bibkeys=ISBN:…&format=json&jscmd=data`, `GET /isbn/{isbn}.json`, `GET /search.json`. **One ISBN can give two editions**: for 9780261103573 the first two calls returned different editions, years and page counts. A made-up ISBN returned a real-looking wrong book, so check digits must be validated and a person must confirm |
| Open Library covers | Probed: `https://covers.openlibrary.org/b/isbn/{isbn}-M.jpg?default=false` returns 404 when missing. Docs: lookups by ISBN are limited to 100 per 5 minutes, lookups by cover ID are not |
| Open Library rules (docs) | 1 request a second, or 3 with an app name and contact email in `User-Agent`. Found for BS-5: storing covers is not clearly allowed, so they are shown live; since v1.2.0 an operator may choose to store them |
| IGDB (docs) | Free Twitch app, non-commercial. `POST https://api.igdb.com/v4/games` with `Client-ID` and a bearer token from Twitch. 4 requests a second. Useful fields: `name`, `platforms`, `first_release_date`, `genres`, `involved_companies` (with `developer` and `publisher` flags), `cover` (`image_id`), `release_dates` (`platform`, `release_region`). No barcode field is documented on `games`. Found for BS-5: its FAQ invites storing data while Twitch's agreement speaks of 24 hours; game facts are kept, pictures never |
| BoardGameGeek (docs) | A registered token is required (probed: 401 without one). Use `boardgamegeek.com`, never `www`. `GET /xmlapi2/search?query=&type=boardgame`, `GET /xmlapi2/thing?id=&versions=1`, at most 20 ids. Wait 5 seconds between calls. Credit BGG by name, use the "Powered by BGG" logo linked to the site, and do not alter their data. **There is no barcode lookup** |
| UPCitemdb (probed) | No key, 100 lookups a day. Coverage is patchy: a PlayStation 5 game barcode returned nothing. Titles are shop listings: Ticket to Ride came back as "Buy Ticket to Ride and Get Ticket to Ride London for FREE Board Games". Found for BS-5: the free path is `GET https://api.upcitemdb.com/prod/trial/lookup?upc=`, 100 a day and 6 a minute; its terms do not address storing, so no reply or title of its is written to disk |
| Browser (docs) | Offline pages and camera scanning work only over HTTPS or `localhost`. `BarcodeDetector` works in Chrome on Android (83 and later) but not on desktop Windows or Linux. Browser storage can be cleared under pressure unless `navigator.storage.persist()` is granted |
| Moxfield export (probed) | CSV columns: `Count`, `Tradelist Count`, `Name`, `Edition`, `Condition`, `Language`, `Foil`, `Tags`, `Last Modified`, `Collector Number`, `Alter`, `Proxy`, `Purchase Price`. `Edition` is the Scryfall set code. `Foil` is empty, `foil` or `etched`. Collector numbers can hold letters and symbols (`7d`, `149★`). The same card, finish and condition can appear twice with different prices |
| Build host | 2 CPUs and 3 GB RAM, Python 3.13, Node 20.19. No Docker and no browser. Container and browser tests run in GitHub Actions |

## Hard problems, and the required answer

1. **The category contract.** Adding a category must mean adding one server folder and one web folder, plus one line in each
   registry. The contract covers title fields, copy fields, validation, whether stacks are allowed, lookups, barcode handling,
   filters and sort keys, list and detail views, and the add form. A test adds a dummy category and proves no core file changed.
2. **A client older than the server.** A category or field the client does not know must still show title, cover, copies and
   owner, and must never be dropped or overwritten.
3. **Lookups suggest, people confirm.** Several results for one barcode is normal, because pressings share barcodes. Show the
   candidates and let the person pick. Never auto-pick from more than one. Typed values are never overwritten by a refresh
   without showing the difference first.
4. **Adding offline.** New titles, copies and wishlist entries get IDs on the phone and go into a queue that survives closing
   the app. Sending the queue twice must not create duplicates. If a person at home added the same thing meanwhile, keep both
   and flag a possible duplicate. Never merge by itself.
5. **A scan with no signal.** Check the local copy first and say "you own this" at once. If it is unknown, save the barcode with
   an owner and optional note. After reconnecting, it appears in a "Needs details" list with the candidates.
6. **Barcodes.** Treat UPC-A and EAN-13 with a leading zero as the same code. Validate check digits. Many barcodes to one title
   and many titles to one barcode are both valid.
7. **Games and board games scan badly.** Their barcode gives a noisy shop title at best. Clean it, use it as the search text,
   and let the person choose. A confirmed barcode is remembered locally, so the next scan is instant. Say "not found, search by
   name" plainly instead of failing.
8. **Two edits at once.** Each record has a version. A save against an old version is refused and shows both values. Every
   change is written to a history of who, when, old value and new value, which the Android app will need later.
9. **A failed sync must never lose data.** An interrupted, failed or empty download keeps the previous local copy. The queue is
   deleted only after the server confirms each entry.
10. **Discogs images.** Do not store them. Store a cover from the Cover Art Archive, or the owner's own photo. When online and
    neither exists, the Discogs image may be shown live. Offline, show a tile with the title and artist.

## Functional scope

**Everywhere**
- Works from a 360 px phone to a desktop. Light and dark. Installable to the home screen.
- Search across titles, people, barcodes and notes, over all categories or one.
- Filters: category, owner, location, condition, wishlist, plus each category's own. Sorts: name, date added, year, price paid.
- Home: recent additions, counts by category, the "Needs details" list, and the last sync time.

**Titles and copies**
- Add by scan, by search, or by hand. Every category works by hand with no lookup configured.
- A title with no copies is allowed only when it is on a wishlist.
- Copy fields: owner (required; one person or shared), condition, location, price paid with currency, purchase date, where bought,
  notes, photos, quantity where stacks are allowed.
- Photos are resized on the server, have their location data removed, and can be set as the cover. Adding photos needs the server.
- Locations are a simple list the users manage. Moving many copies at once is supported.
- Delete asks first, goes to a bin for 30 days, and can be undone.

**Wishlist**
- Each entry belongs to one person: priority, target price, link, notes. "Got it" turns it into a copy.
- Both people see both lists, so a gift buyer can mark an entry "someone is on it". The list's owner is not shown that mark.

**Categories**

| Category | Title fields | Copy fields | Lookup |
|---|---|---|---|
| Vinyl | artists, label, catalogue no., country, release date, format text, discs, size, speed, colour, genres, styles, track list, Discogs ID | media and sleeve condition (Goldmine grades) | Discogs by barcode, text, or pasted release URL |
| CD | as vinyl without size, speed and colour | media and case condition | Discogs, same provider code as vinyl |
| Video game | platform, region, developer, publisher, release date, genres, IGDB ID | completeness (loose, boxed, complete, sealed), condition | IGDB by name; barcode helper |
| Book | authors, publisher, ISBN, format, pages, language, series and number, publish date | condition, signed | Open Library by ISBN or name |
| Board game | designers, publishers, players min/max, play time, minimum age, edition, expansion of, BGG ID | condition, complete, sleeved | BGG by name; barcode helper |
| MTG (Magic card) | name, set, collector no., rarity, mana cost, type, colours, card faces, Scryfall ID. One title is one printing | finish (nonfoil, foil, etched), language, condition. Stacks allowed | Scryfall by name, or set and number |

**MTG import**
- Upload a Moxfield CSV, see a preview, then confirm. Match on `Edition` and `Collector Number`, never on name alone.
- Each row becomes one stack. Rows that differ only by price stay separate. The importer asks for the owner and location once.
- Importing the same file again adds nothing. For a newer export, new rows are offered, changed counts are listed for approval, and
  missing rows are only reported. An import never deletes.
- Unmatched rows are listed with the reason and can be downloaded as CSV.

**Offline**
- After sign-in, the phone downloads all titles, copies, wishlists and small covers, with visible progress. Larger images are kept
  once viewed.
- Sync runs on open, on reconnect while open, after each change, and from a button. Do not promise background sync.
- Edit and delete controls stay visible offline but disabled, with "Needs a connection".
- The app must open offline even when the session has expired. Signing out warns if anything is waiting to upload.

**Admin**
- First run creates the first account from a one-time setup code printed in the container log. That person adds the second.
- Settings show which lookup services have keys and whether they work. Keys come from environment variables and are never displayed.
- Nightly backup of the database and photos into `/config/backups`, 14 kept, with a documented and tested restore.
- Export everything as JSON plus photos, and each category as CSV.

## Design and data

- **Server:** Python 3.12, FastAPI, SQLite in WAL mode, numbered SQL migrations. **Web:** TypeScript, React, Vite, IndexedDB. One
  image serves both. The planner may change a library with a stated reason, not the languages.
- **Tables:** users, sessions, titles, title_barcodes, copies, locations, wishlist_entries, photos, barcode_memory, changes (the sync
  feed), history, import_batches, lookup_cache.
- `titles.details` and `copies.details` are JSON, validated by the category module, with a schema version for later migration.
- IDs are UUIDs the client may create. Deletes leave a marker so other devices learn of them.
- **Sync API:** `GET /api/v1/sync?since=<cursor>` returns changes and deletions in pages. `POST /api/v1/sync/additions` takes queued
  additions, each with its own ID, and answers per entry. The API is documented with OpenAPI.
- Money is stored as whole cents plus a currency code. Default currency is `BOWERSHELF_CURRENCY`.
- Passwords use Argon2id. Session cookies are `HttpOnly` and `SameSite=Lax`, and `Secure` behind HTTPS. Sign-in is rate-limited.
  Requests that change data are protected against cross-site forgery.
- The server fetches only fixed vendor hosts. A user-supplied URL is parsed for an ID and never fetched.
- **Look:** Bedrock UI, vendored with `scripts/vendor.mjs --esm` into `web/src/kit`, following its `GUIDE.md`. Use the teal accent,
  which no other app uses. Phones get bottom tabs.

## Packaging

- One container, `bowershelf`, port 8485, volume `/config`. Runs as `BOWERSHELF_PUID`/`BOWERSHELF_PGID`, not root.
- `GET /api/health` returns the version. Docker health check included. SIGTERM finishes open requests.
- Environment: `BOWERSHELF_PORT`, `_PUID`, `_PGID`, `_TZ`, `_CURRENCY`, `_TRUSTED_PROXIES`, `_CONTACT_EMAIL`, `_DISCOGS_TOKEN`,
  `_IGDB_CLIENT_ID`, `_IGDB_CLIENT_SECRET`, `_BGG_TOKEN`. All lookup keys are optional.
- `docker-compose.yml`, `.env.example`, and an Unraid v2 template at `unraid/bowershelf.xml` with icon and web UI link.
- `docs/HTTPS.md` explains why HTTPS is required for phones and shows a generic reverse proxy setup.

## Units and acceptance

"CI green" in every unit means both commands below, run in `/mnt/code/bowershelf`:

```sh
git status --porcelain=v1        # expected: empty
gh run list --workflow ci.yml --commit "$(git rev-parse HEAD)" --json conclusion --jq '.[0].conclusion'   # expected: success
```

`ci.yml` runs `ruff check .`, `ruff format --check .`, `mypy --strict`, `pytest -q`, `tsc --noEmit`, the web unit tests, the
Playwright tests in Chromium against the built container, and the hygiene check.

### BS-1 · Foundation → v0.1.0
CI, container, database, accounts, sync feed, category contract, and the vinyl and Magic modules by hand entry (API only).

1. CI green. The container starts, passes its health check, and runs as the configured user.
2. Tests prove hard problems 1, 6 and 8, and that the sync feed returns every change and deletion exactly once across pages.
3. Tests prove another site cannot trigger a change, and that sign-in is rate-limited.
4. `git ls-files` shows no `.env` or `LOCAL-ENV.md`.

### BS-2 · Web app → v0.2.0
Sign-in, home, lists, search, filters, detail, add and edit, copies, photos, locations, wishlists, bin, settings.

1. CI green, with browser tests at 390 px and 1280 px for: add a record by hand, add a second copy with a different owner, edit, a
   refused stale edit, delete and undo, wishlist to copy, and the hidden "someone is on it" mark.
2. A browser test proves hard problem 2: an unknown category is shown and kept intact.
3. A list of 5,000 invented titles scrolls and filters without loading every row into the page.
4. CI uploads screenshots of home, a list, a detail page and the add form, in light and dark.

### BS-3 · Lookups and Magic import → v0.3.0
Discogs and Scryfall providers, covers, the lookup cache and rate limits, the Moxfield import.

1. CI green. Provider tests use invented fixtures in the documented shape and never touch the network.
2. Tests prove: several candidates are never auto-picked; 429 and 503 back off; a missing key disables only that lookup; no Discogs
   image is written to disk; a two-sided card gets its image.
3. Import tests prove: preview changes nothing, the same file twice adds nothing, rows differing only by price stay separate, `149★`
   and `7d` match, and unmatched rows are reported.
4. `scripts/live_check.py` calls each configured provider once and prints pass or fail with no secret. The deployer runs it.

### BS-4 · Offline and scanning → v0.4.0, then the owner checkpoint
Installable app, local store, offline additions, barcode scanning, "Needs details".

1. CI green, with browser tests that go offline and then: reload and browse with covers; add a record, a copy and a wishlist entry;
   close and reopen; reconnect; and find each exactly once on the server.
2. Tests prove hard problems 4, 5 and 9, including a sync cut off half-way and a queue sent twice.
3. Scanning is tested with a fake detector. Where the browser has no detector, the app offers typed entry. The close-out says
   plainly that a real camera was not tested.
4. The app opens offline with an expired session.

### BS-5 · CDs, books, video games, board games → v0.5.0
1. CI green. Each category has tests for its fields, hand entry, lookup, filters and unknown-key behaviour.
2. `git diff --stat v0.4.0..v0.5.0` shows no core change beyond the two registries, or the close-out explains each one.
3. Tests prove: a wrong ISBN check digit is refused; two editions for one ISBN are both offered; a noisy shop title is cleaned; a
   confirmed barcode is remembered; BGG calls are at least 5 seconds apart.
4. Attribution for Discogs, BGG, Scryfall, Open Library and IGDB is on the pages that use their data and on an About page.

### BS-6 · Hardening → v1.0.0
1. CI green. Upgrading a v0.4.0 database keeps every record. A backup restores into an empty container with matching counts.
2. No serious or critical findings from an automated accessibility check on the main pages. Everything works by keyboard.
3. With 5,000 titles, search answers within 300 ms on the CI runner, and a repeat sync with no changes sends no records.
4. README, API, backup and restore, HTTPS and upgrade docs. Changelog. Every shell block works when pasted on its own.
5. Tag `v1.0.0` pushed, image published, digest and size reported.

## Live verification (the owner and the default profile, not the team)

Deploy v0.4.0 and later v1.0.0, set up HTTPS, run `live_check.py`, import the real Moxfield file and compare the totals in
`LOCAL-ENV.md`. Install on both phones, scan real items, switch on airplane mode, browse and add, reconnect.

## Out of scope

- The Android app, iOS testing, tablets as a special layout.
- Editing or deleting offline. Adding photos offline.
- Market values and price history. Card recognition by camera. AI features.
- User-defined categories, plugins, public sharing, more than one household.
- Loans, decks, play logs, reading progress.
- Changing the owner's live server, proxy, DNS or network. Deploying.
- Handling real API keys. Seats never see them.

## Open decisions (defaults chosen; flag, don't stall)

1. Image visibility: the container image should be public like the repo. If GitHub makes it private, say so in the close-out; only the
   owner can change it.
2. Discogs text: stored, because the terms mark it CC0. The six-hour rule reads wider than that, so keep a "refresh from Discogs"
   action and link every record to its page.
3. Decoder: the browser's own reader where it has one, else the bundled `barcode-detector` (MIT, on ZXing-C++, Apache-2.0), since v0.4.1. Typing always works.
4. Currency: AUD through the environment variable.
5. Accounts: two, but nothing in the code limits it to two.

## Engineering rules

- The MIT `LICENSE` is already committed. No copied GPL or AGPL code. Pin dependencies, and pin Actions by commit.
- Bedrock UI's `package.json` says `UNLICENSED` but its `LICENSE` file is MIT and the owner's. Treat it as MIT and keep the font licences.
- Fixtures are invented (`Artist One`, `example.test`). No real collection data, addresses, names or keys in the repo, issues or logs.
- The hygiene check rejects private address ranges, home paths, key blocks and inline tokens. Also run the local grep in
  `LOCAL-ENV.md` before each push.
- One change per commit. Do not run Docker or a browser on the build host. Block with the exact error if `gh auth status` fails.

## Reporting back

Per unit: what changed, the acceptance commands with raw output, CI run URLs, test counts, tag, image digest, and anything not
verified. Never report phone or live-service behaviour as proven from CI.
