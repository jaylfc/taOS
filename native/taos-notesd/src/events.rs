// SPDX-License-Identifier: AGPL-3.0-or-later
use std::collections::HashMap;
use std::path::PathBuf;
use std::sync::Arc;

use chrono::{DateTime, Utc};
use serde::{Deserialize, Serialize};
use tokio::sync::{broadcast, RwLock};
use uuid::Uuid;

use crate::error::Result;

/// Event types for the change stream
#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(tag = "type", rename_all = "snake_case")]
pub enum ChangeEvent {
    NoteCreated {
        note_id: String,
        path: PathBuf,
        title: String,
        author: String,
        timestamp: DateTime<Utc>,
        version_id: String,
    },
    NoteEdited {
        note_id: String,
        path: PathBuf,
        title: String,
        author: String,
        timestamp: DateTime<Utc>,
        version_id: String,
        previous_version_id: String,
    },
    NoteAppended {
        note_id: String,
        path: PathBuf,
        title: String,
        author: String,
        timestamp: DateTime<Utc>,
        version_id: String,
        previous_version_id: String,
    },
    NoteDeleted {
        note_id: String,
        path: PathBuf,
        author: String,
        timestamp: DateTime<Utc>,
        version_id: String,
    },
    NoteRenamed {
        note_id: String,
        old_path: PathBuf,
        new_path: PathBuf,
        title: String,
        author: String,
        timestamp: DateTime<Utc>,
        version_id: String,
        links_updated: usize,
    },
    ExternalEdit {
        note_id: String,
        path: PathBuf,
        timestamp: DateTime<Utc>,
        version_id: String,
    },
    GrantCreated {
        grant_id: String,
        subject: String,
        scope: String,
        rights: Vec<String>,
    },
    GrantRevoked {
        grant_id: String,
    },
    ProposalCreated {
        proposal_id: String,
        note_path: PathBuf,
        author: String,
        timestamp: DateTime<Utc>,
    },
    ProposalResolved {
        proposal_id: String,
        accepted: bool,
    },
}

/// Event stream for broadcasting changes
pub struct EventStream {
    tx: broadcast::Sender<ChangeEvent>,
    subscribers: Arc<RwLock<HashMap<String, broadcast::Receiver<ChangeEvent>>>>,
}

impl EventStream {
    /// Create a new event stream
    pub fn new() -> Self {
        let (tx, _rx) = broadcast::channel(1000);
        Self {
            tx,
            subscribers: Arc::new(RwLock::new(HashMap::new())),
        }
    }

    /// Subscribe to events
    pub fn subscribe(&self) -> broadcast::Receiver<ChangeEvent> {
        self.tx.subscribe()
    }

    /// Publish an event
    pub fn publish(&self, event: ChangeEvent) -> Result<()> {
        let _ = self.tx.send(event);
        Ok(())
    }

    /// Get subscriber count
    pub async fn subscriber_count(&self) -> usize {
        self.tx.receiver_count()
    }
}

impl Default for EventStream {
    fn default() -> Self {
        Self::new()
    }
}

/// Event stream handle for easy access
#[derive(Clone)]
pub struct EventStreamHandle {
    tx: broadcast::Sender<ChangeEvent>,
}

impl EventStreamHandle {
    pub fn new(tx: broadcast::Sender<ChangeEvent>) -> Self {
        Self { tx }
    }

    pub fn publish(&self, event: ChangeEvent) -> Result<()> {
        let _ = self.tx.send(event);
        Ok(())
    }

    pub fn subscribe(&self) -> broadcast::Receiver<ChangeEvent> {
        self.tx.subscribe()
    }
}

impl EventStream {
    pub fn handle(&self) -> EventStreamHandle {
        EventStreamHandle::new(self.tx.clone())
    }
}
