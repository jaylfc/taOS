// SPDX-License-Identifier: AGPL-3.0-or-later
//! Integration tests for the taos-restore engine and store.
//!
//! Tests drive the real caller: a fake bridge implements the real `Bridge`
//! contract and the engine restores against it, and the store reads and writes
//! real files under a temp directory.

use std::cell::RefCell;
use std::collections::HashSet;
use std::fs;
use std::os::unix::fs as unix_fs;
use std::path::PathBuf;
use std::rc::Rc;
use std::time::SystemTime;

use serde_json::{json, to_string};
use taos_restore::engine::{
    build_snapshot, load_snapshot, Bridge, Placement, RestoreEngine, RestoreError, SkipReason,
};
use taos_restore::store::{ReadError, SnapshotStore, MAX_SNAPSHOT_BYTES};
use taos_restore::{AppState, CatalogueRef, Geometry, Snapshot, WindowEntry, WindowState};

struct Logs {
    launched: Vec<(CatalogueRef, String)>,
    containers: Vec<String>,
    placements: Vec<(String, Placement)>,
}

struct FakeBridge {
    ids: HashSet<String>,
    groups: HashSet<String>,
    blocked: HashSet<String>,
    logs: Rc<RefCell<Logs>>,
}

impl FakeBridge {
    fn new() -> Self {
        FakeBridge {
            ids: HashSet::new(),
            groups: HashSet::new(),
            blocked: HashSet::new(),
            logs: Rc::new(RefCell::new(Logs {
                launched: vec![],
                containers: vec![],
                placements: vec![],
            })),
        }
    }

    fn ids(&mut self, ids: &[&str]) {
        for id in ids {
            self.ids.insert(id.to_string());
        }
    }

    fn groups(&mut self, groups: &[&str]) {
        for g in groups {
            self.groups.insert(g.to_string());
        }
    }

    fn block(&mut self, groups: &[&str]) {
        for g in groups {
            self.blocked.insert(g.to_string());
        }
    }

    fn logs(&self) -> Rc<RefCell<Logs>> {
        self.logs.clone()
    }
}

impl Bridge for FakeBridge {
    fn contains_native_or_site(&self, id: &str) -> bool {
        self.ids.contains(id)
    }

    fn contains_group(&self, group: &str) -> bool {
        self.groups.contains(group)
    }

    fn group_blocked(&self, group: &str) -> bool {
        self.blocked.contains(group)
    }

    fn launch(&mut self, ref_: &CatalogueRef, token: &str) -> Result<(), String> {
        self.logs
            .borrow_mut()
            .launched
            .push((ref_.clone(), token.to_string()));
        Ok(())
    }

    fn start_container(&mut self, group: &str) -> Result<(), String> {
        self.logs.borrow_mut().containers.push(group.to_string());
        Ok(())
    }

    fn register_placement(&mut self, token: &str, placement: &Placement) -> Result<(), String> {
        self.logs
            .borrow_mut()
            .placements
            .push((token.to_string(), placement.clone()));
        Ok(())
    }
}

fn window(catalogue: CatalogueRef) -> WindowEntry {
    WindowEntry {
        catalogue,
        place: None,
        tuiui: false,
        elevated: false,
        output: "DP-1".to_string(),
        output_fallback: Vec::new(),
        desktop: "1".to_string(),
        geometry: Geometry {
            x: 100,
            y: 200,
            w: 800,
            h: 600,
        },
        state: WindowState::Active,
        stack: 0,
        command: None,
        path: None,
        taos_app_state: None,
    }
}

fn snapshot(windows: Vec<WindowEntry>) -> Snapshot {
    Snapshot {
        ver: 1,
        machine_id: "m".to_string(),
        windows,
    }
}

fn temp_dir() -> PathBuf {
    let dir = std::env::temp_dir().join(format!(
        "taos-restore-test-{}-{}",
        std::process::id(),
        SystemTime::now()
            .duration_since(SystemTime::UNIX_EPOCH)
            .unwrap()
            .as_nanos()
    ));
    fs::create_dir_all(&dir).unwrap();
    dir
}

#[test]
fn restore_launches_only_catalogue_ids() {
    let mut bridge = FakeBridge::new();
    let logs = bridge.logs();
    bridge.ids(&["my.taos.notes"]);
    let mut engine = RestoreEngine::new(bridge, vec!["DP-1".to_string()], "DP-1".to_string());
    let mut command_entry = window(CatalogueRef::Native {
        id: "my.taos.notes".to_string(),
    });
    command_entry.command = Some("taos-notes --bad".to_string());
    let mut path_entry = window(CatalogueRef::Native {
        id: "my.taos.notes".to_string(),
    });
    path_entry.path = Some("/etc/passwd".to_string());
    let unknown = window(CatalogueRef::Native {
        id: "no.such.app".to_string(),
    });
    let snapshot = snapshot(vec![command_entry, path_entry, unknown]);
    let report = engine.restore(&snapshot).unwrap();
    assert!(
        report.launched.is_empty(),
        "command-line/path/unknown entries must not launch"
    );
    assert_eq!(report.skipped.len(), 3);
    assert_eq!(report.skipped[0].reason, SkipReason::CommandLine);
    assert_eq!(report.skipped[1].reason, SkipReason::Path);
    assert_eq!(report.skipped[2].reason, SkipReason::UnknownId);
    let logs = logs.borrow();
    assert!(logs.launched.is_empty());
}

#[test]
fn snapshot_roundtrip_places_windows() {
    let dir = temp_dir();
    let store = SnapshotStore::new(dir.clone());
    let mut bridge = FakeBridge::new();
    let logs = bridge.logs();
    bridge.ids(&["my.taos.notes", "site:x"]);
    bridge.groups(&["g1"]);
    let mut engine = RestoreEngine::new(
        bridge,
        vec!["DP-1".to_string(), "DP-2".to_string()],
        "DP-1".to_string(),
    );
    let mut notes = window(CatalogueRef::Native {
        id: "my.taos.notes".to_string(),
    });
    notes.output = "DP-2".to_string();
    notes.desktop = "2".to_string();
    notes.state = WindowState::Maximised;
    notes.stack = 3;
    let site = window(CatalogueRef::Site {
        id: "site:x".to_string(),
    });
    let mut group = window(CatalogueRef::AppGroup {
        group: "g1".to_string(),
        id: "app1".to_string(),
    });
    group.output = "DP-3".to_string();
    let snap = snapshot(vec![notes, site, group]);
    store.write_snapshot(&snap).unwrap();
    let loaded = store.read_current().unwrap();
    assert_eq!(loaded, snap); // roundtrip through the store
    let report = engine.restore(&loaded).unwrap();
    assert_eq!(report.launched.len(), 3);
    assert_eq!(report.placed.len(), 3);
    let logs = logs.borrow();
    assert_eq!(logs.containers, vec!["g1"]);
    assert_eq!(logs.placements[0].1.output, "DP-2");
    assert_eq!(logs.placements[0].1.desktop, "2");
    assert_eq!(
        logs.placements[0].1.geometry,
        Geometry {
            x: 100,
            y: 200,
            w: 800,
            h: 600
        }
    );
    assert_eq!(logs.placements[0].1.state, WindowState::Maximised);
    assert_eq!(logs.placements[0].1.stack, 3);
    assert_eq!(logs.placements[1].1.output, "DP-1"); // site output present
    assert_eq!(logs.placements[2].1.output, "DP-1"); // missing output falls back to primary
}

#[test]
fn corrupt_or_truncated_snapshot_restores_nothing_and_reports() {
    let dir = temp_dir();
    fs::write(dir.join("current.json"), "{ not valid json {{").unwrap();
    let store = SnapshotStore::new(dir.clone());
    assert!(matches!(
        store.read_current().unwrap_err(),
        ReadError::Schema(_)
    ));
    assert!(matches!(
        load_snapshot(&store).unwrap_err(),
        RestoreError::Read(_)
    ));

    let dir = temp_dir();
    fs::write(
        dir.join("current.json"),
        "{\"ver\":1,\"machine_id\":\"m\",\"windows\":[",
    )
    .unwrap();
    let store = SnapshotStore::new(dir.clone());
    assert!(matches!(
        store.read_current().unwrap_err(),
        ReadError::Schema(_)
    ));
}

#[test]
fn app_group_app_is_launched_in_its_group_and_starts_a_stopped_container() {
    let mut bridge = FakeBridge::new();
    let logs = bridge.logs();
    bridge.groups(&["g1"]);
    let mut engine = RestoreEngine::new(bridge, vec!["DP-1".to_string()], "DP-1".to_string());
    let entry = window(CatalogueRef::AppGroup {
        group: "g1".to_string(),
        id: "app1".to_string(),
    });
    let report = engine.restore(&snapshot(vec![entry])).unwrap();
    assert_eq!(report.launched.len(), 1);
    assert_eq!(report.placed.len(), 1);
    let logs = logs.borrow();
    assert_eq!(logs.containers, vec!["g1"]);
    assert_eq!(logs.launched.len(), 1);
}

#[test]
fn tuiui_terminal_reattaches_and_never_starts_a_second_stack() {
    let bridge = FakeBridge::new();
    let logs = bridge.logs();
    let mut engine = RestoreEngine::new(bridge, vec!["DP-1".to_string()], "DP-1".to_string());
    let entry = window(CatalogueRef::Tuiui {
        place: "host:shell".to_string(),
    });
    let report = engine.restore(&snapshot(vec![entry])).unwrap();
    assert_eq!(report.launched.len(), 1); // tuiui open reattaches, once
    assert_eq!(report.placed.len(), 1);
    let logs = logs.borrow();
    assert!(
        logs.containers.is_empty(),
        "tuiui host place starts no container"
    );
    assert_eq!(logs.launched.len(), 1, "never starts a second stack");
}

#[test]
fn elevated_terminal_is_never_in_a_snapshot() {
    let mut elevated = window(CatalogueRef::Native {
        id: "my.taos.sudo".to_string(),
    });
    elevated.elevated = true;
    let mut command_entry = window(CatalogueRef::Native {
        id: "my.taos.notes".to_string(),
    });
    command_entry.command = Some("taos-notes".to_string());
    let normal = window(CatalogueRef::Native {
        id: "my.taos.notes".to_string(),
    });
    let snap = build_snapshot("m".to_string(), vec![elevated, command_entry, normal]);
    assert_eq!(snap.windows.len(), 1);
    assert_eq!(
        snap.windows[0].catalogue,
        CatalogueRef::Native {
            id: "my.taos.notes".to_string()
        }
    );
}

#[test]
fn missing_output_falls_back_to_primary() {
    let mut bridge = FakeBridge::new();
    let logs = bridge.logs();
    bridge.ids(&["my.taos.notes"]);
    let mut engine = RestoreEngine::new(bridge, vec!["DP-2".to_string()], "DP-1".to_string());
    let mut entry = window(CatalogueRef::Native {
        id: "my.taos.notes".to_string(),
    });
    entry.output = "DP-3".to_string();
    let report = engine.restore(&snapshot(vec![entry])).unwrap();
    assert_eq!(report.placed.len(), 1);
    let logs = logs.borrow();
    assert_eq!(logs.placements[0].1.output, "DP-1");
}

#[test]
fn taos_app_state_over_4kb_or_non_json_is_rejected() {
    let dir = temp_dir();
    let current = dir.join("current.json");
    let mut entry = window(CatalogueRef::Native {
        id: "my.taos.notes".to_string(),
    });
    entry.taos_app_state = Some(AppState(json!({
        "pad": "x".repeat(5000)
    })));
    let snap = snapshot(vec![entry]);
    fs::write(&current, to_string(&snap).unwrap()).unwrap();
    let store = SnapshotStore::new(dir.clone());
    assert!(matches!(
        store.read_current().unwrap_err(),
        ReadError::AppState
    ));

    fs::write(&current, "this is not json").unwrap();
    let store = SnapshotStore::new(dir.clone());
    assert!(matches!(
        store.read_current().unwrap_err(),
        ReadError::Schema(_)
    ));
}

#[test]
fn snapshot_symlink_or_oversize_or_unknown_field_restores_nothing() {
    let dir = temp_dir();
    fs::write(dir.join("real.json"), "{}").unwrap();
    unix_fs::symlink(dir.join("real.json"), dir.join("current.json")).unwrap();
    let store = SnapshotStore::new(dir.clone());
    assert!(matches!(
        store.read_current().unwrap_err(),
        ReadError::Symlink
    ));

    let dir = temp_dir();
    fs::write(
        dir.join("current.json"),
        vec![0u8; MAX_SNAPSHOT_BYTES as usize + 1],
    )
    .unwrap();
    let store = SnapshotStore::new(dir.clone());
    assert!(matches!(
        store.read_current().unwrap_err(),
        ReadError::Oversize
    ));

    let dir = temp_dir();
    let json = r#"{"ver":1,"machine_id":"m","windows":[{"catalogue":{"kind":"native","id":"x"},"place":null,"tuiui":false,"elevated":false,"output":"DP-1","output_fallback":[],"desktop":"1","geometry":{"x":0,"y":0,"w":100,"h":100},"state":"active","stack":0,"command":null,"path":null,"taos_app_state":null,"bogus":1}]}"#;
    fs::write(dir.join("current.json"), json).unwrap();
    let store = SnapshotStore::new(dir.clone());
    assert!(matches!(
        store.read_current().unwrap_err(),
        ReadError::Schema(_)
    ));
}

#[test]
fn restore_skips_a_disabled_or_quarantined_app_group() {
    let mut bridge = FakeBridge::new();
    let logs = bridge.logs();
    bridge.groups(&["g1"]);
    bridge.block(&["g1"]);
    let mut engine = RestoreEngine::new(bridge, vec!["DP-1".to_string()], "DP-1".to_string());
    let entry = window(CatalogueRef::AppGroup {
        group: "g1".to_string(),
        id: "app1".to_string(),
    });
    let report = engine.restore(&snapshot(vec![entry])).unwrap();
    assert!(report.launched.is_empty());
    assert_eq!(report.skipped.len(), 1);
    assert_eq!(report.skipped[0].reason, SkipReason::AppGroupBlocked);
    let logs = logs.borrow();
    assert!(logs.containers.is_empty());
    assert!(logs.launched.is_empty());

    let bridge = FakeBridge::new();
    let logs = bridge.logs();
    let mut engine = RestoreEngine::new(bridge, vec!["DP-1".to_string()], "DP-1".to_string());
    let entry = window(CatalogueRef::AppGroup {
        group: "no.such.group".to_string(),
        id: "app1".to_string(),
    });
    let report = engine.restore(&snapshot(vec![entry])).unwrap();
    assert!(report.launched.is_empty());
    assert_eq!(report.skipped[0].reason, SkipReason::UnknownId);
    let logs = logs.borrow();
    assert!(logs.containers.is_empty());
}

#[test]
fn locked_restore_report_contains_no_titles_paths_urls_or_state() {
    let mut bridge = FakeBridge::new();
    let logs = bridge.logs();
    bridge.ids(&["my.taos.notes"]);
    let mut engine = RestoreEngine::new(bridge, vec!["DP-1".to_string()], "DP-1".to_string());
    engine.set_locked(true);
    let launched_entry = window(CatalogueRef::Native {
        id: "my.taos.notes".to_string(),
    });
    let mut skipped_entry = window(CatalogueRef::Native {
        id: "my.taos.secret".to_string(),
    });
    skipped_entry.command = Some("taos-secret".to_string());
    let report = engine
        .restore(&snapshot(vec![launched_entry, skipped_entry]))
        .unwrap();
    let locked = report.locked();
    assert_eq!(locked.launched.len(), 1);
    assert_eq!(locked.launched[0].code, "launched");
    assert_eq!(
        locked.launched[0].catalogue,
        CatalogueRef::Native {
            id: "my.taos.notes".to_string()
        }
    );
    assert_eq!(locked.skipped.len(), 1);
    assert_eq!(locked.skipped[0].code, "command_line");
    assert!(locked
        .launched
        .iter()
        .all(|l| matches!(l.catalogue, CatalogueRef::Native { .. })));
    assert!(locked
        .skipped
        .iter()
        .all(|s| matches!(s.catalogue, CatalogueRef::Native { .. })));
    let logs = logs.borrow();
    assert_eq!(logs.launched.len(), 1);
    assert_eq!(
        logs.launched[0].0,
        CatalogueRef::Native {
            id: "my.taos.notes".to_string()
        }
    );
}
