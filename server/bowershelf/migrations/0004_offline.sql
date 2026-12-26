-- A barcode saved for later. title_id is what it became.
CREATE TABLE scans (
  id TEXT PRIMARY KEY, user_id TEXT NOT NULL REFERENCES users(id),
  code TEXT NOT NULL, owner_id TEXT REFERENCES users(id),   -- NULL means shared
  note TEXT, title_id TEXT,
  version INTEGER NOT NULL DEFAULT 1,
  created_at TEXT NOT NULL, updated_at TEXT NOT NULL, deleted_at TEXT, deletion_id TEXT
) STRICT;

-- Two records that may be the same thing. Deleted when a person says they are not.
CREATE TABLE duplicates (
  id TEXT PRIMARY KEY, kind TEXT NOT NULL CHECK (kind IN ('title', 'copy')),
  first_id TEXT NOT NULL, second_id TEXT NOT NULL,
  version INTEGER NOT NULL DEFAULT 1,
  created_at TEXT NOT NULL, updated_at TEXT NOT NULL, deleted_at TEXT, deletion_id TEXT
) STRICT;
