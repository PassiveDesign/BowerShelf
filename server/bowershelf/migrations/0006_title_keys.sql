-- What a title can be recognised by, for finding possible duplicates. Barcodes have their own table.
CREATE TABLE title_keys (
  title_id TEXT NOT NULL REFERENCES titles(id), key TEXT NOT NULL,
  PRIMARY KEY (title_id, key)
) STRICT, WITHOUT ROWID;
CREATE INDEX title_keys_key ON title_keys(key);
