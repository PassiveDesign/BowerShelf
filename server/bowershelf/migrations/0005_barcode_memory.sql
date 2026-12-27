-- What a barcode turned out to be. No reference to titles: this outlives a purged title.
CREATE TABLE barcode_memory (
  code TEXT NOT NULL, title_id TEXT NOT NULL,
  category TEXT NOT NULL, name TEXT NOT NULL,
  lookup TEXT, ref TEXT,          -- where its details came from, if anywhere
  confirmed_at TEXT NOT NULL,
  PRIMARY KEY (code, title_id)
) STRICT, WITHOUT ROWID;
