// SPDX-License-Identifier: AGPL-3.0-or-later
use std::path::PathBuf;
use thiserror::Error;

#[derive(Debug, Error)]
pub enum Error {
    #[error("I/O error: {0}")]
    Io(#[from] std::io::Error),

    #[error("Vault not found at {path}")]
    VaultNotFound { path: PathBuf },

    #[error("Vault already exists at {path}")]
    VaultAlreadyExists { path: PathBuf },

    #[error("Invalid vault structure: {reason}")]
    InvalidVault { reason: String },

    #[error("Note not found: {path}")]
    NoteNotFound { path: PathBuf },

    #[error("Note already exists: {path}")]
    NoteAlreadyExists { path: PathBuf },

    #[error("Stale base hash: expected {expected}, got {actual}")]
    StaleBaseHash { expected: String, actual: String },

    #[error("Save failed: {reason}")]
    SaveFailed { reason: String },

    #[error("Parse error: {reason}")]
    ParseError { reason: String },

    #[error("Index error: {reason}")]
    IndexError { reason: String },

    #[error("History error: {reason}")]
    HistoryError { reason: String },

    #[error("Watcher error: {reason}")]
    WatcherError { reason: String },

    #[error("Invalid argument: {reason}")]
    InvalidArgument { reason: String },

    #[error("Permission denied: {reason}")]
    PermissionDenied { reason: String },

    #[error("Serialization error: {0}")]
    Serialization(#[from] serde_json::Error),

    #[error("Database error: {0}")]
    Database(#[from] sqlx::Error),

    #[error("Database migration error: {0}")]
    Migration(#[from] sqlx::migrate::MigrateError),

    #[error("Walkdir error: {0}")]
    Walkdir(#[from] walkdir::Error),

    #[error("YAML parse error: {0}")]
    YamlParse(#[from] yaml_rust2::ScanError),

    #[error("UTF-8 error: {0}")]
    Utf8(#[from] std::str::Utf8Error),

    #[error("Hex decode error: {0}")]
    HexDecode(#[from] hex::FromHexError),

    #[error("Watcher error: {0}")]
    Notify(#[from] notify::Error),
}

pub type Result<T> = std::result::Result<T, Error>;
