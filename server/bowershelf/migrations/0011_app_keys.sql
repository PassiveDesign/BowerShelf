-- Keys for other programs. Only a hash is kept. Revoking deletes the row.
CREATE TABLE app_keys (
  id TEXT PRIMARY KEY, name TEXT NOT NULL,
  key_hash TEXT NOT NULL UNIQUE,
  user_id TEXT NOT NULL REFERENCES users(id),     -- who made it
  may_read INTEGER NOT NULL CHECK (may_read IN (0, 1)),
  may_record INTEGER NOT NULL CHECK (may_record IN (0, 1)),
  created_at TEXT NOT NULL, last_used_at TEXT,
  CHECK (may_read + may_record > 0)
) STRICT;
CREATE UNIQUE INDEX app_keys_name ON app_keys(name COLLATE NOCASE);

-- The app a play came from, by name, and the key that made it. No reference: both outlive the key.
ALTER TABLE plays ADD COLUMN app TEXT;
ALTER TABLE plays ADD COLUMN app_key_id TEXT;
ALTER TABLE history ADD COLUMN app TEXT;

-- One row for each title there ever was: its last change that matters to a program, by its
-- number in the feed, and whether it ever had a copy. It stays when the title is purged.
CREATE TABLE title_feed (
  title_id TEXT PRIMARY KEY, category TEXT NOT NULL,
  seq INTEGER NOT NULL,
  ever_owned INTEGER NOT NULL DEFAULT 0 CHECK (ever_owned IN (0, 1))
) STRICT;
INSERT INTO title_feed (title_id, category, seq)
  SELECT t.id, t.category, MAX(c.seq) FROM changes c JOIN titles t ON t.id = c.entity_id
  WHERE c.entity_type = 'title' GROUP BY t.id;
UPDATE title_feed SET ever_owned = 1
  WHERE title_id IN (SELECT title_id FROM copies)
  OR title_id IN (SELECT json_extract(fields, '$.title_id.new') FROM history
                  WHERE entity_type = 'copy' AND action = 'create');
CREATE INDEX title_feed_seq ON title_feed(category, seq);
CREATE INDEX changes_user ON changes(entity_id, seq) WHERE entity_type = 'user';
