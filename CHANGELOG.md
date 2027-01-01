# Changelog

## 1.6.0

- **App keys:** another program can read your board games and the names of the people here, and record plays,
  with a key made in Settings. It reaches nothing else. See [docs/API.md](docs/API.md#from-another-program).
- **Plays say which app sent them**, on the title's page, in the sync feed and in the history.
- A play that waited on a phone is taken if the title was ever owned, also after the bin was emptied of its copy.
- Restoring a backup removes app keys: each program needs a new one.
- **Upgrading:** BowerShelf backs up first and adds to the database. 1.5.0 cannot open it afterwards: see
  [docs/UPGRADE.md](docs/UPGRADE.md).

## 1.5.0

- **Plays:** record that something was played or read, on a title's page or from the picker, offline too, with the
  day and who took part.
- **Ratings:** each person rates any title from half a star to five stars.
- **Video game statuses:** Backlog, Active, Shelved, Finished or Abandoned, for each person, with a quick screen to
  go through the games that have none.
- Sort by last played or by my rating; filter by rating and status. Lists show my rating and status.
- **Import from Steam** (with `BOWERSHELF_STEAM_API_KEY`): your own PC games as digital copies, with hours played and
  last played. Importing again refreshes them; nothing is deleted or overwritten. See [docs/STEAM.md](docs/STEAM.md).
- **Digital copies** from Steam and other shops, without completeness, condition or location.
- **The picker** can favour what was not played lately, and can be narrowed by status.
- Fixed: "Starting again" is said at the right pick after filters were narrowed and widened, and a list that empties
  while a title loads says that nothing matches.
- Fixed: thousands of waiting covers no longer hold up the start of the cover queue while a service is down.
- **Upgrading:** BowerShelf backs up first and adds tables to the database. 1.4.0 cannot open it afterwards: see
  [docs/UPGRADE.md](docs/UPGRADE.md).

## 1.4.0

- **Pick one for me:** each type but MTG can pick one of your titles at random, narrowed by genre, platform,
  author, players, time, owner, location and search. Nothing comes up twice on a device until everything that
  matches has been shown. It works offline, and what was shown stays on that device.
- **Board games** can be filtered by number of players and by time available.
- **BoardGameGeek pictures** are no longer loaded unless `BOWERSHELF_STORE_COVERS` includes `bgg`.
- **Covers outlast an outage:** a service that cannot be reached uses up no tries. Covers go on waiting and
  are asked for at least every six hours. What an earlier version gave up on is tried once more. Settings
  tells waiting, not found and could not be fetched apart, and names a service that cannot be reached.
- Fixed: Undo is now a few presses of Tab away after a delete and stays while you are on it, and every page
  has one heading and names the browser tab.
- **Upgrading:** nothing in the database's layout changes. 1.3.0 can open it afterwards.

## 1.3.0

- **Types first:** Home has a tile for each type. Inside a type, Collection, Add and Wishlist show that type
  only, and its name stays at the top. A collection shows its newest additions above the list.
- **Search on Home** covers every type, with the matches grouped by type.
- **Wishlists:** each type has its own, and Home links to one of all of them.
- **Scans** check every type for what you have. From inside a type, that type's services are asked first, and
  a match of another type says where it will go. A barcode nobody claims asks which type it is.
- **Imports** are under their type's Add page, no longer under More.
- Old addresses and bookmarks still lead to the right page.
- Fixed: the speed test that sometimes failed on a busy build machine.
- **Upgrading:** nothing in the database changes. 1.2.0 can open it afterwards.

## 1.2.0

- **Album covers for records and CDs:** when there is no picture of your pressing, the album's is used, and the
  title's page says that your pressing may look different. An exact cover found later replaces it.
- **Saved covers for books and board games**, from Open Library and BoardGameGeek, **off by default**: switch
  them on with `BOWERSHELF_STORE_COVERS`. Saved covers show in lists and offline.
- **Titles you already have** are looked through once, slowly and in the background.
- **Remove this cover** on a title's page takes away a wrong one, for good unless you ask again.
  `remove-covers` removes all of one service's.
- Settings says how many covers are waiting and how many were not found, and which are being saved.
- Fixed: an import preview's error stayed after it had come; an error from BoardGameGeek read as a game with no
  details; a new scan answer kept the old name-search lists.
- **Upgrading:** the database gains two tables. 1.1.0 cannot open it afterwards; a backup is taken first. See
  [docs/UPGRADE.md](docs/UPGRADE.md).

## 1.1.0

- **A scanned game shows its matches at once**, for video games or board games as the shop says, or both. You
  can change the words and search again. Nothing is ever chosen for you.
- **A barcode that is in no list** is said in plain words, with the name search right there.
- **Import a BoardGameGeek collection:** the games and expansions marked as owned, with progress shown, and
  you can leave the page. It needs a BoardGameGeek token.
- Fixed: "1 titles" and like plurals on Import; the uneven "Add a person" fields.
- **Upgrading:** the database gains two tables. 1.0.0 cannot open it afterwards; a backup is taken first. See
  [docs/UPGRADE.md](docs/UPGRADE.md).

## 1.0.0

- **Losing the connection while the app is open** is noticed at once. Scan then says that the code cannot be
  looked up and offers **Save for later** and **Add by hand**; Search says **Needs a connection**; nothing
  typed is lost, and what waits uploads by itself when the connection is back. Before, Scan and Search showed
  "Could not reach BowerShelf" as if something had broken.
- **Backups** every night and before an upgrade, checked, with the newest 14 kept. Settings shows them, with
  **Back up now**, and Home says when something is wrong.
- **Restore** with one command: see [docs/BACKUP.md](docs/BACKUP.md).
- **Export** everything as JSON and photos, or a category as CSV.
- Adding is much faster in a large collection.
- Every page and dialog works by keyboard and passes an automated accessibility check.
- Fixed: a title refused twice claimed to be saved; the "I own it" choices and the file inputs looked broken;
  a notice could move the page under a finger.
- A picture that went missing on the server stops backups, and so an upgrade, until it is dealt with: the
  message names the title.
- **Upgrading:** the database gains one table. 0.5.0 cannot open it afterwards; a backup is taken first. See
  [docs/UPGRADE.md](docs/UPGRADE.md).

## 0.5.0

Four new categories, and telling one pressing from another.

- Magic cards are shown as **MTG**. Nothing stored changes, and old links keep working.
- Discogs matches now show runout and matrix codes, the full date, country, who pressed, mastered or cut the
  record, the format and the notes. Type what is etched near the label to narrow the list. Nothing is ever
  chosen for you.
- A record or CD copy has a **Matrix / runout** field, filled by you and never from Discogs.
- New categories: **CDs** (Discogs), **Books** (Open Library), **Video games** (IGDB) and **Board games**
  (BoardGameGeek). Each works by hand with no key. Pictures from Open Library, IGDB, BoardGameGeek and shop
  lists are shown live and never stored.
- One scan asks each service at most once. An ISBN goes to Open Library only, any other code to Discogs, and
  to a shop list (UPCitemdb, 100 a day) only when Discogs finds nothing or you say it is a game. A barcode you
  have confirmed is remembered and asks nobody.
- The Unraid template gains the IGDB and BoardGameGeek settings.
- **Upgrading:** the database gains one table. 0.4.1 cannot open it afterwards, so copy `/config` first.

## 0.4.1

Scanning in every browser, and categories as tabs.

- Scanning works in browsers without a barcode reader of their own, such as Firefox. BowerShelf supplies
  the reader itself: nothing is fetched from anywhere else.
- That reader is stored for offline use during the first sync, and **Up to date** waits for it. It is about
  1 MB (about 430 KB compressed; BowerShelf does not compress it, a proxy may). Browsers with their own
  reader do not download it.
- Each scanning problem is named: no HTTPS, camera refused or missing, reader not loaded or stopped. Typing
  always works.
- Categories are tabs on Collection, in place of the Category filter.
- The content policy gains `script-src 'self' 'wasm-unsafe-eval'`, which lets the reader's WebAssembly run.
- Nothing changes in the database or the API.

## 0.4.0

Offline use and scanning.

- The web app installs on a phone and opens without the server, even after the session has ended.
- A copy of the collection on the phone: browse, search and filter offline, with cover pictures.
- Records, copies and wishlist entries can be added offline and are uploaded once, however often it takes.
- Barcode scanning with the browser's own reader, and typing where it has none.
- **Needs details:** saved barcodes to finish, and possible duplicates, which are flagged and never merged.
- API: `POST /api/v1/sync/additions`, `/api/v1/scans`, `/api/v1/duplicates`, `remaining` in the sync feed,
  `people` on categories, and two new feed types, `scan` and `duplicate`.
- The database is upgraded on start. Version 0.3.0 cannot open it afterwards.

## 0.3.0

Lookups and the Magic import.

- Look records up on Discogs (barcode, words or a release address) and cards on Scryfall. Candidates are
  offered and you choose; a refresh shows what would change first.
- Covers from the Cover Art Archive and Scryfall, stored in `/config/covers`. Discogs pictures are never
  stored.
- Import a Moxfield CSV, with a preview. It never deletes, and the same file twice adds nothing.
- `scripts/live_check.py` checks the lookup services from the deployed container.
- New settings: `BOWERSHELF_DISCOGS_TOKEN` and `BOWERSHELF_CONTACT_EMAIL`, both optional.
- **Changed:** `summary.cover` in the API is now `{type, id}` instead of a photo id, and the sync feed has
  a new `cover` type.
- The database is upgraded on start. Version 0.2.0 cannot open it afterwards.

## 0.2.0

The web app.

- Sign-in, home, collection with search and filters, title pages, adding and editing by hand.
- Copies with owners, locations and prices; photos; wishlists with a mark hidden from the list's owner.
- A bin with undo, kept 30 days. Moving many copies at once.
- Request bodies and every text field are limited; unusable text is refused.
- Unraid template and an HTTPS guide.
- Changed: `owner`, `location_id` and copy filters on `GET /api/v1/titles` must now be met by one and the
  same copy.
- Photos are saved without their colour profile, so wide-colour phone photos can look slightly different.

## 0.1.0

The foundation. API only.

- Container running as a chosen user, with a health check.
- Accounts with a one-time setup code, sessions, cross-site protection and a sign-in limit.
- Titles, copies and locations, with version checks and history.
- A paged sync feed.
- Categories as code modules: vinyl records and Magic cards, entered by hand.
