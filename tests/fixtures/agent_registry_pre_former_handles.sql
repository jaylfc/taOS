-- agent_registry.db as written before former handles existed.
CREATE TABLE agent_registry (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    canonical_id        TEXT    NOT NULL UNIQUE,
    display_name        TEXT    NOT NULL DEFAULT '',
    framework           TEXT    NOT NULL DEFAULT '',
    user_id             TEXT    NOT NULL DEFAULT '',
    origin              TEXT    NOT NULL DEFAULT 'taos-deployed',
    handle              TEXT    NOT NULL DEFAULT '',
    role                TEXT,
    capabilities        TEXT    NOT NULL DEFAULT '[]',
    created_ts          TEXT    NOT NULL,
    revoked_at          TEXT,
    status              TEXT    NOT NULL DEFAULT 'active',
    sponsor_contact_id  TEXT,
    title               TEXT,
    reports_to          TEXT,
    token_min_iat       INTEGER NOT NULL DEFAULT 0,
    install_id          TEXT    NOT NULL DEFAULT '',
    bio                 TEXT    NOT NULL DEFAULT ''
);
CREATE TABLE agent_sponsorship (
    canonical_id        TEXT    NOT NULL,
    project_id          TEXT    NOT NULL,
    sponsor_contact_id  TEXT    NOT NULL,
    created_at          REAL    NOT NULL,
    PRIMARY KEY (canonical_id, project_id)
);
CREATE UNIQUE INDEX ux_agent_active_handle
    ON agent_registry(handle)
    WHERE status = 'active' AND handle != '';
-- renamed before this change: the id slug still says the old name
INSERT INTO agent_registry (canonical_id, display_name, framework, user_id, handle, created_ts)
VALUES ('old-scout-20260101-000000', 'Scout', 'hermes', 'u1', 'new-scout', '2026-01-01T00:00:00+00:00');
INSERT INTO agent_registry (canonical_id, display_name, framework, user_id, handle, created_ts)
VALUES ('helper-20260101-000001', 'Helper', 'hermes', 'u1', 'helper', '2026-01-01T00:00:01+00:00');
