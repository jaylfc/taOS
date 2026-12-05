-- Initial schema for taos-notesd index

-- Notes table with full-text search virtual table
CREATE TABLE notes (
    vault_id TEXT NOT NULL,
    path TEXT NOT NULL,
    title TEXT NOT NULL,
    content TEXT NOT NULL,
    content_hash TEXT NOT NULL,
    front_matter TEXT NOT NULL,
    tags TEXT NOT NULL DEFAULT '',
    word_count INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    PRIMARY KEY (vault_id, path)
);

-- Full-text search virtual table
CREATE VIRTUAL TABLE notes_fts USING fts5(
    vault_id UNINDEXED,
    path UNINDEXED,
    title,
    content,
    tags,
    content='notes',
    content_rowid='rowid'
);

-- Triggers to keep FTS in sync
CREATE TRIGGER notes_ai AFTER INSERT ON notes BEGIN
    INSERT INTO notes_fts (rowid, vault_id, path, title, content, tags)
    VALUES (new.rowid, new.vault_id, new.path, new.title, new.content, new.tags);
END;

CREATE TRIGGER notes_ad AFTER DELETE ON notes BEGIN
    INSERT INTO notes_fts (notes_fts, rowid, vault_id, path, title, content, tags)
    VALUES ('delete', old.rowid, old.vault_id, old.path, old.title, old.content, old.tags);
END;

CREATE TRIGGER notes_au AFTER UPDATE ON notes BEGIN
    INSERT INTO notes_fts (notes_fts, rowid, vault_id, path, title, content, tags)
    VALUES ('delete', old.rowid, old.vault_id, old.path, old.title, old.content, old.tags);
    INSERT INTO notes_fts (rowid, vault_id, path, title, content, tags)
    VALUES (new.rowid, new.vault_id, new.path, new.title, new.content, new.tags);
END;

-- Headings table
CREATE TABLE headings (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    vault_id TEXT NOT NULL,
    note_path TEXT NOT NULL,
    level INTEGER NOT NULL,
    text TEXT NOT NULL,
    start_offset INTEGER NOT NULL,
    end_offset INTEGER NOT NULL
);

CREATE INDEX idx_headings_vault_path ON headings(vault_id, note_path);

-- Links table
CREATE TABLE links (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    vault_id TEXT NOT NULL,
    source_path TEXT NOT NULL,
    target TEXT NOT NULL,
    display TEXT,
    is_embed BOOLEAN NOT NULL DEFAULT 0,
    start_offset INTEGER NOT NULL,
    end_offset INTEGER NOT NULL
);

CREATE INDEX idx_links_vault_source ON links(vault_id, source_path);
CREATE INDEX idx_links_vault_target ON links(vault_id, target);

-- Tasks table
CREATE TABLE tasks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    vault_id TEXT NOT NULL,
    note_path TEXT NOT NULL,
    text TEXT NOT NULL,
    done BOOLEAN NOT NULL DEFAULT 0,
    due TEXT,
    line_number INTEGER NOT NULL,
    start_offset INTEGER NOT NULL,
    end_offset INTEGER NOT NULL
);

CREATE INDEX idx_tasks_vault_path ON tasks(vault_id, note_path);
CREATE INDEX idx_tasks_vault_done ON tasks(vault_id, done);

-- Schema version
CREATE TABLE schema_version (
    version INTEGER NOT NULL,
    applied_at TEXT NOT NULL DEFAULT (datetime('now'))
);

INSERT INTO schema_version (version) VALUES (1);
