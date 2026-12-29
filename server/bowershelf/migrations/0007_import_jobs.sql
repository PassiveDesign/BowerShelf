-- An import that takes longer than a request. The account's name is never stored.
CREATE TABLE import_jobs (
  id TEXT PRIMARY KEY, user_id TEXT NOT NULL UNIQUE REFERENCES users(id),
  category TEXT NOT NULL, importer TEXT NOT NULL,
  owner TEXT NOT NULL,                   -- a user id, or 'shared'
  location_id TEXT,                      -- as chosen; no reference, so the bin can still empty it
  state TEXT NOT NULL CHECK (state IN ('asking', 'details', 'ready', 'failed', 'done')),
  code TEXT NOT NULL DEFAULT '', message TEXT NOT NULL DEFAULT '',
  notes TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(notes)),
  doubtful TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(doubtful)),
  content TEXT NOT NULL DEFAULT '',      -- a digest of what was listed
  result TEXT CHECK (result IS NULL OR json_valid(result)),
  changed_at INTEGER NOT NULL
) STRICT;

CREATE TABLE import_job_rows (
  job_id TEXT NOT NULL REFERENCES import_jobs(id) ON DELETE CASCADE,
  line INTEGER NOT NULL, ref TEXT NOT NULL,
  row TEXT NOT NULL CHECK (json_valid(row)),
  found TEXT CHECK (found IS NULL OR json_valid(found)),
  reason TEXT,                           -- why there are no details
  PRIMARY KEY (job_id, line)
) STRICT, WITHOUT ROWID;
