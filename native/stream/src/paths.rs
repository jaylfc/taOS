// SPDX-License-Identifier: AGPL-3.0-or-later
//! Where the engine keeps things.

use std::path::PathBuf;

/// The runtime directory: the restore record, the control socket, logs.
/// (tmpfs: gone on reboot, which is right for a restore record.)
pub fn run_dir() -> Result<PathBuf, String> {
    if let Ok(d) = std::env::var("TAOS_STREAM_DIR") {
        return Ok(PathBuf::from(d));
    }
    match std::env::var("XDG_RUNTIME_DIR") {
        Ok(d) if !d.is_empty() => Ok(PathBuf::from(d).join("taos-stream")),
        _ => Err("XDG_RUNTIME_DIR is not set and TAOS_STREAM_DIR is not given".into()),
    }
}

/// Paired devices and the engine's identity key (0600 files in a 0700 directory).
pub fn data_dir() -> Result<PathBuf, String> {
    if let Ok(d) = std::env::var("TAOS_STREAM_STATE_DIR") {
        return Ok(PathBuf::from(d));
    }
    if let Some(p) = std::env::var_os("XDG_STATE_HOME").filter(|p| !p.is_empty()) {
        return Ok(PathBuf::from(p).join("taos-stream"));
    }
    let home = std::env::var_os("HOME").ok_or("HOME is not set")?;
    Ok(PathBuf::from(home).join(".local/state/taos-stream"))
}

pub fn control_path() -> Result<PathBuf, String> {
    if let Ok(p) = std::env::var("TAOS_STREAM_CONTROL") {
        return Ok(PathBuf::from(p));
    }
    Ok(run_dir()?.join("control.sock"))
}

pub fn default_config() -> Option<PathBuf> {
    if let Some(p) = std::env::var_os("XDG_CONFIG_HOME").filter(|p| !p.is_empty()) {
        return Some(PathBuf::from(p).join("taos/stream.json"));
    }
    std::env::var_os("HOME").map(|h| PathBuf::from(h).join(".config/taos/stream.json"))
}

/// Held for the whole of `taos-stream start`, so two starts cannot both pass
/// the "is it already running" check. The lock file names its holder by pid
/// and kernel start time; one whose holder is gone is taken over.
#[derive(Debug)]
pub struct StartLock(PathBuf);

impl StartLock {
    pub fn acquire(dir: &std::path::Path) -> Result<StartLock, String> {
        use std::io::Write;
        use std::os::unix::fs::OpenOptionsExt;
        std::fs::create_dir_all(dir).map_err(|e| format!("{}: {e}", dir.display()))?;
        let path = dir.join("start.lock");
        for _ in 0..3 {
            match std::fs::OpenOptions::new()
                .write(true)
                .create_new(true)
                .mode(0o600)
                .open(&path)
            {
                Ok(mut f) => {
                    let pid = std::process::id();
                    let start = taos_cast::state::proc_start(pid).unwrap_or(0);
                    f.write_all(format!("{pid} {start}").as_bytes())
                        .map_err(|e| e.to_string())?;
                    return Ok(StartLock(path));
                }
                Err(e) if e.kind() == std::io::ErrorKind::AlreadyExists => {
                    let holder = std::fs::read_to_string(&path).unwrap_or_default();
                    let mut it = holder
                        .split_whitespace()
                        .filter_map(|x| x.parse::<u64>().ok());
                    let alive = match (it.next(), it.next()) {
                        (Some(pid), Some(start)) => {
                            taos_cast::state::proc_start(pid as u32) == Some(start)
                        }
                        // empty or half written: its writer is mid-start
                        _ => std::fs::metadata(&path)
                            .and_then(|m| m.modified())
                            .ok()
                            .and_then(|t| t.elapsed().ok())
                            .is_some_and(|age| age < std::time::Duration::from_secs(5)),
                    };
                    if alive {
                        return Err("another start is already in progress".into());
                    }
                    let _ = std::fs::remove_file(&path); // its holder died
                }
                Err(e) => return Err(format!("{}: {e}", path.display())),
            }
        }
        Err("another start is already in progress".into())
    }
}

impl Drop for StartLock {
    fn drop(&mut self) {
        let _ = std::fs::remove_file(&self.0);
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a_second_holder_is_refused_until_the_first_lets_go_and_a_dead_holder_is_taken_over() {
        let d = std::env::temp_dir().join(format!("tstream-lock-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&d);
        let a = StartLock::acquire(&d).unwrap();
        assert!(StartLock::acquire(&d).unwrap_err().contains("already"));
        drop(a);
        let b = StartLock::acquire(&d).unwrap();
        drop(b);
        // a lock left by a process that no longer exists
        std::fs::write(d.join("start.lock"), "999999 1").unwrap();
        let c = StartLock::acquire(&d).unwrap();
        drop(c);
        assert!(!d.join("start.lock").exists());
        let _ = std::fs::remove_dir_all(&d);
    }
}
