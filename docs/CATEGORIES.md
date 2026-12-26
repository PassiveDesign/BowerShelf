# Adding a category

A category is one folder on the server and one line in the registry. No core file changes and no migration.
(The web half of the contract arrives with the web app.)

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

Every `path` and view field must name a real field, or the server will not start.

## 2. The line

Add the module to `MODULES` in `server/bowershelf/categories/registry.py`.

`tests/dummy_category/stamps` is a small working example, and `tests/test_category_contract.py` proves that
adding it touches nothing else.
