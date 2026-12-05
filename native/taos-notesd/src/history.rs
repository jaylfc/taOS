// SPDX-License-Identifier: AGPL-3.0-or-later
use std::path::{Path, PathBuf};

use blake3;
use chrono::{DateTime, Utc};
use hex;
use serde::{Deserialize, Serialize};
use sqlx::{sqlite::SqlitePoolOptions, Row, SqlitePool};
use tokio::fs;
use tokio::io::AsyncWriteExt;
use uuid::Uuid;

use crate::error::{Error, Result};

/// History journal entry
#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct HistoryEntry {
    pub version_id: String,
    pub note_path: PathBuf,
    pub content_hash: String,
    pub previous_hash: Option<String>,
    pub timestamp: DateTime<Utc>,
    pub author: String,
    pub device_id: String,
    pub change_type: ChangeType,
    pub base_hash: Option<String>,
}

/// Type of change
#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Eq)]
#[serde(rename_all = "snake_case")]
pub enum ChangeType {
    Create,
    Edit,
    Append,
    ExternalEdit,
    Rename,
    Delete,
}

/// History manager with journal and content-addressed blobs
pub struct History {
    pool: SqlitePool,
    blobs_dir: PathBuf,
    device_id: String,
    journal_dir: PathBuf,
}

impl History {
    /// Create a new history store
    pub async fn create(journal_dir: &Path, blobs_dir: &Path) -> Result<Self> {
        fs::create_dir_all(journal_dir).await?;
        fs::create_dir_all(blobs_dir).await?;

        let db_path = journal_dir.join("history.db");
        let db_url = format!("sqlite://{}?mode=rwc", db_path.display());

        let pool = SqlitePoolOptions::new()
            .max_connections(5)
            .connect(&db_url)
            .await?;

        // Run migrations
        sqlx::migrate!("./history_migrations").run(&pool).await?;

        let device_id = Self::get_or_create_device_id(journal_dir).await?;

        Ok(Self {
            pool,
            blobs_dir: blobs_dir.to_path_buf(),
            device_id,
            journal_dir: journal_dir.to_path_buf(),
        })
    }

    /// Open an existing history store
    pub async fn open(journal_dir: &Path, blobs_dir: &Path) -> Result<Self> {
        let db_path = journal_dir.join("history.db");
        if !db_path.exists() {
            return Self::create(journal_dir, blobs_dir).await;
        }

        let db_url = format!("sqlite://{}?mode=rwc", db_path.display());
        let pool = SqlitePoolOptions::new()
            .max_connections(5)
            .connect(&db_url)
            .await?;

        let device_id = Self::get_or_create_device_id(journal_dir).await?;

        Ok(Self {
            pool,
            blobs_dir: blobs_dir.to_path_buf(),
            device_id,
            journal_dir: journal_dir.to_path_buf(),
        })
    }

    /// Get or create device ID
    async fn get_or_create_device_id(journal_dir: &Path) -> Result<String> {
        let device_file = journal_dir.join("device_id");
        if device_file.exists() {
            let id = fs::read_to_string(&device_file).await?.trim().to_string();
            Ok(id)
        } else {
            let id = Uuid::new_v4().to_string();
            fs::write(&device_file, &id).await?;
            Ok(id)
        }
    }

    /// Record a new version in history
    pub async fn record(
        &mut self,
        note_path: &Path,
        content: &str,
        author: &str,
        base_hash: Option<&str>,
    ) -> Result<NoteVersion> {
        let content_hash = blake3::hash(content.as_bytes());
        let content_hash_hex = hex::encode(content_hash.as_bytes());

        // Store blob
        let blob_path = self.blob_path(&content_hash_hex);
        if !blob_path.exists() {
            // Create directory structure: blobs/ab/<hash>
            let prefix = &content_hash_hex[0..2];
            let blob_dir = self.blobs_dir.join(prefix);
            fs::create_dir_all(&blob_dir).await?;
            fs::write(&blob_path, content).await?;
        }

        // Get previous hash for this note
        let previous_hash = self.get_latest_hash(note_path).await?;

        let version_id = Uuid::new_v4().to_string();
        let timestamp = Utc::now();

        // Determine change type
        let change_type = if previous_hash.is_none() {
            ChangeType::Create
        } else if base_hash.is_some() {
            ChangeType::Edit
        } else {
            ChangeType::Append
        };

        // Insert into journal
        sqlx::query(
            r#"
            INSERT INTO history (version_id, note_path, content_hash, previous_hash, timestamp, author, device_id, change_type, base_hash)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            "#,
        )
        .bind(&version_id)
        .bind(note_path.to_string_lossy().to_string())
        .bind(&content_hash_hex)
        .bind(&previous_hash)
        .bind(&timestamp)
        .bind(author)
        .bind(&self.device_id)
        .bind(change_type.as_str())
        .bind(base_hash)
        .execute(&self.pool)
        .await?;

        // Also write to monthly journal file for durability
        self.append_to_monthly_journal(&HistoryEntry {
            version_id: version_id.clone(),
            note_path: note_path.to_path_buf(),
            content_hash: content_hash_hex.clone(),
            previous_hash: previous_hash.clone(),
            timestamp,
            author: author.to_string(),
            device_id: self.device_id.clone(),
            change_type: change_type.clone(),
            base_hash: base_hash.map(|s| s.to_string()),
        })
        .await?;

        Ok(NoteVersion {
            version_id,
            content_hash: content_hash_hex,
            timestamp,
            author: author.to_string(),
        })
    }

    /// Record an external edit (detected by watcher)
    pub async fn record_external_edit(&mut self, note_path: &Path, content: &str) -> Result<NoteVersion> {
        let content_hash = blake3::hash(content.as_bytes());
        let content_hash_hex = hex::encode(content_hash.as_bytes());

        // Store blob
        let blob_path = self.blob_path(&content_hash_hex);
        if !blob_path.exists() {
            let prefix = &content_hash_hex[0..2];
            let blob_dir = self.blobs_dir.join(prefix);
            fs::create_dir_all(&blob_dir).await?;
            fs::write(&blob_path, content).await?;
        }

        let previous_hash = self.get_latest_hash(note_path).await?;
        let version_id = Uuid::new_v4().to_string();
        let timestamp = Utc::now();

        sqlx::query(
            r#"
            INSERT INTO history (version_id, note_path, content_hash, previous_hash, timestamp, author, device_id, change_type, base_hash)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            "#,
        )
        .bind(&version_id)
        .bind(note_path.to_string_lossy().to_string())
        .bind(&content_hash_hex)
        .bind(&previous_hash)
        .bind(&timestamp)
        .bind("another app")
        .bind(&self.device_id)
        .bind(ChangeType::ExternalEdit.as_str())
        .bind(None::<String>)
        .execute(&self.pool)
        .await?;

        self.append_to_monthly_journal(&HistoryEntry {
            version_id: version_id.clone(),
            note_path: note_path.to_path_buf(),
            content_hash: content_hash_hex.clone(),
            previous_hash,
            timestamp,
            author: "another app".to_string(),
            device_id: self.device_id.clone(),
            change_type: ChangeType::ExternalEdit,
            base_hash: None,
        })
        .await?;

        Ok(NoteVersion {
            version_id,
            content_hash: content_hash_hex,
            timestamp,
            author: "another app".to_string(),
        })
    }

    /// Get latest content hash for a note
    async fn get_latest_hash(&self, note_path: &Path) -> Result<Option<String>> {
        let row = sqlx::query(
            "SELECT content_hash FROM history WHERE note_path = ? ORDER BY timestamp DESC LIMIT 1",
        )
        .bind(note_path.to_string_lossy().to_string())
        .fetch_optional(&self.pool)
        .await?;

        Ok(row.map(|r| r.get("content_hash")))
    }

    /// Get blob path for a content hash
    fn blob_path(&self, hash: &str) -> PathBuf {
        let prefix = &hash[0..2];
        self.blobs_dir.join(prefix).join(hash)
    }

    /// Append to monthly journal file
    async fn append_to_monthly_journal(&self, entry: &HistoryEntry) -> Result<()> {
        let now = Utc::now();
        let month_str = now.format("%Y-%m").to_string();
        let journal_file = self.journal_dir.join(self.device_id.clone()).join(format!("{}.jsonl", month_str));

        fs::create_dir_all(journal_file.parent().unwrap()).await?;
        let line = serde_json::to_string(entry)? + "\n";
        fs::OpenOptions::new().create(true).append(true).open(&journal_file).await?.write_all(line.as_bytes()).await?;

        Ok(())
    }

    /// Get history for a note
    pub async fn get_note_history(&self, note_path: &Path) -> Result<Vec<HistoryEntry>> {
        let rows = sqlx::query(
            r#"
            SELECT version_id, note_path, content_hash, previous_hash, timestamp, author, device_id, change_type, base_hash
            FROM history
            WHERE note_path = ?
            ORDER BY timestamp ASC
            "#,
        )
        .bind(note_path.to_string_lossy().to_string())
        .fetch_all(&self.pool)
        .await?;

        let mut entries = Vec::new();
        for row in rows {
            entries.push(HistoryEntry {
                version_id: row.get("version_id"),
                note_path: PathBuf::from(row.get::<String, _>("note_path")),
                content_hash: row.get("content_hash"),
                previous_hash: row.get("previous_hash"),
                timestamp: row.get("timestamp"),
                author: row.get("author"),
                device_id: row.get("device_id"),
                change_type: ChangeType::from_str(row.get("change_type")),
                base_hash: row.get("base_hash"),
            });
        }

        Ok(entries)
    }

    /// Get blob content by hash
    pub async fn get_blob(&self, hash: &str) -> Result<Option<String>> {
        let path = self.blob_path(hash);
        if path.exists() {
            let content = fs::read_to_string(&path).await?;
            Ok(Some(content))
        } else {
            Ok(None)
        }
    }

    /// Get device ID
    pub fn device_id(&self) -> &str {
        &self.device_id
    }
}

/// Note version returned from save operations
#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct NoteVersion {
    pub version_id: String,
    pub content_hash: String,
    pub timestamp: DateTime<Utc>,
    pub author: String,
}

impl ChangeType {
    pub fn as_str(&self) -> &'static str {
        match self {
            ChangeType::Create => "create",
            ChangeType::Edit => "edit",
            ChangeType::Append => "append",
            ChangeType::ExternalEdit => "external_edit",
            ChangeType::Rename => "rename",
            ChangeType::Delete => "delete",
        }
    }

    fn from_str(s: &str) -> Self {
        match s {
            "create" => ChangeType::Create,
            "edit" => ChangeType::Edit,
            "append" => ChangeType::Append,
            "external_edit" => ChangeType::ExternalEdit,
            "rename" => ChangeType::Rename,
            "delete" => ChangeType::Delete,
            _ => ChangeType::Edit,
        }
    }
}
