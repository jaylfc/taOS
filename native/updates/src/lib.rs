pub mod cache;
pub mod journal;
pub mod model;
pub mod provider;
pub mod socket;

use std::path::PathBuf;

pub use cache::Cache;
pub use journal::Journal;
pub use model::*;
pub use provider::{FakeProvider, Provider};
pub use socket::SocketApi;

#[derive(Debug, Clone)]
pub struct Config {
    pub cache_dir: PathBuf,
    pub journal_dir: PathBuf,
    pub socket_path: PathBuf,
}

impl Config {
    pub fn from_env() -> Self {
        let cache_dir = std::env::var("TAOS_UPDATES_CACHE")
            .map(PathBuf::from)
            .unwrap_or_else(|_| dirs::cache_dir().unwrap_or_else(|| PathBuf::from("/tmp")).join("taos-updates"));
        
        let journal_dir = std::env::var("TAOS_UPDATES_JOURNAL")
            .map(PathBuf::from)
            .unwrap_or_else(|_| dirs::data_dir().unwrap_or_else(|| PathBuf::from("/tmp")).join("taos-updates"));
        
        let socket_path = std::env::var("TAOS_UPDATES_SOCKET")
            .map(PathBuf::from)
            .unwrap_or_else(|_| dirs::runtime_dir().unwrap_or_else(|| PathBuf::from("/tmp")).join("taos-updates.sock"));
        
        Self {
            cache_dir,
            journal_dir,
            socket_path,
        }
    }
}

#[derive(Debug, thiserror::Error)]
pub enum Error {
    #[error("IO error: {0}")]
    Io(#[from] std::io::Error),
    #[error("Serialization error: {0}")]
    Serde(#[from] serde_json::Error),
    #[error("Provider error: {0}")]
    Provider(String),
    #[error("Item not found: {0}")]
    NotFound(String),
    #[error("Socket error: {0}")]
    Socket(String),
    #[error("Invalid state: {0}")]
    InvalidState(String),
}

pub type Result<T> = std::result::Result<T, Error>;