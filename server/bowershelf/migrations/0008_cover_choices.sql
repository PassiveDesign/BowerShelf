-- A cover that somebody removed: not fetched again unless asked for.
CREATE TABLE cover_refusals (
  title_id TEXT PRIMARY KEY REFERENCES titles(id),
  source TEXT NOT NULL, user_id TEXT NOT NULL REFERENCES users(id), at TEXT NOT NULL
) STRICT;

-- By category, the newest way of finding covers its titles have been looked through with.
CREATE TABLE cover_backlog (
  category TEXT PRIMARY KEY, route INTEGER NOT NULL
) STRICT;
