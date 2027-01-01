# API, version 1.6.0

JSON over HTTP under `/api/v1`. The OpenAPI description is at `/api/openapi.json`.
`GET /api/health` needs no sign-in and returns `{"status": "ok", "version": "1.6.0"}`.

## Accounts and sessions

| Request | Body | Result |
|---|---|---|
| `GET /api/v1/setup` | | `{"needed": true}` while there is no account |
| `POST /api/v1/setup` | `code`, `username`, `display_name`, `password` | 201, creates the first account and signs in |
| `POST /api/v1/session` | `username`, `password` | 200, signs in |
| `GET /api/v1/session` | | `{user, csrf_token}` |
| `DELETE /api/v1/session` | | 204, signs out |
| `GET /api/v1/users` | | The people here |
| `POST /api/v1/users` | `username`, `display_name`, `password` | 201, first account only |

A username is 1 to 32 of `A-Z a-z 0-9 _ . -`; case does not matter. A password is 15 to 128 characters.
The session is in the `bowershelf_session` cookie. It ends after 30 idle days, or 180 days in all. Another program
does not sign in: see [From another program](#from-another-program).

Sign-in allows 10 attempts per username and 30 per address in 15 minutes, and setup 10 in all.
Past that the answer is 429 `too_many_attempts` with `Retry-After` in seconds.

## The `X-BowerShelf-CSRF` header

Every request other than `GET`, `HEAD` and `OPTIONS` must send this header, except one that carries an app key.

- When signed in, its value is the `csrf_token` from setup, sign-in or `GET /api/v1/session`.
- For sign-in and setup, any non-empty value will do.

A request from another site (by `Sec-Fetch-Site` or `Origin`) is refused with 403 `cross_site_blocked`.
Bodies must be sent as `Content-Type: application/json`, except a photo (see Photos).

## Limits on what is sent

- A request body is at most 1 MiB, or 413 `too_large`. A photo has its own limit of 25 MiB.
- A lone UTF-16 surrogate in any key or value, or a number that is not finite, is 422 `bad_text`.
  `NaN`, `Infinity`, nesting more than 100 deep and JSON that cannot be read are 422 `bad_json`.
- Text is limited: names and `bought_from` 500 characters, notes 10,000, a link 2,000, a barcode 64,
  a category key 64, and at most 20 `filter` values of 600. Text inside `details` is at most 500, and
  lists at most 100 entries (track list 500, card faces 10).
- Lookup search text and `ref` are 1 to 300 characters. An import file has at most 10,000 rows and, like
  any body, must fit in 1 MiB.

## Errors

```json
{"detail": {"code": "not_found", "message": "There is no such record"}}
```

The web app's own `no_answer` is not a code of the server: it means that no reply came in time.

`invalid_details` and `invalid_changes` add `errors`, a list of `{field, message}`. A request whose shape is wrong
(a missing field, a wrong type) is answered 422 with a list in `detail` instead.

## Titles, copies and locations

| Request | Notes |
|---|---|
| `POST /api/v1/titles` | `id?`, `category`, `name`, `year?`, `barcodes?`, `details`, `copies`, `wishlist?` |
| `GET /api/v1/titles` | `q`, `category`, `barcode`, `owner`, `location_id`, `owned`, `wishlist` (`any` or a user id), `filter=key:value` (repeatable), `sort`, `order`, `limit` (50, at most 200), `offset`; returns `{items, total}` |
| `GET /api/v1/titles/{id}` | The title with its `cover`, `copies`, `photos` and `wishlist` |
| `GET /api/v1/search?q=` | `{groups: [{category, total, items}]}`: owned titles that match, at most 5 `items` in each group, `total` of them all. Empty `q`: no groups |
| `GET /api/v1/recent?category=` | `{items}`: at most 8 of that category, the newest copy first. An unknown key gives none |
| `POST /api/v1/copies` | A copy with `title_id` |
| `GET /api/v1/copies?location_id=<id>\|none` | `{items, total}`, each copy with `title: {id, name, category}`; `limit` (50, at most 500), `offset` |
| `POST /api/v1/copies/move` | `{copies: [{id, version}], location_id}`, 1 to 500, all or nothing; 409 `stale_copies` with `ids` |
| `GET`, `POST /api/v1/locations` | List and create (`name`) |
| `GET /api/v1/locations/counts` | `{<id>: quantity, "none": quantity}` |
| `PATCH /api/v1/{titles,copies,locations}/{id}` | `{"version": n, "changes": {...}}` |
| `DELETE /api/v1/{titles,copies,locations}/{id}?version=n` | 204 |
| `GET /api/v1/history/{user,location,title,copy,play}/{id}` | Newest first: `at`, `user_id`, `action`, `version`, `fields`, `app`. For a write by an app, `app` is its name and `user_id` who made its key; otherwise `app` is `null` |
| `GET /api/v1/categories` | Each category's fields (JSON Schema), filters, sorts, views and `people` (the title details that name creators). A filter has `match` (`equals`, `spans` or `at_most`) and `upper`; `pick` is `{filters, leaves_out}` or `null`; a lookup has `pictures`, false when its service's pictures are off |
| `GET /api/v1/categories/{key}/values/{filter}` | `[{value, count}]` in use, most used first, at most 200 |
| `GET /api/v1/home` | `{recent, counts, wanted}` |
| `GET /api/v1/settings` | `{version, currency, photo_max_bytes}` |

- A client may choose an `id` (a UUID). A used one is refused with 409 `id_exists`.
- A new title needs a copy or a `wishlist` entry (422 `copy_or_wishlist_required`).
- A copy needs an `owner`: a user id, or `"shared"`. It may have `location_id`, `quantity`, `price_cents`,
  `currency`, `purchase_date`, `bought_from`, `notes` and the category's `details`.
- Money is whole cents. A price without a currency takes `BOWERSHELF_CURRENCY`.
- Barcodes are checked, and a 12-digit UPC-A is stored as its 13-digit form. Either form finds it.
- `q` ignores accents and case, and every word must be found in the name, creators, barcodes or notes.
  Something shaped like a barcode (8 to 13 digits) is one term.
- `owner`, `location_id` and copy filters must all be met by one and the same copy.
- Each listed title has `summary`: `copies`, `quantity`, `owners`, `location_ids`, `lowest_price`,
  `wanted_by` and `cover`.
- `cover` is `{"type": "photo" | "cover", "id": "..."}` or `null`: the chosen photo, else the stored vendor
  cover, else the oldest photo. A `cover` of type `cover` also has `source` (the service it came from) and
  `album` (`true` when it is the album's picture, not this pressing's). **Changed in 0.3.0:** it was a photo id.
- Sorts are `name`, `created_at`, `year`, `price` (the cheapest copy; no currency conversion) and, with
  `category`, that category's own. Category filters need `category`.
  A `category` the server no longer knows is listed if a title has it; else it is `422 unknown_category`.
- `category` and `title_id` cannot change. Inside `details`, a key left out stays as it is and `null` clears it.
- `PATCH` on a title accepts `cover_photo_id`, a photo of one of its copies (422 `unknown_photo`), or `null`.
- A title always has a copy or a wishlist entry: the last copy cannot be deleted alone when there is no
  entry (409 `last_copy`). A location that holds copies cannot be deleted (409 `location_in_use`).

Board games have the filters `players` (within the fewest and the most) and `time` (no longer than asked). Each
takes a whole number, or 422 `bad_filter`; a game that does not say is not matched.

## Plays

A play says that a title was played or read through: a day, the people who took part, and the title. Vinyl, CDs,
books, board games and video games have them; MTG and unknown types do not (`plays` in
`GET /api/v1/categories` says which). It is a shared record: either person can correct or delete it.

| Request | Notes |
|---|---|
| `GET /api/v1/plays?title_id=` | `{items, total}`, the newest first; of all titles without `title_id`. `limit` (50, at most 200), `offset` |
| `POST /api/v1/plays` | `id?`, `title_id`, `played_on?`, `user_ids?`. 201 |
| `PATCH /api/v1/plays/{id}` | `{version, changes}`: `played_on`, `user_ids` |
| `DELETE /api/v1/plays/{id}?version=n` | 204, to the bin, with `X-BowerShelf-Deletion-Id` |

A play also has `app`: the name of the app that recorded it, or `null`.

- `played_on` is `YYYY-MM-DD`, without a time, from 1900 on. Left out, it is today in `BOWERSHELF_TZ`. A date later
  than today in the time zone furthest ahead (UTC+14) is 422 `future_date`; another bad date is 422 `bad_date`.
- `user_ids` left out means the person signed in. An empty list is 422 `nobody`, a stranger 422 `unknown_person`.
- Only something owned can be played: a title that is only wanted is 409 `not_owned`. A type without plays is
  422 `no_plays`.

## From another program

Another program, such as a score keeper, uses an **app key**, not anybody's password. Make one in **Settings →
App keys**. It is shown once, begins with `bowershelf_` and does not expire by itself; revoking it stops it at once.
Send it with every request:

```
Authorization: Bearer <the key>
```

Such a request needs no `X-BowerShelf-CSRF` header, and any cookie sent with it is ignored. There is no CORS: a
program has to ask from its own server, not from a page in a browser. Over plain `http://` the key can be read on
the network, as a password can; use [HTTPS](HTTPS.md) anywhere but at home. A proxy in front of BowerShelf must not
add an `Authorization: Bearer` header of its own to browsers' requests.

A key has one or both of two permissions, and reaches these routes and nothing else:

| Request | Permission | Notes |
|---|---|---|
| `GET /api/v1/app/games` | `read` | `since`, `limit` (200, at most 500). `{items, deleted, next, has_more}` |
| `GET /api/v1/app/people` | `read` | The same shape; `items` are `{id, display_name}` |
| `GET /api/v1/app/covers/{cover_id}` | `read` | The small picture, `image/jpeg` |
| `GET /api/v1/app/plays` | `record` | `title_id`, `limit` (50, at most 200), `offset`. `{items, total}`, everybody's, the newest first |
| `POST /api/v1/app/plays` | `record` | `id`, `title_id`, `user_ids`, `played_on?` |
| `POST /api/v1/app/plays/batch` | `record` | `{plays: [...]}`, 1 to 100 of the same |
| `PATCH /api/v1/app/plays/{id}` | `record` | `{version, changes}`: `played_on`, `user_ids`. Only a play this key recorded |
| `DELETE /api/v1/app/plays/{id}?version=n` | `record` | 204, to the bin. Only a play this key recorded |

### Games and people

- A game is `{id, name, year, version, bgg_id, expansion_of, min_players, max_players, play_time, owned, cover}`,
  with `null` where nothing is known. `owned` is `now` or `before`. Only board games that are or were owned are
  listed: a title that is only wanted is not.
- `cover` is the id for `/api/v1/app/covers/`, or `null`. It is a stored picture of a vendor, never a person's
  photo; without `bgg` in `BOWERSHELF_STORE_COVERS` most games have none.
- Keep `next` and send it as `since` to get only what changed: `items` are new or changed games, `deleted` the ids
  of deleted ones. Ask again while `has_more` is true. `owned` and `cover` can change while `version` does not.
- 410 `resync_required` means the server was restored or is another one: start again without `since`. 422
  `bad_cursor` means `since` is not a cursor.
- People cannot be removed, so their `deleted` is always empty.

### Plays

A play here is `{id, title_id, played_on, user_ids, version, app, mine}`: `app` is the name of the app that
recorded it, or `null` for a person's, and `mine` says whether this key did.

- Make the `id` yourself, a UUID. The rules are those of [Additions](#additions-from-a-phone): a title that was
  ever owned can be played, also after its last copy went. `user_ids` is required and may name any of the people.
- `POST /api/v1/app/plays` answers 201 `{status: "added", play}`, or 200 `{status: "already", play}` when that id
  was saved before; `play` is then `null` if it has been deleted since. A refusal is an ordinary error.
- A batch is answered `{results: [{id, status, code, message, errors, notes, possible_duplicates}]}` in order, with
  `status` `added`, `already`, `refused` or `failed`. Each is saved on its own.
- When no reply comes, send the same request again with the same ids. Each play is saved once.
- Change and delete work only for plays this key recorded, otherwise 403 `not_your_play`. A new key, even of the
  same name, is another key. People can change any play.

### Refusals

| Answer | Meaning |
|---|---|
| 401 `bad_key` | The key is not one, or was revoked |
| 403 `not_for_keys` | A key cannot be used on this route |
| 403 `key_may_not` | The key lacks the permission |
| 403 `not_your_play` | Another recorded this play |
| 422 `not_a_board_game` | A key records board games only |
| 429 `too_many_attempts` | 30 wrong keys from this address in 15 minutes; wait `Retry-After` seconds |

### Making keys

For people who are signed in; a key cannot reach these.

| Request | Notes |
|---|---|
| `GET /api/v1/keys` | `{items: [{id, name, user_id, permissions, created_at, last_used_at}]}`, everybody's |
| `POST /api/v1/keys` | `name` (1 to 64 characters), `permissions` (`read`, `record`). 201, with `key`, this once. 409 `name_taken` |
| `DELETE /api/v1/keys/{id}` | 204. One's own, or any for the first account (403 `not_your_key`) |

### A first try

This asks for a key that has both permissions, reads a board game and a person, records a play, reads the plays
of that game and deletes the play again. It needs a server with a board game on it.

<!-- check: app-key -->
```sh
(
base=http://localhost:8485/api/v1/app
printf 'App key: '
read -r key
ask() { curl -fsS -H "Authorization: Bearer $key" "$@"; }
first() { python3 -c 'import json, sys; print(json.load(sys.stdin)["items"][0]["id"])'; }

game="$(ask "$base/games" | first)"
person="$(ask "$base/people" | first)"
id="$(python3 -c 'import uuid; print(uuid.uuid4())')"
printf '{"id": "%s", "title_id": "%s", "user_ids": ["%s"]}' "$id" "$game" "$person" |
    ask -H 'Content-Type: application/json' --data-binary @- "$base/plays"
ask "$base/plays?title_id=$game"
ask -X DELETE "$base/plays/$id?version=1"
)
```

## Ratings and statuses

Each person has their own, both are visible to both, and a request only ever writes the signed-in person's.

| Request | Body | Result |
|---|---|---|
| `PUT /api/v1/titles/{id}/rating` | `version`, `half_stars` (1 to 10, or `null`) | The rating |
| `PUT /api/v1/titles/{id}/status` | `version`, `status` (a key, or `null`) | The status |
| `GET /api/v1/unsorted?category=` | Also `owner`, `location_id`, `filter`, `q`, `rated` | `{ids, again}` |

- Every type can be rated, one the server no longer knows included. Video games have the statuses `backlog`,
  `active`, `shelved`, `finished` and `abandoned` (`statuses` in `GET /api/v1/categories`); another word is 422
  `unknown_status`, a type without statuses 422 `no_statuses`.
- `version` is the one you saw, 0 when there was none. If it is out of date and you ask for something else, the answer
  is 409 `stale_version`; asking for what is already so answers 200 and writes nothing, so a lost reply can be sent again.
- A status saved again with the right version counts as said now.
- `unsorted` is of owned titles, by name: `ids` have no status of yours; `again` are in your `backlog` and were
  played by you since you said so.
- A play never changes a status, and a status never records a play.

A title read by `GET /api/v1/titles/{id}` has `plays`, `ratings` and `statuses`. The `summary` of a listed title has
`last_played` (a date or `null`), `ratings` (`{user_id, half_stars}`) and `statuses` (`{user_id, status}`).

`GET /api/v1/titles` also takes `rated` (your rating is at least this many half stars) and `play_status` (your status,
or `none`; it needs `category`). `sort=last_played` needs a `category` with plays and counts anyone's: ascending puts
never played first, descending last. `sort=rating` is by your rating, the unrated last either way.

## Picking one at random

The server says which titles can be picked. Which one is shown, and what has been, is the page's and stays on
the device.

| Request | Notes |
|---|---|
| `GET /api/v1/pick/titles?category=` | Also `q`, `owner`, `location_id`, `filter=key:value`, `rated`, `play_status`. Returns `{ids, last_played, skipped, left_out}`: every owned title that matches, once; when each was last played, in the order of `ids`; how many lack what `players` or `time` needs; how many match but are never picked (expansions) |
| `GET /api/v1/pick/offers?category=` | `{owners, location_ids, filters: {key: [value]}}`: what the titles that can be picked have |

422 `unknown_category`, or `no_picker` for a type without one.

## Deleting, the bin and undo

Deleting a title deletes its copies, their photos and its wishlist entries; deleting a copy deletes its
photos. Every `DELETE` of a record answers with `X-BowerShelf-Deletion-Id`, the name of that one group.

| Request | Notes |
|---|---|
| `GET /api/v1/bin` | `{items, total}`, newest first: `{deletion_id, type, name, detail, category, deleted_at, expires_at}`; `category` is `null` for a record that has none |
| `POST /api/v1/bin/{deletion_id}/restore` | Restores the whole group: `{title_id, restored: [{type, id}]}` |

A restore is refused with 409 `parent_deleted`, `name_taken` or `already_on_list`, and 403
`not_your_list` for another person's entry deleted on its own. A copy whose location has gone comes back
without one. Things are removed for good 30 days after deletion; their history stays.

## Photos

| Request | Notes |
|---|---|
| `POST /api/v1/copies/{id}/photos` | The body is the picture, `Content-Type: image/jpeg` or `image/png`. 201 |
| `GET /api/v1/photos/{id}?size=small\|large` | `image/jpeg`; sign-in needed |
| `DELETE /api/v1/photos/{id}?version=n` | 204 |

A photo is at most 25 MiB and 52 megapixels, and a copy holds 20. It is turned upright, shrunk to 2000 px
(small: 400 px) and saved as a new JPEG, so no location or other metadata survives. Refusals are
415 `photo_type`, 422 `photo_too_large`, `bad_photo` or `too_many_photos`, and 413.

## Lookups

Lookups only suggest. None of these writes a record.

| Request | Body | Result |
|---|---|---|
| `POST /api/v1/lookups/search` | `category`, `lookup`, `by`, `text` | `{candidates: [{ref, name, detail, link, image}], more}` |
| `POST /api/v1/lookups/details` | `category`, `lookup`, `ref` | `{ref, year, date, country, format, companies: [[role, name]], codes: [{text, where, kind}], notes}`, one release for each call; `422 bad_lookup` if that lookup cannot be compared |
| `POST /api/v1/lookups/fetch` | `category`, `lookup`, `ref`, `fresh?` | `{ref, link, draft: {name, year, barcodes, details}, image}`; `fresh` skips the cache |
| `POST /api/v1/scan` | `code`, `again?`, `shop?` | `{code, remembered, found, shop, by_title}`; see Scanning below |
| `POST /api/v1/scan/shop` | `code` | `{shop, by_title}`: asks only the shop list |
| `GET /api/v1/lookups` | | One per service: `{key, label, needs, configured, state, notice, page, stores_covers}` |
| `POST /api/v1/lookups/{service}/check` | | Calls the service once and returns the same item |
| `GET /api/v1/titles/{id}/live-image` | | `{url, link}` or `null`: a vendor picture to show while online |

- `category` is `vinyl` or `cd` with `lookup` `discogs` (`by`: `barcode`, `text`, `release_url`), `book` with
  `openlibrary` (`isbn`, `text`), `video_game` with `igdb` (`text`), `board_game` with `bgg` (`text`), or
  `magic` with `scryfall` (`text`, `set_number`, such as `isd 51`).
- `stores_covers` is `true` or `false` for a service whose covers `BOWERSHELF_STORE_COVERS` can switch on
  (`openlibrary`, `bgg`), and `null` for every other.
- `needs` names environment variables, never their values. `state` is `no_key`, `unused`, `ok`, `busy`,
  `refused` or `failed`.
- Errors: 409 `lookup_not_configured` (names the variable), 422 `bad_lookup`, `unknown_lookup` or
  `unknown_category`, 404 `not_found`, 503 `lookup_busy` with `Retry-After` in seconds, 502 `lookup_refused`
  or `lookup_failed`. 503 `lookup_used_up` is a daily allowance that has run out; `Retry-After` says when
  it starts again.
- Replies are cached without prices: Discogs for 5 hours, others for 24. UPCitemdb replies are not kept. Each service is paced, and after a
  429 or 503 it is left alone for 30 seconds, doubling to 15 minutes, or longer if it asks.

### Scanning

A scan asks each service at most once. `code` is a barcode; a bad one is `422 bad_barcode`.

`category` (optional) says where the scan started. That category's own services, and the shop list if it has
one, are asked first, and the others only if those find nothing; an unknown key counts as none. A service's
clean answer to a code is kept in memory for an hour, so that scanning it again from elsewhere does not ask
twice. `again` asks anew.

- `remembered` lists what this barcode was confirmed as before. If there is any, nobody is asked, unless
  `again` is true.
- `found` has one entry for each service asked: `{lookup, label, categories, candidates, more, problem}`.
  Each candidate says which `categories` it fits. `problem` is `{code, message, seconds}` or `null`.
- A code from 978 or 979 goes to books only. For any other, `shop` is `{asked, label, title, categories,
  problem}` and `by_title` lists the categories that are searched by name (`{category, lookup, label}`). The
  shop list is asked only when nothing was found and `shop` in the request is true. `shop.categories` names
  the categories the shop's own category belongs to; it is empty when the shop does not say. The server
  searches nothing by name itself.

## Covers

| Request | Notes |
|---|---|
| `GET /api/v1/covers` | `{waiting, not_found, failed, unreachable: [{key, label}]}`: titles whose cover is waited for, was not found, or could not be fetched, and the services that cannot be reached and have covers waiting. No service is asked |
| `GET /api/v1/covers/{id}?size=small\|large` | `image/jpeg`; sign-in needed |
| `DELETE /api/v1/covers/{id}` | 204: remove a wrong cover. It is not fetched again unless asked for. 404 when there is no such cover |
| `POST /api/v1/titles/{id}/cover` | Look for the cover again, from the start. 202, or 409 `no_cover_source` |

A cover is fetched in the background, after the reply, for a title with a `discogs_id` or `scryfall_id`, and,
when `BOWERSHELF_STORE_COVERS` names the service, with an `open_library_id` (`openlibrary`) or a `bgg_id`
(`bgg`). A record or CD whose pressing has no picture gets the album's, marked as such. A cover is a record of
its own, so the title's `version` does not change. It is deleted, restored and purged with its title. In the
sync feed its `source` ends in `:album` when it is the album's.

A service that cannot be reached uses up no tries: its covers wait and are asked for at least every six hours.

`image` in a lookup's replies is `null` for a service whose pictures are off (BoardGameGeek without `bgg`).

## Import

| Request | Body | Result |
|---|---|---|
| `POST /api/v1/imports/preview` | `category`, `importer`, `text` (the file), `owner`, `currency?` | `{digest, currency, counts, new, changed, removed, missing, unmatched, unmatched_csv, earlier}` |
| `POST /api/v1/imports` | The same plus `location_id?`, `digest`, `add: [line]`, `change: [line]` | 201 `{batch_id, titles_added, added, changed}` |

- The one importer is `moxfield`, of category `magic`. Rows are matched on set and collector number.
- `add` names lines from `new` or `removed`, `change` lines from `changed` (422 `bad_selection`).
- 409 `preview_changed`: the file, the choices or the collection changed since the preview; nothing is
  written. 422 `unknown_import`, `unknown_owner` or `unknown_location`; a file that is not an export is 422
  `bad_lookup`, and Scryfall's troubles answer as above.
- Each row becomes one copy. An import never deletes. Rows are remembered per owner.

### Importing an account's collection

`GET /api/v1/categories` lists, for each category, `accounts`: `{key, label, hint, service, account_label}`.
There are `bgg`, of category `board_game`, and `steam`, of `video_game`. An entry also has `library` (it lists
somebody's own games, to be brought in again and again), `statement` (what to tell the person first),
`only_with_key` and `configured`. Asking takes longer than a request should, so the server works on
a **job** and the client asks after it. Each person has at most one, and sees only their own.

| Request | Body | Result |
|---|---|---|
| `POST /api/v1/imports/jobs` | `id` (a UUID you make), `category`, `importer`, `account`, `owner`, `location_id?` | 201, the job. The same `id` again: 200, the same job |
| `GET /api/v1/imports/jobs/current` | | The job, or `null` |
| `GET /api/v1/imports/jobs/{id}/preview` | | As the file preview, plus `notes`, `again` and, in each `new` row, `namesake` |
| `POST /api/v1/imports/jobs/{id}/again` | | The job, asking once more for rows that have no details |
| `POST /api/v1/imports/jobs/{id}/confirm` | `location_id?`, `digest`, `add: [line]`, `change: [line]` | 201 `{batch_id, titles_added, added, changed}`. A job already done answers the same again |
| `DELETE /api/v1/imports/jobs/{id}` | | 204: stop it, or forget how it ended |

- A job is `{id, category, importer, owner, location_id, state, done, total, pause, code, message, result}`.
  `state` is `asking`, `details`, `ready`, `failed` or `done`. `pause` is the seconds left of a wait the
  service asked for.
- A failed job's `code` is `unknown_account`, `hidden`, `refused`, `empty`, `unreadable`, `busy`,
  `waited_too_long`, `failed`, `trouble`, `too_many` or `interrupted`.
- Errors: 409 `import_running` (with `job`), `lookup_not_configured`, `import_not_ready`, `preview_changed`;
  422 `unknown_import`, `unknown_owner`, `unknown_location`, `bad_selection`.
- `account` is 1 to 100 characters. It is held in memory until the collection has arrived, and is never
  stored or logged.
- `namesake` marks a game whose name is here on a title with no id to match. A finished job is kept for a day.

A **library** (`steam`) differs:

- Starting takes `agreed: true` (else 422 `update_needed`), once the person has read `statement`. `owner` must be
  the person signed in (422 `own_only`), no location is taken, and `account` is a Steam id, profile address or
  custom name, 1 to 200 characters.
- The preview is `{counts, new, joined, choose, unmatched, apart, left_out, removed, missing, untimed, notes,
  again, digest}`. A row is `{line, name, match, minutes, last_played, reason, options: [{id, label}]}`; rows
  imported before are only counted, as `same`. `untimed` is true when no game has any time or date.
- Confirm takes `digest`, `add: [line]`, `choices: {line: option id}` for each added row that has `options`, and
  `backlog` (default true: games never played get Backlog). It answers `{batch_id, titles_added, added, joined,
  backlog, refreshed, unmatched}`.

What an import brings in shows as ordinary records: a copy with `details.digital` (`steam`, `gog`, `epic`,
`xbox`, `playstation`, `nintendo` or `other`), which has no completeness, condition or location; the title's
`details.steam_id`; and `playtimes` on the title, one per person and app: `{user_id, source, ref, minutes,
last_played_on}`. Playing times are written by imports only. They are not plays.

## Wishlists

| Request | Notes |
|---|---|
| `GET /api/v1/wishlist?user=<id>` | `{items}`, each with its `title`. Your own list without `user` |
| `POST /api/v1/wishlist` | `id?`, `title_id`, `priority?` (1 high to 3 low), `target_price_cents?`, `currency?`, `link?`, `notes?`; always your list; 409 `already_on_list` |
| `PATCH`, `DELETE /api/v1/wishlist/{id}` | Versioned. Only the list's owner (403 `not_your_list`) |
| `POST /api/v1/wishlist/{id}/got-it` | `{version, copy}`: adds the copy and removes the entry at once |
| `PUT`, `DELETE /api/v1/wishlist/{id}/mark` | "Someone is on it". 204 |

`marked_by` (a user id or `null`) is present only when you are not the entry's owner. The owner's own
replies never show a mark, the owner gets 403 `own_entry` from the mark routes whether or not there is
one, and marks are **not** in the sync feed or the history. 409 `already_marked` if a third person has
it; only the marker removes it. A link must be `http` or `https` (422 `bad_link`); it is never fetched.

## Additions from a phone

`POST /api/v1/sync/additions` takes what was added without the server, and is safe to send again.

```json
{"user_id": "<who queued them>",
 "entries": [{"type": "title", "id": "<uuid>", "data": {}}]}
```

- 1 to 100 entries. `user_id` must be the person signed in (409 `wrong_person`).
- `type` is `title` (the body of `POST /api/v1/titles` without `id`), `copy` (of `POST /api/v1/copies`),
  `wishlist` (of `POST /api/v1/wishlist`), `scan` (`code`, `owner`, `note?`) or `play` (of `POST /api/v1/plays`
  without `id`). A play that waited on a phone did happen: it is taken even if the last copy has gone since.
- Every record has an ID chosen by the client, including each copy and wish inside a title.
- A `title`, `copy` or `wishlist` entry may carry `scan_id`: the saved barcode it completes, which is
  then removed. A `copy` may carry `seen`, the IDs of the title's copies the phone knew of.

The answer is `{results: [{id, status, code, message, errors, notes, possible_duplicates}]}`, one for each
entry in order. Each entry is saved on its own: one that fails does not stop the others.

| `status` | Meaning | What to do |
|---|---|---|
| `added` | Saved now | Forget it |
| `already` | Saved before, even if it was deleted or purged since | Forget it |
| `refused` | It cannot be saved as it is (`code`, `message`, `errors`) | Show it to the person |
| `failed` | Not saved this time, such as when its title did not get through | Send it again |

- A resend is recognised by the entry's `type` and `id`. Send the same IDs however often it takes.
- A `location_id` that has since been deleted is left off, and `notes` holds `location_gone`.
- Nothing is merged. A title that may be the same as another, or a copy of a title and owner that the
  phone had not seen, is saved and flagged; `possible_duplicates` names the others.

## Saved barcodes and possible duplicates

| Request | Notes |
|---|---|
| `GET /api/v1/scans` | `{items}`: `id`, `user_id`, `code`, `owner`, `note`, `title_id` and the usual record fields |
| `DELETE /api/v1/scans/{id}?version=n` | 204, to the bin, with `X-BowerShelf-Deletion-Id` |
| `GET /api/v1/duplicates` | `{items}`: a flag with `kind` (`title` or `copy`), `first` and `second`, each `{id, title_id, name, owner, category}` |
| `DELETE /api/v1/duplicates/{id}?version=n` | 204: keep both. Neither record changes |

Two titles with a vendor's identity each are the same only if they share one. Otherwise a shared barcode,
or the same name and creators, is enough.

## Two edits at once

Every record has a `version`, and a save or delete names the one it was made against. If it is out of date, nothing
is written and the answer is 409:

```json
{"detail": {"code": "stale_version", "message": "Someone else changed this first",
  "current": {"name": "Theirs", "version": 2}, "yours": {"name": "Mine"},
  "conflicts": [{"field": "name", "current": "Theirs", "yours": "Mine"}]}}
```

`current` is the whole record (shortened above); `current.deleted_at` is set if it was deleted meanwhile.
A stale delete has empty `yours` and `conflicts`.

## Sync

`GET /api/v1/sync?since=<cursor>&limit=<n>` (limit 200, at most 500).

```json
{"changes": [{"seq": 41, "type": "copy", "id": "...", "op": "upsert", "version": 3, "data": {}}],
 "next": "<cursor>", "has_more": false, "remaining": 0}
```

- There is one item per write, delivered once, in order. `type` is `user`, `location`, `title`, `copy`,
  `photo`, `wishlist`, `cover` (`title_id`, `source`, `ref`, `width`, `height`), `scan`, `duplicate`
  (`kind`, `first_id`, `second_id`), `play` (`title_id`, `played_on`, `user_ids`, `app`), `rating` (`title_id`, `user_id`,
  `half_stars`), `status` (`title_id`, `user_id`, `status`, `set_at`) or `playtime` (`title_id`, `user_id`,
  `source`, `ref`, `minutes`, `last_played_on`, `grew_at`). Pass over a `type` you do not know. A restore is an `upsert`. Wishlist marks are not in the feed.
  `data` is the record as it was after that write, and `null` when `op` is `delete`.
- Leave out `since` (or send `0`) to start from the beginning.
- Store `next` and send it as the following `since`. Do not build a cursor from a `seq`.
- Keep asking while `has_more` is true. `remaining` counts the items after this page, to show progress.
- 410 `resync_required` means the cursor belongs to another database. Start again from the beginning, and keep
  the local copy until the new download has finished. A restored server answers this to every phone.

## Backups

| Request | Result |
|---|---|
| `GET /api/v1/backups` | `{running, last, kept, damaged, problem, attention, next_at, time_zone}` |
| `POST /api/v1/backups` | 202, starts one. 409 `backup_running` while one is made |

`last` is `null` or `{name, kind, made_at, bytes, titles, copies, pictures}`, with `kind` `nightly`, `asked` or
`upgrade`. `problem` is `null` or `{at, message}`. `attention` is `""`, `failed`, `old` or `none`. Restoring is
a command, not a request: see [BACKUP.md](BACKUP.md).

## Export

| Request | Result |
|---|---|
| `GET /api/v1/export` | `{titles, photos, bytes, busy, categories: [{key, label, titles}]}` |
| `GET /api/v1/export/everything.zip` | `bowershelf-<date>.zip`: `bowershelf.json` and `photos/<id>.jpg` |
| `GET /api/v1/export/{category}.csv` | One row for each copy, with `Last played`, `Times played`, `Ratings` and `Statuses` at the end. 404 `unknown_category` |

At most two downloads are made at once, or 409 `export_busy`. Too little room on the server is 507 `no_room`.

Not exported: password hashes, sessions, keys, app keys, usernames, history, what is in the bin, lookups that were kept,
vendors' covers and the "someone is on it" marks, which the list's owner must not learn of.
