ALTER TABLE threads ADD COLUMN deleted_at TEXT;
--> statement-breakpoint
ALTER TABLE replies ADD COLUMN deleted_at TEXT;
--> statement-breakpoint
ALTER TABLE replies ADD COLUMN updated_at TEXT;
