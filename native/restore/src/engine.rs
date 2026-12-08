// Restore engine: snapshot, catalogue-only restore, placement by activation
// token and the restore report.

use crate::schema::{Snapshot, WindowEntry, WindowState};
use crate::store::{ReadError, SnapshotStore, WriteError};
use std::collections::HashSet;

#[derive(Debug, thiserror::Error)]
pub enum RestoreError {
    #[error("store read: {0}")]
    Read(#[from] ReadError),
    #[error("store write: {0}")]
    Write(#[from] WriteError),
    #[error("bridge: {0}")]
    Bridge(String),
}

pub trait Bridge {
    /// True when a native or site app id is known to the catalogue.
    fn contains_native_or_site(&self, id: &str) -> bool;
    /// True when an app group is known.
    fn contains_group(&self, group: &str) -> bool;
    /// True when the group is disabled or quarantined: never start it.
    fn group_blocked(&self, group: &str) -> bool;
    /// Launch a catalogue reference, handing it an activation token the bridge
    /// uses to match the new window for placement.
    fn launch(&mut self, ref_: &crate::schema::CatalogueRef, token: &str) -> Result<(), String>;
    /// Start an app group container if it is stopped.
    fn start_container(&mut self, group: &str) -> Result<(), String>;
    /// Register a placement to apply when the window carrying token appears.
    fn register_placement(&mut self, token: &str, placement: &Placement) -> Result<(), String>;
}

#[derive(Debug, Clone)]
pub struct Placement {
    pub output: String,
    pub desktop: String,
    pub geometry: crate::schema::Geometry,
    pub state: WindowState,
    pub stack: u32,
}

#[derive(Debug, Clone)]
pub struct LaunchEntry {
    pub catalogue: crate::schema::CatalogueRef,
    pub token: String,
}

#[derive(Debug, Clone)]
pub struct PlacedEntry {
    pub token: String,
    pub placement: Placement,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub enum SkipReason {
    CommandLine,
    Path,
    UnknownId,
    AppGroupBlocked,
    Elevated,
}

#[derive(Debug, Clone)]
pub struct SkippedEntry {
    pub catalogue: crate::schema::CatalogueRef,
    pub reason: SkipReason,
}

#[derive(Debug, Clone)]
pub struct RestoreReport {
    pub launched: Vec<LaunchEntry>,
    pub placed: Vec<PlacedEntry>,
    pub skipped: Vec<SkippedEntry>,
}

impl RestoreReport {
    /// Redacted view used while the session is locked: catalogue ids and
    /// status or reason codes only, never titles, paths, URLs or app state.
    pub fn locked(&self) -> LockedReport {
        LockedReport {
            launched: self
                .launched
                .iter()
                .map(|e| LaunchedCode {
                    catalogue: e.catalogue.clone(),
                    code: "launched".to_string(),
                })
                .collect(),
            skipped: self
                .skipped
                .iter()
                .map(|e| SkippedCode {
                    catalogue: e.catalogue.clone(),
                    code: reason_code(&e.reason).to_string(),
                })
                .collect(),
        }
    }
}

#[derive(Debug, Clone)]
pub struct LockedReport {
    pub launched: Vec<LaunchedCode>,
    pub skipped: Vec<SkippedCode>,
}

#[derive(Debug, Clone)]
pub struct LaunchedCode {
    pub catalogue: crate::schema::CatalogueRef,
    pub code: String,
}

#[derive(Debug, Clone)]
pub struct SkippedCode {
    pub catalogue: crate::schema::CatalogueRef,
    pub code: String,
}

fn reason_code(reason: &SkipReason) -> &'static str {
    match reason {
        SkipReason::CommandLine => "command_line",
        SkipReason::Path => "path",
        SkipReason::UnknownId => "unknown_id",
        SkipReason::AppGroupBlocked => "app_group_blocked",
        SkipReason::Elevated => "elevated",
    }
}

pub struct RestoreEngine<B: Bridge> {
    bridge: B,
    outputs: HashSet<String>,
    primary: String,
    locked: bool,
}

impl<B: Bridge> RestoreEngine<B> {
    pub fn new(bridge: B, outputs: impl IntoIterator<Item = String>, primary: String) -> Self {
        RestoreEngine {
            bridge,
            outputs: outputs.into_iter().collect(),
            primary,
            locked: false,
        }
    }

    pub fn set_locked(&mut self, locked: bool) {
        self.locked = locked;
    }

    /// Restore a validated snapshot. Launches only catalogue ids, applies
    /// placement by activation token and reports launched / placed / skipped.
    pub fn restore(&mut self, snapshot: &Snapshot) -> Result<RestoreReport, RestoreError> {
        let mut report = RestoreReport {
            launched: vec![],
            placed: vec![],
            skipped: vec![],
        };
        for entry in &snapshot.windows {
            self.restore_entry(entry, &mut report);
        }
        Ok(report)
    }

    fn resolve_output(&self, entry: &WindowEntry) -> String {
        for cand in std::iter::once(&entry.output).chain(entry.output_fallback.iter()) {
            if self.outputs.contains(cand) {
                return cand.clone();
            }
        }
        self.primary.clone()
    }

    fn placement_for(&self, entry: &WindowEntry) -> Placement {
        Placement {
            output: self.resolve_output(entry),
            desktop: entry.desktop.clone(),
            geometry: entry.geometry.clone(),
            state: entry.state.clone(),
            stack: entry.stack,
        }
    }

    fn restore_entry(&mut self, entry: &WindowEntry, report: &mut RestoreReport) {
        if entry.elevated {
            report.skipped.push(SkippedEntry {
                catalogue: entry.catalogue.clone(),
                reason: SkipReason::Elevated,
            });
            return;
        }
        if entry.command.is_some() {
            report.skipped.push(SkippedEntry {
                catalogue: entry.catalogue.clone(),
                reason: SkipReason::CommandLine,
            });
            return;
        }
        if entry.path.is_some() {
            report.skipped.push(SkippedEntry {
                catalogue: entry.catalogue.clone(),
                reason: SkipReason::Path,
            });
            return;
        }
        match &entry.catalogue {
            crate::schema::CatalogueRef::Native { id }
            | crate::schema::CatalogueRef::Site { id } => {
                if !self.bridge.contains_native_or_site(id) {
                    report.skipped.push(SkippedEntry {
                        catalogue: entry.catalogue.clone(),
                        reason: SkipReason::UnknownId,
                    });
                    return;
                }
            }
            crate::schema::CatalogueRef::AppGroup { group, .. } => {
                if self.bridge.group_blocked(group) {
                    report.skipped.push(SkippedEntry {
                        catalogue: entry.catalogue.clone(),
                        reason: SkipReason::AppGroupBlocked,
                    });
                    return;
                }
                if !self.bridge.contains_group(group) {
                    report.skipped.push(SkippedEntry {
                        catalogue: entry.catalogue.clone(),
                        reason: SkipReason::UnknownId,
                    });
                    return;
                }
                let _ = self.bridge.start_container(group);
            }
            crate::schema::CatalogueRef::Tuiui { .. } => {}
        }
        let token = uuid::Uuid::new_v4().to_string();
        let placement = self.placement_for(entry);
        if self.bridge.launch(&entry.catalogue, &token).is_err() {
            report.skipped.push(SkippedEntry {
                catalogue: entry.catalogue.clone(),
                reason: SkipReason::UnknownId,
            });
            return;
        }
        let _ = self.bridge.register_placement(&token, &placement);
        report.launched.push(LaunchEntry {
            catalogue: entry.catalogue.clone(),
            token: token.clone(),
        });
        report.placed.push(PlacedEntry { token, placement });
    }
}

/// Build a snapshot from live window entries. Elevated terminals, command-line
/// entries and path entries are never snapshotted: a snapshot holds catalogue
/// references, never commands, so it cannot become a way to run something at
/// restore time.
pub fn build_snapshot(machine_id: String, windows: Vec<WindowEntry>) -> Snapshot {
    let windows: Vec<WindowEntry> = windows
        .into_iter()
        .filter(|w| !w.elevated && w.command.is_none() && w.path.is_none())
        .collect();
    Snapshot {
        ver: crate::schema::SNAPSHOT_VERSION,
        machine_id,
        windows,
    }
}

/// Save a snapshot through the store (atomic, 0600 in 0700 dir, last 10 kept).
pub fn save_snapshot(store: &SnapshotStore, snapshot: &Snapshot) -> Result<(), RestoreError> {
    store.write_snapshot(snapshot).map_err(RestoreError::Write)
}

/// Read and validate a snapshot through the store (O_NOFOLLOW, 1 MB cap,
/// strict schema, 4 KB app state).
pub fn load_snapshot(store: &SnapshotStore) -> Result<Snapshot, RestoreError> {
    store.read_current().map_err(RestoreError::Read)
}
