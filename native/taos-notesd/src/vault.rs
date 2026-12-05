// SPDX-License-Identifier: AGPL-3.0-or-later
use std::path::{Path, PathBuf};
use std::sync::Arc;

use chrono::{DateTime, Utc};
use directories::ProjectDirs;
use serde::{Deserialize, Serialize};
use tokio::fs;
use tokio::sync::RwLock;
use uuid::Uuid;

use crate::error::{Error, Result};
use crate::history::{History, HistoryEntry, NoteVersion as HistoryNoteVersion};
use crate::index::{Index, NoteInfo as IndexNoteInfo};
use crate::parser::{parse_note, Note};
use crate::watcher::Watcher;

/// Vault configuration stored in .taos/vault.json
#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct VaultConfig {
    pub id: Uuid,
    pub name: String,
    pub format_version: u32,
    pub created_at: DateTime<Utc>,
    pub settings: VaultSettings,
}

/// User-configurable vault settings
#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct VaultSettings {
    pub default_vault: bool,
    pub auto_index: bool,
    pub history_retention_days: u32,
}

/// A notes vault - a directory of markdown files with .taos metadata
pub struct Vault {
    pub root: PathBuf,
    pub config: VaultConfig,
    pub taos_dir: PathBuf,
    pub attachments_dir: PathBuf,
    pub history_dir: PathBuf,
    pub blobs_dir: PathBuf,
    pub migration_dir: PathBuf,
    pub index: Arc<RwLock<Index>>,
    pub history: Arc<RwLock<History>>,
    pub watcher: Option<Watcher>,
}

impl Vault {
    /// Default vault path: ~/Notes
    pub fn default_path() -> PathBuf {
        dirs::home_dir()
            .unwrap_or_else(|| PathBuf::from("."))
            .join("Notes")
    }

    /// Cache directory for index: ~/.cache/taos/notes/<vault_id>/
    pub fn cache_dir(vault_id: &Uuid) -> PathBuf {
        if let Some(proj_dirs) = ProjectDirs::from("com", "taos", "taos-notesd") {
            proj_dirs.cache_dir().join("notes").join(vault_id.to_string())
        } else {
            PathBuf::from(".cache")
                .join("taos")
                .join("notes")
                .join(vault_id.to_string())
        }
    }

    /// Open an existing vault
    pub async fn open(path: impl AsRef<Path>) -> Result<Self> {
        let root = path.as_ref().canonicalize().map_err(|_| Error::VaultNotFound {
            path: path.as_ref().to_path_buf(),
        })?;

        let taos_dir = root.join(".taos");
        if !taos_dir.exists() {
            return Err(Error::InvalidVault {
                reason: ".taos directory not found".to_string(),
            });
        }

        let config_path = taos_dir.join("vault.json");
        let config_content = fs::read_to_string(&config_path).await?;
        let config: VaultConfig = serde_json::from_str(&config_content)?;

        let attachments_dir = root.join("attachments");
        let history_dir = taos_dir.join("history");
        let blobs_dir = taos_dir.join("blobs");
        let migration_dir = taos_dir.join("migration");

        // Create subdirectories if they don't exist
        fs::create_dir_all(&attachments_dir).await?;
        fs::create_dir_all(&history_dir).await?;
        fs::create_dir_all(&blobs_dir).await?;
        fs::create_dir_all(&migration_dir).await?;

        // Initialize index in cache directory
        let cache_dir = Self::cache_dir(&config.id);
        fs::create_dir_all(&cache_dir).await?;
        let mut index = Index::open(&cache_dir, &config.id).await?;
        index.set_vault_root(root.clone());

        // Initialize history
        let history = History::open(&history_dir, &blobs_dir).await?;

        Ok(Self {
            root: root.clone(),
            config,
            taos_dir,
            attachments_dir,
            history_dir,
            blobs_dir,
            migration_dir,
            index: Arc::new(RwLock::new(index)),
            history: Arc::new(RwLock::new(history)),
            watcher: None,
        })
    }

    /// Create a new vault at the given path
    pub async fn create(path: impl AsRef<Path>, name: Option<String>) -> Result<Self> {
        let root = path.as_ref().to_path_buf();

        if root.exists() {
            return Err(Error::VaultAlreadyExists {
                path: root.clone(),
            });
        }

        // Create directory structure
        fs::create_dir_all(&root).await?;
        fs::create_dir_all(root.join("Inbox")).await?;
        fs::create_dir_all(root.join("Daily")).await?;
        fs::create_dir_all(root.join("Templates")).await?;
        fs::create_dir_all(root.join("Agents")).await?;
        fs::create_dir_all(root.join("Archive")).await?;
        fs::create_dir_all(root.join("attachments")).await?;

        let taos_dir = root.join(".taos");
        fs::create_dir_all(&taos_dir).await?;
        fs::create_dir_all(taos_dir.join("history")).await?;
        fs::create_dir_all(taos_dir.join("blobs")).await?;
        fs::create_dir_all(taos_dir.join("migration")).await?;

        let config = VaultConfig {
            id: Uuid::new_v4(),
            name: name.unwrap_or_else(|| "Notes".to_string()),
            format_version: 1,
            created_at: Utc::now(),
            settings: VaultSettings {
                default_vault: true,
                auto_index: true,
                history_retention_days: 90,
            },
        };

        let config_path = taos_dir.join("vault.json");
        let config_json = serde_json::to_string_pretty(&config)?;
        fs::write(&config_path, config_json).await?;

        let attachments_dir = root.join("attachments");
        let history_dir = taos_dir.join("history");
        let blobs_dir = taos_dir.join("blobs");
        let migration_dir = taos_dir.join("migration");

        // Initialize index in cache directory
        let cache_dir = Self::cache_dir(&config.id);
        fs::create_dir_all(&cache_dir).await?;
        let mut index = Index::create(&cache_dir, &config.id).await?;
        index.set_vault_root(root.clone());

        // Initialize history
        let history = History::create(&history_dir, &blobs_dir).await?;

        Ok(Self {
            root,
            config,
            taos_dir,
            attachments_dir,
            history_dir,
            blobs_dir,
            migration_dir,
            index: Arc::new(RwLock::new(index)),
            history: Arc::new(RwLock::new(history)),
            watcher: None,
        })
    }

    /// Start the file watcher
    pub async fn start_watcher(&mut self) -> Result<()> {
        let watcher = Watcher::new(self.root.clone(), self.index.clone(), self.history.clone()).await?;
        self.watcher = Some(watcher);
        Ok(())
    }

    /// Stop the file watcher
    pub async fn stop_watcher(&mut self) {
        if let Some(mut watcher) = self.watcher.take() {
            watcher.stop().await;
        }
    }

    /// List all notes in the vault
    pub async fn list_notes(&self) -> Result<Vec<IndexNoteInfo>> {
        let index = self.index.read().await;
        index.list_all().await
    }

    /// Read a note by path (relative to vault root)
    pub async fn read_note(&self, rel_path: impl AsRef<Path>) -> Result<Note> {
        let path = self.root.join(rel_path.as_ref());
        if !path.exists() {
            return Err(Error::NoteNotFound {
                path: path.clone(),
            });
        }
        let content = fs::read_to_string(&path).await?;
        parse_note(&content, &path)
    }

    /// Create a new note
    pub async fn create_note(&self, rel_path: impl AsRef<Path>, content: &str, author: &str) -> Result<HistoryNoteVersion> {
        let path = self.root.join(rel_path.as_ref());

        if path.exists() {
            return Err(Error::NoteAlreadyExists { path });
        }

        // Ensure parent directory exists
        if let Some(parent) = path.parent() {
            fs::create_dir_all(parent).await?;
        }

        // Atomic save
        self.atomic_save(&path, content, None, author).await
    }

    /// Append to an existing note
    pub async fn append_note(&self, rel_path: impl AsRef<Path>, content: &str, author: &str) -> Result<HistoryNoteVersion> {
        let path = self.root.join(rel_path.as_ref());

        if !path.exists() {
            return Err(Error::NoteNotFound { path });
        }

        let existing_content = fs::read_to_string(&path).await?;
        let new_content = if existing_content.ends_with('\n') {
            format!("{}{}", existing_content, content)
        } else {
            format!("{}\n{}", existing_content, content)
        };

        self.atomic_save(&path, &new_content, None, author).await
    }

    /// Edit a note with base hash verification
    pub async fn edit_note(&self, rel_path: impl AsRef<Path>, new_content: &str, base_hash: Option<&str>, author: &str) -> Result<HistoryNoteVersion> {
        let path = self.root.join(rel_path.as_ref());

        if !path.exists() {
            return Err(Error::NoteNotFound { path });
        }

        // Verify base hash if provided
        if let Some(expected_hash) = base_hash {
            let current_content = fs::read_to_string(&path).await?;
            let current_hash = blake3::hash(current_content.as_bytes());
            let current_hash_hex = hex::encode(current_hash.as_bytes());

            if current_hash_hex != expected_hash {
                return Err(Error::StaleBaseHash {
                    expected: expected_hash.to_string(),
                    actual: current_hash_hex,
                });
            }
        }

        self.atomic_save(&path, new_content, base_hash, author).await
    }

    /// Atomically save a note with history recording
    async fn atomic_save(&self, path: &Path, content: &str, base_hash: Option<&str>, author: &str) -> Result<HistoryNoteVersion> {
        // Compute hash of new content
        let content_hash = blake3::hash(content.as_bytes());
        let content_hash_hex = hex::encode(content_hash.as_bytes());

        // Write to temp file first
        let temp_path = path.with_extension("md.tmp");
        fs::write(&temp_path, content).await?;
        let mut temp_file = fs::File::open(&temp_path).await?;
        temp_file.sync_all().await?;
        fs::rename(&temp_path, path).await?;

        // Record in history
        let mut history = self.history.write().await;
        let version = history.record(path, content, author, base_hash).await?;

        // Update index
        let mut index = self.index.write().await;
        index.update_note(path, content).await?;

        Ok(version)
    }

    /// Get note history
    pub async fn note_history(&self, rel_path: impl AsRef<Path>) -> Result<Vec<HistoryEntry>> {
        let path = self.root.join(rel_path.as_ref());
        let history = self.history.read().await;
        history.get_note_history(&path).await
    }

    /// Rebuild index from files
    pub async fn rebuild_index(&self) -> Result<()> {
        let mut index = self.index.write().await;
        index.rebuild_from_files(&self.root).await
    }

    /// Get vault info
    pub fn info(&self) -> VaultInfo {
        VaultInfo {
            id: self.config.id,
            name: self.config.name.clone(),
            root: self.root.clone(),
            format_version: self.config.format_version,
        }
    }
}

/// Vault summary info
#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct VaultInfo {
    pub id: Uuid,
    pub name: String,
    pub root: PathBuf,
    pub format_version: u32,
}
