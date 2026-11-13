CREATE TABLE threads (
  id TEXT PRIMARY KEY,
  page TEXT NOT NULL,
  revision TEXT NOT NULL,
  anchor TEXT NOT NULL,
  kind TEXT NOT NULL CHECK(kind IN ('comment', 'proposal')),
  body TEXT NOT NULL,
  replacement TEXT,
  status TEXT NOT NULL DEFAULT 'open' CHECK(status IN ('open', 'resolved', 'accepted', 'rejected')),
  author_id TEXT NOT NULL,
  author_name TEXT NOT NULL,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);
--> statement-breakpoint
CREATE INDEX threads_page ON threads(page, created_at);
--> statement-breakpoint
CREATE TABLE replies (
  id TEXT PRIMARY KEY,
  thread_id TEXT NOT NULL REFERENCES threads(id),
  body TEXT NOT NULL,
  author_id TEXT NOT NULL,
  author_name TEXT NOT NULL,
  created_at TEXT NOT NULL
);
--> statement-breakpoint
CREATE INDEX replies_thread ON replies(thread_id, created_at);
--> statement-breakpoint
CREATE TABLE usage (
  key TEXT PRIMARY KEY,
  count INTEGER NOT NULL DEFAULT 0
);
