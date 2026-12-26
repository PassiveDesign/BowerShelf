# API, version 0.1.0

JSON over HTTP under `/api/v1`. The OpenAPI description is at `/api/openapi.json`.
`GET /api/health` needs no sign-in and returns `{"status": "ok", "version": "0.1.0"}`.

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
The session is in the `bowershelf_session` cookie. It ends after 30 idle days, or 180 days in all.

Sign-in allows 10 attempts per username and 30 per address in 15 minutes, and setup 10 in all.
Past that the answer is 429 `too_many_attempts` with `Retry-After` in seconds.

## The `X-BowerShelf-CSRF` header

Every request other than `GET`, `HEAD` and `OPTIONS` must send this header.

- When signed in, its value is the `csrf_token` from setup, sign-in or `GET /api/v1/session`.
- For sign-in and setup, any non-empty value will do.

A request from another site (by `Sec-Fetch-Site` or `Origin`) is refused with 403 `cross_site_blocked`.
Bodies must be sent as `Content-Type: application/json`.

## Errors

```json
{"detail": {"code": "not_found", "message": "There is no such record"}}
```

`invalid_details` and `invalid_changes` add `errors`, a list of `{field, message}`. A request whose shape is wrong
(a missing field, a wrong type) is answered 422 with a list in `detail` instead.

## Titles, copies and locations

| Request | Notes |
|---|---|
| `POST /api/v1/titles` | `id?`, `category`, `name`, `year?`, `barcodes?`, `details`, `copies` (at least one) |
| `GET /api/v1/titles` | `category`, `barcode`, `owner`, `location_id`, `filter=key:value` (repeatable), `sort`, `order`, `limit` (50, at most 200), `offset`; returns `{items, total}` |
| `GET /api/v1/titles/{id}` | The title with its copies |
| `POST /api/v1/copies` | A copy with `title_id` |
| `GET`, `POST /api/v1/locations` | List and create (`name`) |
| `PATCH /api/v1/{titles,copies,locations}/{id}` | `{"version": n, "changes": {...}}` |
| `DELETE /api/v1/{titles,copies,locations}/{id}?version=n` | 204 |
| `GET /api/v1/history/{user,location,title,copy}/{id}` | Newest first: `at`, `user_id`, `action`, `version`, `fields` |
| `GET /api/v1/categories` | Each category's fields (JSON Schema), filters, sorts and views |

- A client may choose an `id` (a UUID). A used one is refused with 409 `id_exists`.
- A copy needs an `owner`: a user id, or `"shared"`. It may have `location_id`, `quantity`, `price_cents`,
  `currency`, `purchase_date`, `bought_from`, `notes` and the category's `details`.
- Money is whole cents. A price without a currency takes `BOWERSHELF_CURRENCY`.
- Barcodes are checked, and a 12-digit UPC-A is stored as its 13-digit form. Either form finds it.
- Sorts are `name`, `created_at`, `year`, `price` (the cheapest copy; no currency conversion) and, with
  `category`, that category's own. Category filters need `category`.
- `category` and `title_id` cannot change. Inside `details`, a key left out stays as it is and `null` clears it.
- Deleting a title deletes its copies. The last copy cannot be deleted alone (409 `last_copy`), nor a location
  that holds copies (409 `location_in_use`).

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
 "next": "<cursor>", "has_more": false}
```

- There is one item per write, delivered once, in order. `type` is `user`, `location`, `title` or `copy`.
  `data` is the record as it was after that write, and `null` when `op` is `delete`.
- Leave out `since` (or send `0`) to start from the beginning.
- Store `next` and send it as the following `since`. Do not build a cursor from a `seq`.
- Keep asking while `has_more` is true.
- 410 `resync_required` means the cursor belongs to another database. Start again from the beginning, and keep
  the local copy until the new download has finished.
