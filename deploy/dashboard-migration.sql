-- Run as cg_owner on an existing installation before upgrading the service.
\set ON_ERROR_STOP on
BEGIN;
ALTER TABLE cg_notes ADD COLUMN IF NOT EXISTS category text NOT NULL DEFAULT 'Uncategorised';
ALTER TABLE cg_notes ADD COLUMN IF NOT EXISTS review_by text;
ALTER TABLE cg_notes ADD COLUMN IF NOT EXISTS reviewed_at double precision;
ALTER TABLE cg_notes ADD COLUMN IF NOT EXISTS revision integer NOT NULL DEFAULT 0;
CREATE INDEX IF NOT EXISTS cg_notes_time ON cg_notes(happened_at DESC,id DESC);
-- Restore attribution for retained reviews when an audit entry exists.
UPDATE cg_notes n SET review_by=a.username, reviewed_at=extract(epoch FROM a.at)
FROM (SELECT DISTINCT ON (note_id) note_id, username, at FROM cg_audit
      WHERE action LIKE 'reviewed as %' ORDER BY note_id,id DESC) a
WHERE n.id=a.note_id AND n.outcome IS NOT NULL AND n.review_by IS NULL;
GRANT UPDATE(outcome,expires_at,review_by,reviewed_at,revision) ON cg_notes TO cg_service;
COMMIT;
