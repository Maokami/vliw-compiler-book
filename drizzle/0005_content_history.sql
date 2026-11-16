CREATE TABLE content_releases (
  source_commit TEXT PRIMARY KEY,
  object_key TEXT NOT NULL,
  revision TEXT NOT NULL,
  sequence INTEGER NOT NULL,
  published_at TEXT NOT NULL
);
--> statement-breakpoint
CREATE INDEX content_releases_revision ON content_releases(revision);
--> statement-breakpoint
CREATE TABLE content_page_versions (
  page TEXT NOT NULL,
  source_commit TEXT NOT NULL REFERENCES content_releases(source_commit),
  content_hash TEXT NOT NULL,
  title TEXT NOT NULL,
  summary TEXT NOT NULL DEFAULT '',
  feedback_json TEXT NOT NULL DEFAULT '[]',
  PRIMARY KEY(page,source_commit)
);
--> statement-breakpoint
CREATE INDEX content_page_versions_page ON content_page_versions(page);
