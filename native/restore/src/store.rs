// Snapshot store: durable, atomic, access-restricted snapshot files.
// Files live in ~/.local/state/taos/session/ (0700 dir, 0600 files). The last
// 10 named snapshots are kept beside current.json. Reads open with O_NOFOLLOW
// semantics (symlinks are rejected), enforce a 1 MB size cap and a strict
// schema that denies unknown fields.

use crate::schema::Snapshot;
use std::fs::{self, File, OpenOptions};
use std::io::{BufReader, Read, Write};
use std::os::unix::fs::PermissionsExt;
use std::path::{Path, PathBuf};

pub const MAX_SNAPSHOT_BYTES: u64 = 1_048_576; // 1 MB
pub const MAX_APP_STATE_BYTES: usize = 4096; // 4 KB
const KEEP_LAST: usize = 10;

#[derive(Debug, thiserror::Error)]
pub enum ReadError {
    #[error("snapshot is a symlink")]
    Symlink,
    #[error("snapshot exceeds 1 MB")]
    Oversize,
    #[error("io: {0}")]
    Io(String),
    #[error("schema: {0}")]
    Schema(String),
    #[error("taos-app-state exceeds 4 KB or is not valid JSON")]
    AppState,
}

#[derive(Debug, thiserror::Error)]
pub enum WriteError {
    #[error("io: {0}")]
    Io(String),
}

pub struct SnapshotStore {
    dir: PathBuf,
}

impl SnapshotStore {
    pub fn new(dir: PathBuf) -> Self {
        SnapshotStore { dir }
    }

    pub fn path(&self) -> &Path {
        &self.dir
    }

    /// Ensure the session state directory exists as 0700.
    pub fn ensure_dir(&self) -> Result<(), WriteError> {
        if !self.dir.exists() {
            fs::create_dir_all(&self.dir).map_err(|e| WriteError::Io(e.to_string()))?;
        }
        set_permissions(&self.dir, 0o700).map_err(|e| WriteError::Io(e.to_string()))?;
        Ok(())
    }

    /// Write current.json atomically (temp file, fsync, rename, dir fsync),
    /// 0600, and keep a named copy among the last 10.
    pub fn write_snapshot(&self, snapshot: &Snapshot) -> Result<(), WriteError> {
        self.ensure_dir()?;
        let json =
            serde_json::to_vec_pretty(snapshot).map_err(|e| WriteError::Io(e.to_string()))?;
        let tmp = self
            .dir
            .join(format!(".current.tmp.{}", std::process::id()));
        {
            let mut file = File::create(&tmp).map_err(|e| WriteError::Io(e.to_string()))?;
            file.set_permissions(fs::Permissions::from_mode(0o600))
                .map_err(|e| WriteError::Io(e.to_string()))?;
            file.write_all(&json)
                .map_err(|e| WriteError::Io(e.to_string()))?;
            file.sync_all().map_err(|e| WriteError::Io(e.to_string()))?;
        }
        let current = self.dir.join("current.json");
        fs::rename(&tmp, &current).map_err(|e| WriteError::Io(e.to_string()))?;
        set_permissions(&current, 0o600).map_err(|e| WriteError::Io(e.to_string()))?;
        self.fsync_dir()
            .map_err(|e| WriteError::Io(e.to_string()))?;

        let named = self.named_path();
        {
            let mut file = File::create(&named).map_err(|e| WriteError::Io(e.to_string()))?;
            file.set_permissions(fs::Permissions::from_mode(0o600))
                .map_err(|e| WriteError::Io(e.to_string()))?;
            file.write_all(&json)
                .map_err(|e| WriteError::Io(e.to_string()))?;
            file.sync_all().map_err(|e| WriteError::Io(e.to_string()))?;
        }
        set_permissions(&named, 0o600).map_err(|e| WriteError::Io(e.to_string()))?;
        self.keep_last_named()?;
        Ok(())
    }

    /// Read current.json with O_NOFOLLOW semantics (symlinks rejected), size
    /// cap and strict schema. Returns the snapshot or a ReadError; nothing is
    // restored on any of these.
    pub fn read_current(&self) -> Result<Snapshot, ReadError> {
        let current = self.dir.join("current.json");
        Self::read_file(&current)
    }

    pub fn read_named(&self, name: &str) -> Result<Snapshot, ReadError> {
        Self::read_file(&self.dir.join(name))
    }

    fn read_file(path: &Path) -> Result<Snapshot, ReadError> {
        // O_NOFOLLOW equivalent: never follow a symlink.
        let meta = fs::symlink_metadata(path).map_err(|e| ReadError::Io(e.to_string()))?;
        if meta.file_type().is_symlink() {
            return Err(ReadError::Symlink);
        }
        if meta.len() > MAX_SNAPSHOT_BYTES {
            return Err(ReadError::Oversize);
        }
        let mut file = BufReader::new(File::open(path).map_err(|e| ReadError::Io(e.to_string()))?);
        let mut json = String::new();
        file.read_to_string(&mut json)
            .map_err(|e| ReadError::Io(e.to_string()))?;
        let snapshot: Snapshot =
            serde_json::from_str(&json).map_err(|e| ReadError::Schema(e.to_string()))?;
        for entry in &snapshot.windows {
            if let Some(state) = &entry.taos_app_state {
                let bytes = serde_json::to_vec(state.value()).map_err(|_| ReadError::AppState)?;
                if bytes.len() > MAX_APP_STATE_BYTES {
                    return Err(ReadError::AppState);
                }
            }
        }
        Ok(snapshot)
    }

    fn named_path(&self) -> PathBuf {
        self.dir.join(format!(
            "session-{}.json",
            std::time::SystemTime::now()
                .duration_since(std::time::UNIX_EPOCH)
                .map(|d| d.as_millis())
                .unwrap_or(0)
        ))
    }

    fn keep_last_named(&self) -> Result<(), WriteError> {
        let mut entries: Vec<_> = fs::read_dir(&self.dir)
            .map_err(|e| WriteError::Io(e.to_string()))?
            .filter_map(|e| e.ok())
            .filter(|e| e.file_name().to_string_lossy().starts_with("session-"))
            .collect();
        entries.sort_by_key(|e| {
            e.metadata()
                .map(|m| m.modified().unwrap_or(std::time::SystemTime::UNIX_EPOCH))
                .unwrap_or(std::time::SystemTime::UNIX_EPOCH)
        });
        if entries.len() > KEEP_LAST {
            for e in entries.iter().take(entries.len() - KEEP_LAST) {
                let _ = fs::remove_file(e.path());
            }
        }
        Ok(())
    }

    fn fsync_dir(&self) -> Result<(), std::io::Error> {
        let dir = OpenOptions::new().read(true).open(&self.dir)?;
        dir.sync_all()
    }
}

fn set_permissions(path: &Path, mode: u32) -> std::io::Result<()> {
    #[cfg(unix)]
    {
        fs::set_permissions(path, fs::Permissions::from_mode(mode))
    }
    #[cfg(not(unix))]
    {
        let _ = path;
        let _ = mode;
        Ok(())
    }
}
