CREATE TABLE github_accounts (
  github_id TEXT PRIMARY KEY,
  author_id TEXT NOT NULL UNIQUE,
  name TEXT NOT NULL,
  login TEXT NOT NULL
);
--> statement-breakpoint
CREATE TABLE github_authors (
  author_id TEXT PRIMARY KEY,
  github_id TEXT NOT NULL REFERENCES github_accounts(github_id)
);
--> statement-breakpoint
CREATE INDEX github_authors_account ON github_authors(github_id);
--> statement-breakpoint
ALTER TABLE sessions ADD COLUMN github_id TEXT REFERENCES github_accounts(github_id);
--> statement-breakpoint
CREATE INDEX sessions_account ON sessions(github_id);
--> statement-breakpoint
CREATE TABLE github_oauth_attempts (
  state_hash TEXT PRIMARY KEY,
  browser_hash TEXT NOT NULL,
  verifier TEXT NOT NULL,
  session_hash TEXT,
  author_id TEXT,
  return_to TEXT NOT NULL,
  expires_at INTEGER NOT NULL
);
--> statement-breakpoint
CREATE INDEX github_oauth_expiry ON github_oauth_attempts(expires_at);
