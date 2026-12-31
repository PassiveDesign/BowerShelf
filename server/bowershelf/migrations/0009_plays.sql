-- That something was played or read through, on one day, by one or more people.
CREATE TABLE plays (
  id TEXT PRIMARY KEY, title_id TEXT NOT NULL REFERENCES titles(id),
  played_on TEXT NOT NULL,                -- YYYY-MM-DD, no time of day
  user_ids TEXT NOT NULL CHECK (json_valid(user_ids) AND json_array_length(user_ids) > 0),
  version INTEGER NOT NULL DEFAULT 1,
  created_at TEXT NOT NULL, updated_at TEXT NOT NULL, deleted_at TEXT, deletion_id TEXT
) STRICT;
CREATE INDEX plays_title ON plays(title_id, played_on) WHERE deleted_at IS NULL;

-- One row per title and person. NULL: taken back.
CREATE TABLE ratings (
  id TEXT PRIMARY KEY, title_id TEXT NOT NULL REFERENCES titles(id),
  user_id TEXT NOT NULL REFERENCES users(id),
  half_stars INTEGER CHECK (half_stars BETWEEN 1 AND 10),
  version INTEGER NOT NULL DEFAULT 1,
  created_at TEXT NOT NULL, updated_at TEXT NOT NULL, deleted_at TEXT, deletion_id TEXT
) STRICT;
CREATE UNIQUE INDEX ratings_one ON ratings(title_id, user_id);

-- Which words there are is the type's business, so they are not checked here.
CREATE TABLE statuses (
  id TEXT PRIMARY KEY, title_id TEXT NOT NULL REFERENCES titles(id),
  user_id TEXT NOT NULL REFERENCES users(id),
  status TEXT, set_at TEXT NOT NULL,      -- when it was last said, even if it was the same
  version INTEGER NOT NULL DEFAULT 1,
  created_at TEXT NOT NULL, updated_at TEXT NOT NULL, deleted_at TEXT, deletion_id TEXT
) STRICT;
CREATE UNIQUE INDEX statuses_one ON statuses(title_id, user_id);
