CREATE TABLE IF NOT EXISTS cg_users (
    username text PRIMARY KEY CHECK (username <> 'system'),
    role text NOT NULL CHECK (role IN ('admin','teacher')),
    salt bytea NOT NULL, password_hash bytea NOT NULL
);
CREATE TABLE IF NOT EXISTS cg_sessions (
    digest bytea PRIMARY KEY,
    username text NOT NULL REFERENCES cg_users ON DELETE CASCADE,
    expires_at timestamptz NOT NULL
);
CREATE TABLE IF NOT EXISTS cg_settings (
    singleton boolean PRIMARY KEY DEFAULT true CHECK (singleton),
    retention_days integer NOT NULL DEFAULT 30 CHECK (retention_days BETWEEN 1 AND 365),
    min_level text NOT NULL DEFAULT 'review' CHECK (min_level IN ('review','high')),
    key_check bytea NOT NULL
);
-- Replay protection survives evidence deletion, including across a restart.
CREATE TABLE IF NOT EXISTS cg_seen (
    event_id text PRIMARY KEY,
    forget_after timestamptz NOT NULL DEFAULT now() + interval '1 day'
);
CREATE TABLE IF NOT EXISTS cg_notes (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    event_id text UNIQUE NOT NULL REFERENCES cg_seen,
    happened_at double precision NOT NULL,
    expires_at timestamptz NOT NULL,
    device text NOT NULL,
    level text NOT NULL CHECK (level IN ('review','high')),
    outcome text CHECK (outcome IN ('real','harmless','unsure')),
    details bytea NOT NULL, audio bytea NOT NULL
);
CREATE INDEX IF NOT EXISTS cg_notes_expiry ON cg_notes (expires_at);
-- Keep a pseudonymous actor and numeric note ID after deletion. Never log audio or text.
CREATE TABLE IF NOT EXISTS cg_audit (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    at timestamptz NOT NULL DEFAULT clock_timestamp(),
    username text NOT NULL, action text NOT NULL, note_id bigint
);
CREATE OR REPLACE FUNCTION cg_reject_audit_change() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'Append-only audit';
END;
$$;
CREATE OR REPLACE TRIGGER cg_immutable
    BEFORE UPDATE OR DELETE OR TRUNCATE ON cg_audit
    FOR EACH STATEMENT EXECUTE FUNCTION cg_reject_audit_change();
-- Dashboard metadata is deliberately limited to non-transcript fields.
ALTER TABLE cg_notes ADD COLUMN IF NOT EXISTS category text NOT NULL DEFAULT 'Uncategorised';
ALTER TABLE cg_notes ADD COLUMN IF NOT EXISTS review_by text;
ALTER TABLE cg_notes ADD COLUMN IF NOT EXISTS reviewed_at double precision;
ALTER TABLE cg_notes ADD COLUMN IF NOT EXISTS revision integer NOT NULL DEFAULT 0;
CREATE INDEX IF NOT EXISTS cg_notes_time ON cg_notes(happened_at DESC,id DESC);
