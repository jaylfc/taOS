// taos-restore command line: save, restore, list and forget session snapshots.
// See native/restore/src/lib.rs for the engine and the security rules.

use std::env;
use std::fs;
use std::io::{self, Read};
use std::path::{Path, PathBuf};

use taos_restore::engine::{load_snapshot, save_snapshot, RestoreEngine};
use taos_restore::store::SnapshotStore;
use taos_restore::{CatalogueRef, Snapshot};

struct ConsoleBridge {
    launched: Vec<String>,
    placed: Vec<String>,
}

impl ConsoleBridge {
    fn new() -> Self {
        ConsoleBridge {
            launched: vec![],
            placed: vec![],
        }
    }
}

impl taos_restore::engine::Bridge for ConsoleBridge {
    fn contains_native_or_site(&self, _id: &str) -> bool {
        true
    }
    fn contains_group(&self, _group: &str) -> bool {
        true
    }
    fn group_blocked(&self, _group: &str) -> bool {
        false
    }
    fn launch(&mut self, ref_: &CatalogueRef, token: &str) -> Result<(), String> {
        self.launched.push(format!("{:?} {}", ref_, token));
        Ok(())
    }
    fn start_container(&mut self, group: &str) -> Result<(), String> {
        self.placed.push(format!("container {group}"));
        Ok(())
    }
    fn register_placement(
        &mut self,
        token: &str,
        placement: &taos_restore::engine::Placement,
    ) -> Result<(), String> {
        self.placed.push(format!(
            "{token} @ {} {}",
            placement.output, placement.desktop
        ));
        Ok(())
    }
}

fn default_dir() -> PathBuf {
    env::home_dir()
        .map(|h| h.join(".local/state/taos/session"))
        .unwrap_or_else(|| PathBuf::from(".local/state/taos/session"))
}

fn read_json_from(path: Option<&Path>) -> io::Result<String> {
    match path {
        Some(p) => fs::read_to_string(p).map_err(io::Error::other),
        None => {
            let mut buf = String::new();
            io::stdin().read_to_string(&mut buf)?;
            Ok(buf)
        }
    }
}

fn cmd_save(store: &SnapshotStore, source: Option<&Path>) -> i32 {
    let json = match read_json_from(source) {
        Ok(j) => j,
        Err(e) => {
            eprintln!("taos-restore: save: {e}");
            return 1;
        }
    };
    let snapshot: Snapshot = match serde_json::from_str(&json) {
        Ok(s) => s,
        Err(e) => {
            eprintln!("taos-restore: save: invalid snapshot: {e}");
            return 1;
        }
    };
    if let Err(e) = save_snapshot(store, &snapshot) {
        eprintln!("taos-restore: save: {e}");
        return 1;
    }
    println!("snapshot stored");
    0
}

fn cmd_restore(store: &SnapshotStore, name: Option<&str>, locked: bool) -> i32 {
    let snapshot = match name {
        Some(n) => match store.read_named(n) {
            Ok(s) => s,
            Err(e) => {
                eprintln!("taos-restore: restore: {e}");
                return 1;
            }
        },
        None => match load_snapshot(store) {
            Ok(s) => s,
            Err(e) => {
                eprintln!("taos-restore: restore: {e}");
                return 1;
            }
        },
    };
    let bridge = ConsoleBridge::new();
    let mut engine = RestoreEngine::new(bridge, vec![], "primary".to_string());
    engine.set_locked(locked);
    match engine.restore(&snapshot) {
        Ok(report) => {
            for launched in &report.launched {
                println!("launched {:?}", launched.catalogue);
            }
            for placed in &report.placed {
                println!("placed {} -> {}", placed.token, placed.placement.output);
            }
            for skipped in &report.skipped {
                println!("skipped {:?} ({:?})", skipped.catalogue, skipped.reason);
            }
            if locked {
                let locked_report = report.locked();
                println!(
                    "locked report: {} launched, {} skipped",
                    locked_report.launched.len(),
                    locked_report.skipped.len()
                );
            }
            0
        }
        Err(e) => {
            eprintln!("taos-restore: restore: {e}");
            1
        }
    }
}

fn cmd_snapshots(store: &SnapshotStore) -> i32 {
    let Ok(entries) = fs::read_dir(store.path()) else {
        println!("no snapshots");
        return 0;
    };
    let mut names: Vec<_> = entries
        .filter_map(|e| e.ok())
        .filter(|e| e.file_name().to_string_lossy().starts_with("session-"))
        .filter_map(|e| e.file_name().to_str().map(|s| s.to_string()))
        .collect();
    names.sort();
    if names.is_empty() {
        println!("no snapshots");
    } else {
        for n in names {
            println!("{n}");
        }
    }
    0
}

fn cmd_forget(store: &SnapshotStore, name: &str) -> i32 {
    let path = store.path().join(name);
    match fs::remove_file(&path) {
        Ok(()) => 0,
        Err(e) => {
            eprintln!("taos-restore: forget: {e}");
            1
        }
    }
}

fn usage() -> ! {
    eprintln!(
        "usage: taos-restore save [FILE] | restore [NAME] [--locked] | snapshots | forget NAME"
    );
    std::process::exit(2);
}

fn main() {
    std::process::exit(run())
}

fn run() -> i32 {
    let args: Vec<String> = env::args().collect();
    let dir = default_dir();
    let _ = fs::create_dir_all(&dir);
    let store = SnapshotStore::new(dir);

    match args.get(1).map(|s| s.as_str()) {
        Some("save") => {
            let from_stdin = args.get(2).map(|a| a == "-").unwrap_or(false);
            let source = if from_stdin {
                None
            } else {
                args.get(2).map(PathBuf::from)
            };
            cmd_save(&store, source.as_deref())
        }
        Some("restore") => {
            let mut locked = false;
            let mut name: Option<&str> = None;
            for a in args.iter().skip(2) {
                if a == "--locked" {
                    locked = true;
                } else {
                    name = Some(a);
                }
            }
            cmd_restore(&store, name, locked)
        }
        Some("snapshots") => cmd_snapshots(&store),
        Some("forget") => match args.get(2) {
            Some(n) => cmd_forget(&store, n),
            None => usage(),
        },
        _ => usage(),
    }
}
