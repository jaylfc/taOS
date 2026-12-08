//! taOS session snapshot and restore engine (taos-restore).
//!
//! Snapshots are written continuously to ~/.local/state/taos/session/ (0700
//! directory, 0600 files, last 10 kept, atomic write+fsync+rename). Reads
//! open with O_NOFOLLOW semantics, a 1 MB size cap and a strict schema that
//! denies unknown fields. Restore launches only catalogue ids and applies
//! placement through a bridge matched by an activation token. The restore
//! report holds only catalogue ids and status/reason codes while locked.

pub mod engine;
pub mod schema;
pub mod store;

pub use engine::{Bridge, Placement, RestoreEngine, RestoreError, RestoreReport};
pub use schema::{AppState, CatalogueRef, Geometry, Snapshot, WindowEntry, WindowState};
pub use store::{ReadError, SnapshotStore, WriteError, MAX_APP_STATE_BYTES, MAX_SNAPSHOT_BYTES};
