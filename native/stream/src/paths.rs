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
