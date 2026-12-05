-- Initial schema for taos-notesd history journal

CREATE TABLE history (
    version_id TEXT PRIMARY KEY,
    note_path TEXT NOT NULL,
    content_hash TEXT NOT NULL,
    previous_hash TEXT,
    timestamp TEXT NOT NULL,
    author TEXT NOT NULL,
    device_id TEXT NOT NULL,
    change_type TEXT NOT NULL,
    base_hash TEXT
);

CREATE INDEX idx_history_note_path ON history(note_path);
CREATE INDEX idx_history_timestamp ON history(timestamp);
CREATE INDEX idx_history_device ON history(device_id);

-- Schema version
CREATE TABLE schema_version (
    version INTEGER NOT NULL,
    applied_at TEXT NOT NULL DEFAULT (datetime('now'))
);

INSERT INTO schema_version (version) VALUES (1);
