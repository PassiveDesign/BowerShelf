# Adding a category

A category is one folder on the server and one in the web app, each with one line in a registry. No core
file changes and no migration.

## 1. The folder

Create `server/bowershelf/categories/<key>/__init__.py` with a `CATEGORY`, an instance of
`Category` from `categories/contract.py`:

| Field | Meaning |
|---|---|
| `key`, `label` | Identity. The key is lower-case letters, digits and `_` |
| `details_version` | Raise it when the meaning of stored details changes |
| `title_details`, `copy_details` | pydantic models based on `Details`, which refuses unknown keys |
| `allows_stacks` | Whether a copy may have a quantity above 1 |
| `barcodes` | `BarcodePolicy.PRODUCT` or `BarcodePolicy.NONE` |
| `lookups` | `LookupSpec(key, label, inputs, provider, ref)`, with `compare`, `scans`, `claims`, `shop` and `shop_claims` as needed; see Lookups below |
| `vendors` | Every `Vendor` its lookups and covers use |
| `cover` | Optional: from a title's details, the `CoverRef` to fetch, or `None` |
| `cover_setting` | Optional: the word in `BOWERSHELF_STORE_COVERS` that lets its covers be stored. It is the key of one of its vendors |
| `cover_route` | Raise it when covers can be found in a new way: titles without one are then looked for once more |
| `imports` | `ImportSpec(key, label, hint, read, match, identities)` for files it can bring in |
| `accounts` | `AccountImport` for collections a service keeps under an account's name; see below |
| `filters` | `FilterSpec(key, label, scope, path)`, `scope` being `title` or `copy` |
| `sorts` | `SortSpec(key, label, path)`, over title details; `path[0]` sorts a list by its first entry |
| `views` | `ViewSpec(list_fields, detail_fields, copy_fields, form_fields)` |
| `people` | Title details that name creators, so that search finds them |
| `column_names` | Optional: names of CSV export columns, by field, where the key with spaces is not good enough. No two columns may have one name |
| `identities` | Optional: from a title's details, the vendor ids that say which thing it is. Two titles that both have some are flagged as possible duplicates only if they share one |
| `plays` | Optional: `PlaySpec(button, last, times)` for a type that is played or read through: the words on its button, before the last date, and for one and several plays. Left out, its titles have no plays |
| `statuses` | Optional: `StatusSpec(key, label, meaning, unplayed)` for each thing a person can say about where they are with a title. Keys are unique, none is `none`, and at most one is `unplayed`, saying that it was not played yet |

Every string needs a limit (`Text`, `Literal`, a pattern or a format) and every list a `max_length`.

Every `path` and view field must name a real field, or the server will not start.

## Lookups, covers and imports

These live in the category's folder or in `server/bowershelf/lookups/`; no other core file changes.

- A `Vendor` names its hosts and the pause between calls to each, a probe, the variables it needs, the hosts
  a browser may load its pictures from and how long replies may be kept. All calls go through
  `lookups/http.py`, which allows only those hosts.
- A provider has a `vendor` (`None` if it needs no service), `search(access, by, text)`, which returns
  candidates, and `fetch(access, ref, fresh)`, which returns one thing as a draft. `ref` reads the
  vendor's id back from a title's details.
- A cover source has a `key`, a `batch`, `pictures(access, ref, also)` and `forget(access, ref)`. `pictures`
  gives `CoverPicture(data, album)` best first, and the first that can be read is kept; it gives none, or raises
  `NotFound`, when there is none. `batch` is how many refs one call can ask about, and `also` holds others that
  wait, so that they may be asked about in the same call. `forget` drops kept answers, for a new look. Never
  return a picture whose terms forbid keeping it. Where the terms leave it open, the category needs a
  `cover_setting`, so that whoever runs the server decides.
- A provider's `Found.picture` is the best picture to keep, if one may be. A `Vendor.cover_probe` fetches one
  public picture for `scripts/live_check.py`.
- An importer's `read` turns a file into `ImportRow`s, `match` finds each row's thing by line or says why
  not, and `identities` says which details make two titles the same.

An `AccountImport(key, label, hint, vendor, account_label, parts, ask, join, batch, cached, fetch,
identities)` brings in a collection asked for by the name of an account. The server calls it in the
background, one call at a time:

- `ask(access, account, part)` answers one of the `parts` as a `Listing`, or raises `Queued` (ask again
  later), `NoAccount`, `Hidden` or `Unreadable`. A row's `wants[0]` is the service's id.
- `join(listings)` puts the parts together as `Collected`: rows, notes, and `doubtful`, the starts of
  `like_key` whose absence says nothing. An empty or partial reply must never make things look removed.
- `details_vendor`, `messages`, `most`, `statement` and `only_with_key` say who is asked about the rows, the
  words for failures, the most rows, what a person is told first, and whether it is offered without a key.
- `library` (a `LibrarySpec`) makes it somebody's own games, imported again and again: the digital copy each
  gets, the title detail that keeps the service's id, which rows are set apart, and `matched_field`, the detail
  that says it is known what a title is (until then it is looked up later).
- `no_place` on a `Category` says which copies are nowhere and so are not asked about a location; in the web
  module `hides(details)` names the fields such a copy does not have.
- `cached(access, refs)` makes no call. `fetch(access, refs)` asks for at most `batch` ids in one call.
- The account's name must go nowhere but to the service: not into the database, a log or a message.

A lookup is asked about a scanned barcode only if its `scans` says so: `()` for any code, or the prefixes
that are its own (books have `978` and `979`), which then go to it alone. `None` means never. Lookups that
share a service are asked once between them, and `claims(candidate)` says which of the finds belong to each
category. `search(access, "scan", code)` makes **one call at most**.

- `compare(access, ref)` returns a `Comparison`: codes, date, companies and notes that tell one candidate
  from another. In the web module, `compare: true` on the lookup shows them, `etched` names the copy field
  that keeps what the person read off the thing, and `copyFacts` shows it on the copy.
- `shop` is a `ShopTitles` service that names a thing from its barcode: `find(access, code)` returns its
  title and the shop's own category, with one call at most. Its words are never written to disk: cache a
  search that may carry them under `search_key(text)`, a digest.
- `shop_claims(category)` says whether a shop's category for a thing is this category's, so that the app
  knows which list to search first.
- A `Vendor` also has `first_wait` (seconds left alone the first time it says so), `statuses` (statuses
  that mean `busy` or `refused` there), `remaining_header` and `reset_header` (its daily allowance) and
  `page` (its web site, for About).
- A lookup in the web module may have a `badge` (`src`, `alt`, `link`) for a service whose terms ask for
  its logo.

## 2. The line

Add the module to `MODULES` in `server/bowershelf/categories/registry.py`.

`tests/dummy_category/stamps` is a small working example, and `tests/test_category_contract.py` proves that
adding it touches nothing else.

## 3. The web folder

Create `web/src/categories/<key>/index.tsx` with a default export of `CategoryModule`
(`web/src/categories/contract.ts`): the fields, filters, sorts, a second line for list rows and, if a
list of fields is not enough, a `Detail` component. `plays` and `statuses` repeat the server's words. For each lookup, `lookups` gives the same `key`,
`label` and inputs as the server, the credit to show, and how to read the vendor's id and public page from
the details. The import screen needs nothing here.

## 4. Its line

Add `export { default as <key> } from "./<key>";` to `web/src/categories/registry.ts`.

Then refresh the description the web tests compare against:

```sh
PYTHONPATH=server python scripts/describe_categories.py > web/tests/categories.json
```

**Picking one at random** is switched on by `pick=PickSpec(filters, leaves_out="")` on the server's `Category`
and `picker` on the web module, naming the same filters; the page is then at `/t/<key>/p/pick`. `leaves_out`
is a title detail: whatever has it is never picked. A filter's `match` is `equals` by default; `spans` (from
`path` to `upper`) and `at_most` compare whole numbers of a title. A lookup with `pictures_only_kept` has its
pictures loaded only where its covers are stored. The prefix `p` stays kept for a type's own pages.

An app that does not have a category's module still shows its titles, copies and every detail, and never
sends those details back. `web/tests/dummy/stamps` is the web example, proved by `contract.test.tsx`.
