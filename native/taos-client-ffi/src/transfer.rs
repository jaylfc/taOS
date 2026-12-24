// SPDX-License-Identifier: AGPL-3.0-or-later
//! The ops that move file bytes (`files.upload`, `files.download`,
//! `http.download`) and the stream options of the folder watch.
//!
//! A download never writes over anything until it is complete: the bytes go to a
//! temporary file beside `dest`, which is renamed into place. Cancelling the
//! reply drops the future, and the temporary file goes with it.

use std::io::{Error as IoError, ErrorKind};
use std::path::{Path, PathBuf};
use std::sync::atomic::{AtomicU64, Ordering};

use futures_util::StreamExt;
use serde_json::{json, Value};
use taos_client::events::SseOptions;
use taos_client::files::{Download, Location, UploadSource};
use taos_client::{Client, Error, Result};
use tokio::io::AsyncWriteExt;

fn arg<'a>(args: &'a Value, key: &str) -> Result<&'a str> {
    args.get(key)
        .and_then(Value::as_str)
        .ok_or_else(|| Error::InvalidInput(format!("missing string argument `{key}`")))
}

/// The file watch routes send nothing while a folder is unchanged (no
/// keepalive), so an idle timeout would reconnect a quiet folder over and over,
/// and there are no event ids to resume from. As `Files::watch` does.
pub fn stream_options(path: &str, mut opts: SseOptions) -> SseOptions {
    if path.ends_with("/files/watch") {
        opts.idle_timeout = None;
        opts.resume = false;
    }
    opts
}

/// A controller path under `/api/`, and nothing a URL parser would read as
/// somewhere else: it drops tabs and newlines, takes `\` for `/`, and resolves
/// `..` also when written `%2e`.
fn api_path(path: &str) -> Result<&str> {
    let refuse = || {
        Err(Error::InvalidInput(
            "only a controller path starting with /api/ can be downloaded".into(),
        ))
    };
    if !path.starts_with("/api/") || path.contains(['\\', '#']) {
        return refuse();
    }
    if path.chars().any(|c| c <= ' ' || c == '\u{7f}') {
        return refuse();
    }
    let route = path.split('?').next().unwrap_or(path);
    let dots = |s: &str| {
        let s = s.to_ascii_lowercase().replace("%2e", ".");
        s == "." || s == ".."
    };
    if route.split('/').any(dots) {
        return refuse();
    }
    Ok(path)
}

fn exists(dest: &Path) -> Error {
    Error::Conflict {
        message: format!("{} already exists", dest.display()),
        details: None,
    }
}

/// Where to write: absolute, not a folder, and free unless `overwrite`.
/// Checked before anything is asked of the controller.
fn checked_dest(args: &Value) -> Result<(PathBuf, bool)> {
    let dest = PathBuf::from(arg(args, "dest")?);
    let overwrite = args.get("overwrite").and_then(Value::as_bool) == Some(true);
    if !dest.is_absolute() || dest.file_name().is_none() {
        return Err(Error::InvalidInput(
            "dest must be an absolute file path".into(),
        ));
    }
    match std::fs::symlink_metadata(&dest) {
        Ok(m) if m.is_dir() => Err(Error::Io(IoError::new(
            ErrorKind::AlreadyExists,
            format!("{} is a folder", dest.display()),
        ))),
        Ok(_) if !overwrite => Err(exists(&dest)),
        Ok(_) => Ok((dest, overwrite)),
        Err(e) if e.kind() == ErrorKind::NotFound => Ok((dest, overwrite)),
        Err(e) => Err(e.into()),
    }
}

/// The temporary file of one transfer; removed unless it was put in place.
struct Part(Option<PathBuf>);

impl Drop for Part {
    fn drop(&mut self) {
        if let Some(p) = self.0.take() {
            let _ = std::fs::remove_file(p);
        }
    }
}

/// Move the finished temporary file to `dest`. Without `overwrite` a file that
/// appeared during the transfer is kept (hard link refuses an existing name).
fn put_in_place(tmp: &Path, dest: &Path, overwrite: bool) -> Result<()> {
    if !overwrite {
        match std::fs::hard_link(tmp, dest) {
            Ok(()) => {
                let _ = std::fs::remove_file(tmp);
                return Ok(());
            }
            Err(e) if e.kind() == ErrorKind::AlreadyExists => return Err(exists(dest)),
            // a filesystem without hard links: look again, then rename
            Err(_) if std::fs::symlink_metadata(dest).is_ok() => return Err(exists(dest)),
            Err(_) => {}
        }
    }
    Ok(std::fs::rename(tmp, dest)?)
}

async fn save(mut body: Download, dest: PathBuf, overwrite: bool) -> Result<Value> {
    static SEQ: AtomicU64 = AtomicU64::new(0);
    let folder = dest
        .parent()
        .ok_or_else(|| Error::InvalidInput("dest has no folder".into()))?;
    let tmp = folder.join(format!(
        ".taos-part-{}-{}",
        std::process::id(),
        SEQ.fetch_add(1, Ordering::Relaxed)
    ));
    // create_new: never write through something already there
    let std_file = std::fs::OpenOptions::new()
        .write(true)
        .create_new(true)
        .open(&tmp)?;
    let mut part = Part(Some(tmp.clone()));
    let mut file = tokio::fs::File::from_std(std_file);
    let mut bytes = 0u64;
    while let Some(chunk) = body.next().await {
        let chunk = chunk?;
        file.write_all(&chunk).await?;
        bytes += chunk.len() as u64;
    }
    file.flush().await?;
    file.sync_all().await?;
    drop(file);
    put_in_place(&tmp, &dest, overwrite)?;
    part.0 = None;
    if let Ok(dir) = std::fs::File::open(folder) {
        let _ = dir.sync_all(); // the rename itself; the file is already on disk
    }
    Ok(json!({"bytes": bytes, "content_type": body.content_type, "dest": dest}))
}

/// Run one of the transfer ops.
pub async fn run(c: &Client, op: &str, args: &Value) -> Result<Value> {
    match op {
        "files.upload" => {
            let loc = Location::parse(arg(args, "location")?);
            let dir = arg(args, "dir")?;
            let path = PathBuf::from(arg(args, "path")?);
            if !path.is_absolute() {
                return Err(Error::InvalidInput(
                    "path must be an absolute file path".into(),
                ));
            }
            // Opened here first: a failure inside the request body would look
            // like a network error.
            if !std::fs::File::open(&path)?.metadata()?.is_file() {
                return Err(Error::Io(IoError::new(
                    ErrorKind::InvalidInput,
                    format!("{} is not a file", path.display()),
                )));
            }
            let up = c
                .files()
                .upload(&loc, dir, UploadSource::File(path), |_| {})
                .await?;
            Ok(json!({
                "name": up.name, "path": up.path, "size": up.size,
                "status": up.status, "stored_as": up.stored_as,
            }))
        }
        "files.download" => {
            let loc = Location::parse(arg(args, "location")?);
            let path = arg(args, "path")?;
            let (dest, overwrite) = checked_dest(args)?;
            save(c.files().download(&loc, path).await?, dest, overwrite).await
        }
        "http.download" => {
            let path = api_path(arg(args, "path")?)?;
            let (dest, overwrite) = checked_dest(args)?;
            save(c.download_path(path).await?, dest, overwrite).await
        }
        other => Err(Error::InvalidInput(format!("unknown operation `{other}`"))),
    }
}
