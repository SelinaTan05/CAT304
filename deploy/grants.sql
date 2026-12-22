REVOKE CREATE ON SCHEMA public FROM PUBLIC;
GRANT USAGE ON SCHEMA public TO cg_service;
GRANT SELECT ON cg_users, cg_settings TO cg_service;
GRANT UPDATE(retention_days,min_level) ON cg_settings TO cg_service;
GRANT SELECT, INSERT, DELETE ON cg_sessions, cg_seen, cg_notes TO cg_service;
GRANT UPDATE(outcome,expires_at,review_by,reviewed_at,revision) ON cg_notes TO cg_service;
GRANT SELECT, INSERT ON cg_audit TO cg_service;
