CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL) STRICT;
INSERT INTO meta VALUES ('feed_id', lower(hex(randomblob(16))));

CREATE TABLE users (
  id TEXT PRIMARY KEY,
  username TEXT NOT NULL COLLATE NOCASE UNIQUE,
  display_name TEXT NOT NULL,
  password_hash TEXT NOT NULL,
  is_admin INTEGER NOT NULL DEFAULT 0 CHECK (is_admin IN (0, 1)),
  version INTEGER NOT NULL DEFAULT 1,
  created_at TEXT NOT NULL, updated_at TEXT NOT NULL
) STRICT;

CREATE TABLE sessions (
  token_hash TEXT PRIMARY KEY,
  user_id TEXT NOT NULL REFERENCES users(id),
  created_at INTEGER NOT NULL, last_seen_at INTEGER NOT NULL
) STRICT;

CREATE TABLE locations (
  id TEXT PRIMARY KEY, name TEXT NOT NULL,
  version INTEGER NOT NULL DEFAULT 1,
  created_at TEXT NOT NULL, updated_at TEXT NOT NULL, deleted_at TEXT
) STRICT;
CREATE UNIQUE INDEX locations_live_name
  ON locations(name COLLATE NOCASE) WHERE deleted_at IS NULL;

CREATE TABLE titles (
  id TEXT PRIMARY KEY, category TEXT NOT NULL, name TEXT NOT NULL, year INTEGER,
  details TEXT NOT NULL CHECK (json_valid(details)),
  details_version INTEGER NOT NULL,
  version INTEGER NOT NULL DEFAULT 1,
  created_at TEXT NOT NULL, updated_at TEXT NOT NULL, deleted_at TEXT
) STRICT;
CREATE INDEX titles_live ON titles(category, name COLLATE NOCASE) WHERE deleted_at IS NULL;

CREATE TABLE title_barcodes (
  title_id TEXT NOT NULL REFERENCES titles(id), code TEXT NOT NULL,
  PRIMARY KEY (title_id, code)
) STRICT, WITHOUT ROWID;
CREATE INDEX title_barcodes_code ON title_barcodes(code);

CREATE TABLE copies (
  id TEXT PRIMARY KEY, title_id TEXT NOT NULL REFERENCES titles(id),
  owner_id TEXT REFERENCES users(id),            -- NULL means shared
  location_id TEXT REFERENCES locations(id),
  quantity INTEGER NOT NULL DEFAULT 1 CHECK (quantity >= 1),
  price_cents INTEGER CHECK (price_cents >= 0), currency TEXT,
  purchase_date TEXT, bought_from TEXT, notes TEXT,
  details TEXT NOT NULL CHECK (json_valid(details)),
  details_version INTEGER NOT NULL,
  version INTEGER NOT NULL DEFAULT 1,
  created_at TEXT NOT NULL, updated_at TEXT NOT NULL, deleted_at TEXT,
  CHECK ((price_cents IS NULL) = (currency IS NULL))
) STRICT;
CREATE INDEX copies_title ON copies(title_id) WHERE deleted_at IS NULL;

CREATE TABLE changes (
  seq INTEGER PRIMARY KEY AUTOINCREMENT,
  entity_type TEXT NOT NULL, entity_id TEXT NOT NULL,
  op TEXT NOT NULL CHECK (op IN ('upsert', 'delete')),
  version INTEGER NOT NULL, data TEXT,
  CHECK ((op = 'delete') = (data IS NULL))
) STRICT;

CREATE TABLE history (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  at TEXT NOT NULL, user_id TEXT NOT NULL REFERENCES users(id),
  entity_type TEXT NOT NULL, entity_id TEXT NOT NULL, version INTEGER NOT NULL,
  action TEXT NOT NULL CHECK (action IN ('create', 'update', 'delete')),
  fields TEXT NOT NULL CHECK (json_valid(fields))
) STRICT;
CREATE INDEX history_entity ON history(entity_type, entity_id, id);
