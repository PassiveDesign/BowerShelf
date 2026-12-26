ALTER TABLE titles ADD COLUMN cover_photo_id TEXT;  -- may name a deleted photo; readers fall back
ALTER TABLE titles ADD COLUMN deletion_id TEXT;
ALTER TABLE copies ADD COLUMN deletion_id TEXT;
ALTER TABLE locations ADD COLUMN deletion_id TEXT;
UPDATE titles SET deletion_id = lower(hex(randomblob(16))) WHERE deleted_at IS NOT NULL;
UPDATE locations SET deletion_id = lower(hex(randomblob(16))) WHERE deleted_at IS NOT NULL;
UPDATE copies SET deletion_id = COALESCE(
  (SELECT t.deletion_id FROM titles t
    WHERE t.id = copies.title_id AND t.deleted_at = copies.deleted_at),
  lower(hex(randomblob(16)))) WHERE deleted_at IS NOT NULL;

CREATE TABLE photos (
  id TEXT PRIMARY KEY, copy_id TEXT NOT NULL REFERENCES copies(id),
  width INTEGER NOT NULL, height INTEGER NOT NULL,
  version INTEGER NOT NULL DEFAULT 1,
  created_at TEXT NOT NULL, updated_at TEXT NOT NULL, deleted_at TEXT, deletion_id TEXT
) STRICT;
CREATE INDEX photos_copy ON photos(copy_id) WHERE deleted_at IS NULL;

CREATE TABLE wishlist_entries (
  id TEXT PRIMARY KEY, title_id TEXT NOT NULL REFERENCES titles(id),
  user_id TEXT NOT NULL REFERENCES users(id),
  priority INTEGER NOT NULL DEFAULT 2 CHECK (priority IN (1, 2, 3)),  -- 1 is highest
  target_price_cents INTEGER CHECK (target_price_cents >= 0), currency TEXT,
  link TEXT, notes TEXT,
  version INTEGER NOT NULL DEFAULT 1,
  created_at TEXT NOT NULL, updated_at TEXT NOT NULL, deleted_at TEXT, deletion_id TEXT,
  CHECK ((target_price_cents IS NULL) = (currency IS NULL))
) STRICT;
CREATE UNIQUE INDEX wishlist_live ON wishlist_entries(title_id, user_id) WHERE deleted_at IS NULL;

-- "Someone is on it". Never recorded in changes or history: the list's owner must not see it.
CREATE TABLE wishlist_marks (
  entry_id TEXT PRIMARY KEY REFERENCES wishlist_entries(id),
  user_id TEXT NOT NULL REFERENCES users(id), created_at TEXT NOT NULL
) STRICT;

CREATE TABLE title_search (title_id TEXT PRIMARY KEY REFERENCES titles(id), text TEXT NOT NULL) STRICT;

CREATE TABLE history_new (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  at TEXT NOT NULL, user_id TEXT NOT NULL REFERENCES users(id),
  entity_type TEXT NOT NULL, entity_id TEXT NOT NULL, version INTEGER NOT NULL,
  action TEXT NOT NULL CHECK (action IN ('create', 'update', 'delete', 'restore')),
  fields TEXT NOT NULL CHECK (json_valid(fields))
) STRICT;
INSERT INTO history_new SELECT id, at, user_id, entity_type, entity_id, version, action, fields FROM history;
DROP TABLE history;
ALTER TABLE history_new RENAME TO history;
CREATE INDEX history_entity ON history(entity_type, entity_id, id);
