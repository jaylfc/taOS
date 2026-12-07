use std::path::{Path, PathBuf};
use std::sync::Arc;
use tokio::fs;
use tokio::io::{AsyncBufReadExt, AsyncWriteExt, BufReader};
use tokio::sync::Mutex;

use crate::{Error, Result};
use crate::model::{HistoryAction, HistoryEntry, Item, ItemId, VersionState};
use uuid::Uuid;

pub struct Journal {
    path: PathBuf,
    file: Arc<Mutex<Option<tokio::fs::File>>>,
}

impl Journal {
    pub async fn new<P: AsRef<Path>>(path: P) -> Result<Self> {
        let path = path.as_ref().to_path_buf();
        fs::create_dir_all(&path).await?;
        
        let journal_path = path.join("history.jsonl");
        let file = fs::OpenOptions::new()
            .create(true)
            .append(true)
            .open(&journal_path)
            .await?;
        
        Ok(Self {
            path,
            file: Arc::new(Mutex::new(Some(file))),
        })
    }

    async fn get_writer(&self) -> Result<tokio::fs::File> {
        let mut guard = self.file.lock().await;
        if guard.is_none() {
            let journal_path = self.path.join("history.jsonl");
            *guard = Some(fs::OpenOptions::new().create(true).append(true).open(&journal_path).await?);
        }
        Ok(guard.as_ref().unwrap().try_clone().await?)
    }

    pub async fn record_check(&self, item: &Item, version_state: &VersionState) -> Result<()> {
        let entry = HistoryEntry {
            id: Uuid::new_v4(),
            item_id: item.id.clone(),
            timestamp: chrono::Utc::now(),
            action: HistoryAction::Check,
            version: match version_state {
                VersionState::Known(v) => Some(v.clone()),
                VersionState::Unknown { .. } => None,
            },
            details: format!("Check: {:?}", version_state),
        };
        self.append(&entry).await
    }

    pub async fn record_apply(&self, item: &Item, version: &str) -> Result<()> {
        let entry = HistoryEntry {
            id: Uuid::new_v4(),
            item_id: item.id.clone(),
            timestamp: chrono::Utc::now(),
            action: HistoryAction::Apply,
            version: Some(version.to_string()),
            details: format!("Applied version {}", version),
        };
        self.append(&entry).await
    }

    pub async fn record_rollback(&self, item: &Item, version: &str) -> Result<()> {
        let entry = HistoryEntry {
            id: Uuid::new_v4(),
            item_id: item.id.clone(),
            timestamp: chrono::Utc::now(),
            action: HistoryAction::Rollback,
            version: Some(version.to_string()),
            details: format!("Rolled back to version {}", version),
        };
        self.append(&entry).await
    }

    pub async fn record_failed(&self, item: &Item, error: &str) -> Result<()> {
        let entry = HistoryEntry {
            id: Uuid::new_v4(),
            item_id: item.id.clone(),
            timestamp: chrono::Utc::now(),
            action: HistoryAction::Failed,
            version: None,
            details: error.to_string(),
        };
        self.append(&entry).await
    }

    async fn append(&self, entry: &HistoryEntry) -> Result<()> {
        let mut writer = self.get_writer().await?;
        let line = serde_json::to_string(entry)?;
        writer.write_all(line.as_bytes()).await?;
        writer.write_all(b"\n").await?;
        writer.flush().await?;
        Ok(())
    }

    pub async fn get_history(&self, item_id: Option<&str>, since: Option<chrono::DateTime<chrono::Utc>>) -> Result<Vec<HistoryEntry>> {
        let journal_path = self.path.join("history.jsonl");
        if !journal_path.exists() {
            return Ok(Vec::new());
        }

        let file = fs::File::open(&journal_path).await?;
        let reader = BufReader::new(file);
        let mut lines = reader.lines();
        let mut entries = Vec::new();

        while let Some(line) = lines.next_line().await? {
            if line.trim().is_empty() {
                continue;
            }
            let entry: HistoryEntry = serde_json::from_str(&line)?;
            
            if let Some(id) = item_id {
                if entry.item_id.0 != id {
                    continue;
                }
            }
            
            if let Some(since_ts) = since {
                if entry.timestamp < since_ts {
                    continue;
                }
            }
            
            entries.push(entry);
        }

        entries.sort_by(|a, b| a.timestamp.cmp(&b.timestamp));
        Ok(entries)
    }
}