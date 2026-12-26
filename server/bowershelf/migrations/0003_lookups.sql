CREATE TABLE lookup_cache (
  vendor TEXT NOT NULL, key TEXT NOT NULL,
  body TEXT NOT NULL CHECK (json_valid(body)), expires_at INTEGER NOT NULL,
  PRIMARY KEY (vendor, key)
) STRICT, WITHOUT ROWID;
CREATE INDEX lookup_cache_expiry ON lookup_cache(expires_at);

CREATE TABLE covers (
  id TEXT PRIMARY KEY, title_id TEXT NOT NULL REFERENCES titles(id),
  source TEXT NOT NULL, ref TEXT NOT NULL,
  width INTEGER NOT NULL, height INTEGER NOT NULL,
  version INTEGER NOT NULL DEFAULT 1,
  created_at TEXT NOT NULL, updated_at TEXT NOT NULL, deleted_at TEXT, deletion_id TEXT
) STRICT;
CREATE UNIQUE INDEX covers_live ON covers(title_id) WHERE deleted_at IS NULL;

CREATE TABLE cover_jobs (
  title_id TEXT PRIMARY KEY REFERENCES titles(id),
  user_id TEXT NOT NULL REFERENCES users(id),
  state TEXT NOT NULL CHECK (state IN ('waiting', 'none', 'failed')),
  attempts INTEGER NOT NULL DEFAULT 0,
  created_at INTEGER NOT NULL, next_at INTEGER NOT NULL
) STRICT;
CREATE INDEX cover_jobs_due ON cover_jobs(next_at) WHERE state = 'waiting';

CREATE TABLE import_batches (
  id TEXT PRIMARY KEY, at TEXT NOT NULL, user_id TEXT NOT NULL REFERENCES users(id),
  category TEXT NOT NULL, importer TEXT NOT NULL,
  owner TEXT NOT NULL,                   -- a user id, or 'shared'
  file_digest TEXT NOT NULL,
  rows INTEGER NOT NULL, added INTEGER NOT NULL, changed INTEGER NOT NULL, unmatched INTEGER NOT NULL
) STRICT;
CREATE INDEX import_batches_file ON import_batches(file_digest);

-- Which copy each imported row became. No reference to copies: this outlives a purged copy.
CREATE TABLE import_rows (
  id INTEGER PRIMARY KEY, batch_id TEXT NOT NULL REFERENCES import_batches(id),
  category TEXT NOT NULL, importer TEXT NOT NULL, owner TEXT NOT NULL,
  row_key TEXT NOT NULL, like_key TEXT NOT NULL,
  name TEXT NOT NULL, detail TEXT NOT NULL,
  quantity INTEGER NOT NULL, copy_id TEXT NOT NULL
) STRICT;
CREATE INDEX import_rows_key ON import_rows(category, importer, owner, row_key);
