// SPDX-License-Identifier: AGPL-3.0-or-later
use std::path::{Path, PathBuf};
use std::sync::Arc;
use std::time::Duration;

use notify::{Config, Event, EventKind, RecommendedWatcher, RecursiveMode, Watcher as NotifyWatcher};
use tokio::fs;
use tokio::sync::{mpsc, RwLock};
use tokio::time::interval;

use crate::error::Error;
use crate::history::History;
use crate::index::Index;

/// File watcher with debounce and periodic rescan
pub struct Watcher {
    watcher: RecommendedWatcher,
    tx: mpsc::Sender<WatcherEvent>,
    rx: Option<mpsc::Receiver<WatcherEvent>>,
    index: Arc<RwLock<Index>>,
    history: Arc<RwLock<History>>,
    vault_root: PathBuf,
    debounce_ms: u64,
    rescan_interval_secs: u64,
}

#[derive(Debug, Clone)]
pub enum WatcherEvent {
    FileCreated(PathBuf),
    FileModified(PathBuf),
    FileDeleted(PathBuf),
    FileRenamed { from: PathBuf, to: PathBuf },
    Rescan,
}

impl Watcher {
    /// Create a new watcher
    pub async fn new(
        vault_root: PathBuf,
        index: Arc<RwLock<Index>>,
        history: Arc<RwLock<History>>,
    ) -> Result<Self, Error> {
        let (tx, rx) = mpsc::channel(1000);

        let tx_clone = tx.clone();
        let mut watcher = RecommendedWatcher::new(
            move |res: std::result::Result<Event, notify::Error>| {
                if let Ok(event) = res {
                    let _ = tx_clone.blocking_send(Self::convert_event(event));
                }
            },
            Config::default().with_poll_interval(Duration::from_millis(500)),
        ).map_err(Error::Notify)?;

        watcher.watch(&vault_root, RecursiveMode::Recursive).map_err(Error::Notify)?;

        Ok(Self {
            watcher,
            tx,
            rx: Some(rx),
            index,
            history,
            vault_root,
            debounce_ms: 500,
            rescan_interval_secs: 300, // 5 minutes
        })
    }

    /// Convert notify event to our event type
    fn convert_event(event: Event) -> WatcherEvent {
        match event.kind {
            EventKind::Create(_) => {
                if let Some(path) = event.paths.first() {
                    WatcherEvent::FileCreated(path.clone())
                } else {
                    WatcherEvent::Rescan
                }
            }
            EventKind::Modify(_) => {
                if let Some(path) = event.paths.first() {
                    WatcherEvent::FileModified(path.clone())
                } else {
                    WatcherEvent::Rescan
                }
            }
            EventKind::Remove(_) => {
                if let Some(path) = event.paths.first() {
                    WatcherEvent::FileDeleted(path.clone())
                } else {
                    WatcherEvent::Rescan
                }
            }
            EventKind::Other => {
                // Could be rename - notify doesn't reliably distinguish
                WatcherEvent::Rescan
            }
            _ => WatcherEvent::Rescan,
        }
    }

    /// Start the watcher event loop
    pub async fn run(mut self) -> Result<(), Error> {
        let mut rx = self.rx.take().unwrap();
        let mut rescan_timer = interval(Duration::from_secs(self.rescan_interval_secs));
        let mut pending_events: std::collections::HashMap<PathBuf, WatcherEvent> = std::collections::HashMap::new();
        let mut debounce_timer = interval(Duration::from_millis(self.debounce_ms));

        loop {
            tokio::select! {
                event = rx.recv() => {
                    if let Some(event) = event {
                        self.handle_event(event, &mut pending_events).await?;
                    } else {
                        break; // Channel closed
                    }
                }
                _ = debounce_timer.tick() => {
                    // Process debounced events
                    self.process_pending_events(&mut pending_events).await?;
                }
                _ = rescan_timer.tick() => {
                    // Periodic rescan
                    self.rescan().await?;
                }
            }
        }

        Ok(())
    }

    /// Handle an incoming event (debounce)
    async fn handle_event(
        &self,
        event: WatcherEvent,
        pending: &mut std::collections::HashMap<PathBuf, WatcherEvent>,
    ) -> Result<(), Error> {
        match &event {
            WatcherEvent::FileCreated(path) | WatcherEvent::FileModified(path) => {
                // Only process .md files outside .taos
                if self.should_process(path) {
                    pending.insert(path.clone(), event);
                }
            }
            WatcherEvent::FileDeleted(path) => {
                if self.should_process(path) {
                    pending.insert(path.clone(), event);
                }
            }
            WatcherEvent::FileRenamed { from, to } => {
                if self.should_process(from) || self.should_process(to) {
                    pending.insert(from.clone(), event);
                }
            }
            WatcherEvent::Rescan => {
                pending.clear();
                pending.insert(PathBuf::from("__rescan__"), event);
            }
        }
        Ok(())
    }

    /// Check if a path should be processed
    fn should_process(&self, path: &Path) -> bool {
        // Skip .taos directory
        if path.components().any(|c| c.as_os_str() == ".taos") {
            return false;
        }

        // Only process .md files
        path.extension().and_then(|s| s.to_str()) == Some("md")
    }

    /// Process debounced events
    async fn process_pending_events(
        &self,
        pending: &mut std::collections::HashMap<PathBuf, WatcherEvent>,
    ) -> Result<(), Error> {
        if pending.is_empty() {
            return Ok(());
        }

        // Check for rescan
        if pending.contains_key(&PathBuf::from("__rescan__")) {
            pending.clear();
            self.rescan().await?;
            return Ok(());
        }

        // Process each event
        for (_path, event) in pending.drain() {
            match event {
                WatcherEvent::FileCreated(path) | WatcherEvent::FileModified(path) => {
                    if path.exists() {
                        let content = fs::read_to_string(&path).await?;
                        let mut index = self.index.write().await;
                        index.update_note(&path, &content).await?;

                        // Check if this is an external edit (not from our own save)
                        // For simplicity, we record all modifications as external edits
                        // In a real implementation, we'd track our own writes
                        let mut history = self.history.write().await;
                        history.record_external_edit(&path, &content).await?;
                    }
                }
                WatcherEvent::FileDeleted(path) => {
                    let mut index = self.index.write().await;
                    index.remove_note(&path).await?;
                }
                WatcherEvent::FileRenamed { from, to } => {
                    // Handle rename: remove old, add new
                    let mut index = self.index.write().await;
                    index.remove_note(&from).await?;
                    if to.exists() {
                        let content = fs::read_to_string(&to).await?;
                        index.update_note(&to, &content).await?;
                    }
                }
                WatcherEvent::Rescan => {
                    self.rescan().await?;
                }
            }
        }

        Ok(())
    }

    /// Full rescan of the vault
    async fn rescan(&self) -> Result<(), Error> {
        let mut index = self.index.write().await;
        index.rebuild_from_files(&self.vault_root).await
    }

    /// Stop the watcher
    pub async fn stop(&mut self) {
        // The watcher is dropped when this struct is dropped
    }
}

/// Start watcher in background task
pub async fn start_watcher(
    vault_root: PathBuf,
    index: Arc<RwLock<Index>>,
    history: Arc<RwLock<History>>,
) -> Result<tokio::task::JoinHandle<Result<(), Error>>, Error> {
    let watcher = Watcher::new(vault_root, index, history).await?;
    let handle = tokio::spawn(async move {
        watcher.run().await
    });
    Ok(handle)
}
