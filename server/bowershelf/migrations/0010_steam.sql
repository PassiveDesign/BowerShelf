-- What a service says about one person's playing of one of its games. ref: the service's id.
CREATE TABLE playtimes (
  id TEXT PRIMARY KEY, title_id TEXT NOT NULL REFERENCES titles(id),
  user_id TEXT NOT NULL REFERENCES users(id),
  source TEXT NOT NULL, ref TEXT NOT NULL,
  minutes INTEGER NOT NULL CHECK (minutes >= 0), last_played_on TEXT,
  grew_at TEXT,                           -- when an import last found more than before
  version INTEGER NOT NULL DEFAULT 1,
  created_at TEXT NOT NULL, updated_at TEXT NOT NULL, deleted_at TEXT, deletion_id TEXT
) STRICT;
CREATE UNIQUE INDEX playtimes_one ON playtimes(title_id, user_id, source, ref);

-- What somebody chose not to bring in.
CREATE TABLE import_skips (
  category TEXT NOT NULL, importer TEXT NOT NULL, owner TEXT NOT NULL, row_key TEXT NOT NULL,
  PRIMARY KEY (category, importer, owner, row_key)
) STRICT, WITHOUT ROWID;

-- Titles brought in without a match, to be looked up later.
CREATE TABLE match_jobs (
  title_id TEXT PRIMARY KEY REFERENCES titles(id),
  importer TEXT NOT NULL, ref TEXT NOT NULL, user_id TEXT NOT NULL REFERENCES users(id),
  state TEXT NOT NULL CHECK (state IN ('waiting', 'unknown', 'several')), next_at INTEGER NOT NULL
) STRICT;

-- The things a row could be, when there are several.
ALTER TABLE import_job_rows ADD COLUMN options TEXT CHECK (options IS NULL OR json_valid(options));

-- Answers are written by ref, 200 at a time, among up to 20,000 rows.
CREATE INDEX import_job_rows_ref ON import_job_rows(job_id, ref);

-- An index, filled again at the next start: "PC" and IGDB's name for it are now one platform.
DELETE FROM title_keys;
