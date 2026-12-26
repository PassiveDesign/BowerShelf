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
| `lookups` | `LookupSpec(key, label, inputs)`, a description only for now |
| `filters` | `FilterSpec(key, label, scope, path)`, `scope` being `title` or `copy` |
| `sorts` | `SortSpec(key, label, path)`, over title details; `path[0]` sorts a list by its first entry |
| `views` | `ViewSpec(list_fields, detail_fields, copy_fields, form_fields)` |
| `people` | Title details that name creators, so that search finds them |

Every string needs a limit (`Text`, `Literal`, a pattern or a format) and every list a `max_length`.

Every `path` and view field must name a real field, or the server will not start.

## 2. The line

Add the module to `MODULES` in `server/bowershelf/categories/registry.py`.

`tests/dummy_category/stamps` is a small working example, and `tests/test_category_contract.py` proves that
adding it touches nothing else.

## 3. The web folder

Create `web/src/categories/<key>/index.tsx` with a default export of `CategoryModule`
(`web/src/categories/contract.ts`): the fields, filters, sorts, a second line for list rows and, if a
list of fields is not enough, a `Detail` component.

## 4. Its line

Add `export { default as <key> } from "./<key>";` to `web/src/categories/registry.ts`.

Then refresh the description the web tests compare against:

```sh
PYTHONPATH=server python scripts/describe_categories.py > web/tests/categories.json
```

An app that does not have a category's module still shows its titles, copies and every detail, and never
sends those details back. `web/tests/dummy/stamps` is the web example, proved by `contract.test.tsx`.
