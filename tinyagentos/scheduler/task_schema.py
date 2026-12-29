"""Schema and default presets for scheduled routines (tsk-phzxwl).

Fresh databases get the new columns (timezone, last_started_at) and the
task_runs table from SCHEDULER_SCHEMA. Existing databases are brought up by
the store's guarded _post_init (ALTER ... ADD COLUMN, CREATE TABLE IF NOT
EXISTS), so today's scheduler.db with the old preset rows opens unchanged:
those rows keep their commands and are shown "cannot run".

DEFAULT_PRESETS offers only commands that can actually run. The old presets
(qmd embed, qmd maintenance --cleanup, a curl health check) named commands
nobody can run; rows that already hold them stay in existing databases.
"""
from __future__ import annotations

SCHEDULER_SCHEMA = """
CREATE TABLE IF NOT EXISTS scheduled_tasks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    agent_name TEXT,
    schedule TEXT NOT NULL,
    command TEXT NOT NULL,
    description TEXT DEFAULT '',
    enabled INTEGER NOT NULL DEFAULT 1,
    last_run INTEGER,
    next_run INTEGER,
    created_at INTEGER NOT NULL,
    timezone TEXT NOT NULL DEFAULT '',
    last_started_at INTEGER
);
CREATE TABLE IF NOT EXISTS task_presets (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE,
    description TEXT DEFAULT '',
    tasks TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS task_runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    task_id INTEGER NOT NULL,
    started_at INTEGER NOT NULL,
    duration_ms INTEGER NOT NULL DEFAULT 0,
    ok INTEGER,
    reason TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS task_runs_task_idx ON task_runs (task_id, id);
"""

DEFAULT_PRESETS = [
    {
        "name": "Daily Memory Maintenance",
        "description": "Bring the memory index up to date daily",
        "tasks": [
            {"name": "Daily Embed", "schedule": "0 2 * * *", "command": "memory_index",
             "description": "Embed new content at 2am"},
        ],
    },
    {
        "name": "Backup",
        "description": "Keep automatic backups of the data directory",
        "tasks": [
            {"name": "Weekly Backup", "schedule": "0 3 * * 0", "command": "create_backup",
             "description": "Back up every Sunday at 3am"},
        ],
    },
]
