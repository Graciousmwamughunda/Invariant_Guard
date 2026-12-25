ALTER TABLE migration_events ADD COLUMN payload JSONB NOT NULL DEFAULT '{}'::jsonb;

