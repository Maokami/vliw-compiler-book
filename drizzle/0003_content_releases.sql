CREATE TABLE content_state (
  id TEXT PRIMARY KEY,
  object_key TEXT NOT NULL,
  source_commit TEXT NOT NULL,
  revision TEXT NOT NULL,
  sequence INTEGER NOT NULL,
  published_at TEXT NOT NULL
);
