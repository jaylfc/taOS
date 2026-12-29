BEGIN TRANSACTION;
CREATE TABLE project_tasks (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL,
    parent_task_id TEXT,
    title TEXT NOT NULL,
    body TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'open',
    priority INTEGER NOT NULL DEFAULT 0,
    labels TEXT NOT NULL DEFAULT '[]',
    assignee_id TEXT,
    element_id TEXT,
    claimed_by TEXT,
    claimed_at REAL,
    closed_at REAL,
    closed_by TEXT,
    close_reason TEXT,
    created_by TEXT NOT NULL,
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL,
    status_note TEXT NOT NULL DEFAULT '',
    status_note_at REAL
);
INSERT INTO "project_tasks" VALUES('tsk-ldzqdk','prj-old',NULL,'Order boxes','forty','open',0,'["claimable"]',NULL,NULL,NULL,NULL,NULL,NULL,NULL,'u1',1.79847017836001181e+09,1.79847017836001181e+09,'',NULL);
INSERT INTO "project_tasks" VALUES('tsk-373hjq','prj-old',NULL,'Write the order form','','claimed',0,'[]',NULL,NULL,'agent-1',1.79847017836140203e+09,NULL,NULL,NULL,'u1',1.79847017836058235e+09,1.79847017836285853e+09,'Half done',1.79847017836285853e+09);
INSERT INTO "project_tasks" VALUES('tsk-xrs3eg','prj-old',NULL,'Ten test orders','','closed',0,'[]',NULL,NULL,NULL,NULL,1.79847017836188912e+09,'u1','done','u1',1.79847017836100625e+09,1.79847017836188912e+09,'',NULL);
CREATE TABLE task_checklist_items (
    id TEXT PRIMARY KEY,
    task_id TEXT NOT NULL REFERENCES project_tasks(id),
    text TEXT NOT NULL DEFAULT '',
    done INTEGER NOT NULL DEFAULT 0,
    verified INTEGER NOT NULL DEFAULT 0,
    reported INTEGER NOT NULL DEFAULT 0,
    archived INTEGER NOT NULL DEFAULT 0,
    created_by TEXT NOT NULL,
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL
);
CREATE TABLE task_comments (
    id TEXT PRIMARY KEY,
    task_id TEXT NOT NULL,
    author_id TEXT NOT NULL,
    body TEXT NOT NULL DEFAULT '',
    replies_to_comment_id TEXT,
    created_at REAL NOT NULL
);
INSERT INTO "task_comments" VALUES('cmt-uqd4ao','tsk-373hjq','u1','keep it short',NULL,1.79847017836239433e+09);
CREATE TABLE task_relationships (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL,
    from_task_id TEXT NOT NULL,
    to_task_id TEXT NOT NULL,
    kind TEXT NOT NULL,
    created_by TEXT NOT NULL,
    created_at REAL NOT NULL,
    UNIQUE (from_task_id, to_task_id, kind)
);
CREATE INDEX idx_tasks_project ON project_tasks(project_id, status);
CREATE INDEX idx_tasks_parent ON project_tasks(parent_task_id);
CREATE INDEX idx_rel_from ON task_relationships(from_task_id);
CREATE INDEX idx_rel_to ON task_relationships(to_task_id);
CREATE INDEX idx_comments_task ON task_comments(task_id, created_at);
CREATE INDEX idx_checklist_task
  ON task_checklist_items(task_id, archived, done);
CREATE TRIGGER task_status_line_ends_with_claim
AFTER UPDATE OF status, claimed_by ON project_tasks
WHEN OLD.status IS NOT NEW.status OR OLD.claimed_by IS NOT NEW.claimed_by
BEGIN
    UPDATE project_tasks SET status_note = '', status_note_at = NULL WHERE id = NEW.id;
END;
CREATE INDEX idx_tasks_element ON project_tasks(project_id, element_id);
CREATE VIEW ready_tasks AS SELECT t.* FROM project_tasks t WHERE t.status = 'open' AND t.claimed_by IS NULL AND NOT EXISTS (SELECT 1 FROM task_relationships r JOIN project_tasks bt ON bt.id = r.to_task_id WHERE r.from_task_id = t.id AND r.kind = 'blocks' AND bt.status NOT IN ('closed', 'cancelled')) AND NOT EXISTS (SELECT 1 FROM json_each(t.labels) je JOIN project_tasks bt ON 'blocked-on:' || bt.id = je.value AND bt.project_id = t.project_id WHERE bt.status NOT IN ('closed', 'cancelled'));
COMMIT;
