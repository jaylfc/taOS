// SPDX-License-Identifier: AGPL-3.0-or-later
use std::collections::HashMap;
use std::path::{Path, PathBuf};
use std::sync::Arc;

use chrono::{DateTime, Utc};
use sqlx::{sqlite::SqlitePoolOptions, Row, SqlitePool};
use tokio::fs;
use walkdir::WalkDir;

use crate::error::{Error, Result};
use crate::parser::{parse_note, Note};

/// SQLite index for notes with full-text search
pub struct Index {
    pool: SqlitePool,
    vault_id: uuid::Uuid,
    vault_root: PathBuf,
}

impl Index {
    /// Create a new index database
    pub async fn create(cache_dir: &Path, vault_id: &uuid::Uuid) -> Result<Self> {
        fs::create_dir_all(cache_dir).await?;
        let db_path = cache_dir.join("index.db");
        let db_url = format!("sqlite://{}?mode=rwc", db_path.display());

        let pool = SqlitePoolOptions::new()
            .max_connections(5)
            .connect(&db_url)
            .await?;

        // Run migrations
        sqlx::migrate!("./migrations").run(&pool).await?;

        let index = Self {
            pool,
            vault_id: *vault_id,
            vault_root: PathBuf::new(),
        };

        Ok(index)
    }

    /// Open an existing index database
    pub async fn open(cache_dir: &Path, vault_id: &uuid::Uuid) -> Result<Self> {
        let db_path = cache_dir.join("index.db");
        if !db_path.exists() {
            return Self::create(cache_dir, vault_id).await;
        }

        let db_url = format!("sqlite://{}?mode=rwc", db_path.display());
        let pool = SqlitePoolOptions::new()
            .max_connections(5)
            .connect(&db_url)
            .await?;

        Ok(Self {
            pool,
            vault_id: *vault_id,
            vault_root: PathBuf::new(),
        })
    }

    /// Set the vault root for rebuilding
    pub fn set_vault_root(&mut self, root: PathBuf) {
        self.vault_root = root;
    }

    /// Update a note in the index
    pub async fn update_note(&mut self, path: &Path, content: &str) -> Result<()> {
        let rel_path = path.strip_prefix(&self.vault_root).unwrap_or(path);
        let note = parse_note(content, path)?;
        let now = Utc::now();

        // Compute content hash
        let content_hash = blake3::hash(content.as_bytes());
        let content_hash_hex = hex::encode(content_hash.as_bytes());

        // Compute title
        let title = note.front_matter.title.clone().unwrap_or_else(|| {
            rel_path.file_stem().unwrap_or_default().to_string_lossy().into_owned()
        });

        // Upsert note
        sqlx::query(
            r#"
            INSERT INTO notes (vault_id, path, title, content, content_hash, front_matter, tags, word_count, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(vault_id, path) DO UPDATE SET
                title = excluded.title,
                content = excluded.content,
                content_hash = excluded.content_hash,
                front_matter = excluded.front_matter,
                tags = excluded.tags,
                word_count = excluded.word_count,
                updated_at = excluded.updated_at
            "#,
        )
        .bind(self.vault_id.to_string())
        .bind(rel_path.to_string_lossy().to_string())
        .bind(&title)
        .bind(content)
        .bind(&content_hash_hex)
        .bind(serde_json::to_string(&note.front_matter)?)
        .bind(note.tags.join(","))
        .bind(content.split_whitespace().count() as i64)
        .bind(now)
        .bind(now)
        .execute(&self.pool)
        .await?;

        // Update headings
        sqlx::query("DELETE FROM headings WHERE vault_id = ? AND note_path = ?")
            .bind(self.vault_id.to_string())
            .bind(rel_path.to_string_lossy().to_string())
            .execute(&self.pool)
            .await?;

        for heading in &note.headings {
            sqlx::query(
                r#"
                INSERT INTO headings (vault_id, note_path, level, text, start_offset, end_offset)
                VALUES (?, ?, ?, ?, ?, ?)
                "#,
            )
            .bind(self.vault_id.to_string())
            .bind(rel_path.to_string_lossy().to_string())
            .bind(heading.level as i64)
            .bind(&heading.text)
            .bind(heading.start_offset as i64)
            .bind(heading.end_offset as i64)
            .execute(&self.pool)
            .await?;
        }

        // Update links
        sqlx::query("DELETE FROM links WHERE vault_id = ? AND source_path = ?")
            .bind(self.vault_id.to_string())
            .bind(rel_path.to_string_lossy().to_string())
            .execute(&self.pool)
            .await?;

        for link in &note.links {
            sqlx::query(
                r#"
                INSERT INTO links (vault_id, source_path, target, display, is_embed, start_offset, end_offset)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                "#,
            )
            .bind(self.vault_id.to_string())
            .bind(rel_path.to_string_lossy().to_string())
            .bind(&link.target)
            .bind(&link.display)
            .bind(link.is_embed)
            .bind(link.start_offset as i64)
            .bind(link.end_offset as i64)
            .execute(&self.pool)
            .await?;
        }

        // Update tasks
        sqlx::query("DELETE FROM tasks WHERE vault_id = ? AND note_path = ?")
            .bind(self.vault_id.to_string())
            .bind(rel_path.to_string_lossy().to_string())
            .execute(&self.pool)
            .await?;

        for task in &note.tasks {
            sqlx::query(
                r#"
                INSERT INTO tasks (vault_id, note_path, text, done, due, line_number, start_offset, end_offset)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                "#,
            )
            .bind(self.vault_id.to_string())
            .bind(rel_path.to_string_lossy().to_string())
            .bind(&task.text)
            .bind(task.done)
            .bind(task.due.map(|d| d.to_rfc3339()))
            .bind(task.line_number as i64)
            .bind(task.start_offset as i64)
            .bind(task.end_offset as i64)
            .execute(&self.pool)
            .await?;
        }

        Ok(())
    }

    /// Remove a note from the index
    pub async fn remove_note(&mut self, path: &Path) -> Result<()> {
        let rel_path = path.strip_prefix(&self.vault_root).unwrap_or(path);
        sqlx::query("DELETE FROM notes WHERE vault_id = ? AND path = ?")
            .bind(self.vault_id.to_string())
            .bind(rel_path.to_string_lossy().to_string())
            .execute(&self.pool)
            .await?;
        Ok(())
    }

    /// List all notes
    pub async fn list_all(&self) -> Result<Vec<NoteInfo>> {
        let rows = sqlx::query(
            r#"
            SELECT path, title, created_at, updated_at, tags, word_count
            FROM notes
            WHERE vault_id = ?
            ORDER BY updated_at DESC
            "#,
        )
        .bind(self.vault_id.to_string())
        .fetch_all(&self.pool)
        .await?;

        let mut notes = Vec::new();
        for row in rows {
            let tags_str: String = row.get("tags");
            let tags = if tags_str.is_empty() {
                Vec::new()
            } else {
                tags_str.split(',').map(|s| s.to_string()).collect()
            };

            notes.push(NoteInfo {
                path: PathBuf::from(row.get::<String, _>("path")),
                title: row.get("title"),
                created_at: row.get("created_at"),
                updated_at: row.get("updated_at"),
                tags,
                word_count: row.get::<i64, _>("word_count") as usize,
            });
        }

        Ok(notes)
    }

    /// Full-text search
    pub async fn search(&self, query: &str, limit: usize) -> Result<Vec<SearchResult>> {
        let rows = sqlx::query(
            r#"
            SELECT path, title, content, tags, updated_at,
                   snippet(notes_fts, 1, '<mark>', '</mark>', '...', 32) as snippet
            FROM notes_fts
            WHERE vault_id = ? AND notes_fts MATCH ?
            ORDER BY rank
            LIMIT ?
            "#,
        )
        .bind(self.vault_id.to_string())
        .bind(query)
        .bind(limit as i64)
        .fetch_all(&self.pool)
        .await?;

        let mut results = Vec::new();
        for row in rows {
            let tags_str: String = row.get("tags");
            let tags = if tags_str.is_empty() {
                Vec::new()
            } else {
                tags_str.split(',').map(|s| s.to_string()).collect()
            };

            results.push(SearchResult {
                path: PathBuf::from(row.get::<String, _>("path")),
                title: row.get("title"),
                snippet: row.get("snippet"),
                tags,
                updated_at: row.get("updated_at"),
            });
        }

        Ok(results)
    }

    /// Rebuild index from files
    pub async fn rebuild_from_files(&mut self, vault_root: &Path) -> Result<()> {
        self.vault_root = vault_root.to_path_buf();

        // Clear existing data for this vault
        sqlx::query("DELETE FROM notes WHERE vault_id = ?")
            .bind(self.vault_id.to_string())
            .execute(&self.pool)
            .await?;
        sqlx::query("DELETE FROM headings WHERE vault_id = ?")
            .bind(self.vault_id.to_string())
            .execute(&self.pool)
            .await?;
        sqlx::query("DELETE FROM links WHERE vault_id = ?")
            .bind(self.vault_id.to_string())
            .execute(&self.pool)
            .await?;
        sqlx::query("DELETE FROM tasks WHERE vault_id = ?")
            .bind(self.vault_id.to_string())
            .execute(&self.pool)
            .await?;

        // Walk the vault and index all .md files
        for entry in WalkDir::new(vault_root).into_iter().filter_map(|e| e.ok()) {
            let path = entry.path();
            if path.extension().and_then(|s| s.to_str()) == Some("md") {
                // Skip .taos directory
                if path.components().any(|c| c.as_os_str() == ".taos") {
                    continue;
                }

                let content = fs::read_to_string(path).await?;
                self.update_note(path, &content).await?;
            }
        }

        Ok(())
    }

    /// Get note count
    pub async fn count(&self) -> Result<usize> {
        let row = sqlx::query("SELECT COUNT(*) as count FROM notes WHERE vault_id = ?")
            .bind(self.vault_id.to_string())
            .fetch_one(&self.pool)
            .await?;
        Ok(row.get::<i64, _>("count") as usize)
    }
}

/// Note info for listings
#[derive(Debug, Clone, serde::Serialize, serde::Deserialize)]
pub struct NoteInfo {
    pub path: PathBuf,
    pub title: String,
    pub created_at: DateTime<Utc>,
    pub updated_at: DateTime<Utc>,
    pub tags: Vec<String>,
    pub word_count: usize,
}

/// Search result with snippet
#[derive(Debug, Clone, serde::Serialize, serde::Deserialize)]
pub struct SearchResult {
    pub path: PathBuf,
    pub title: String,
    pub snippet: String,
    pub tags: Vec<String>,
    pub updated_at: DateTime<Utc>,
}
