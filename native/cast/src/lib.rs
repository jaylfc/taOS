// SPDX-License-Identifier: AGPL-3.0-or-later
//! taos-cast as a library: the pieces the other desktop-session engines reuse
//! (virtual output handling over swaymsg, the restore-state file, idempotent
//! restore, the watchdog). The `taos-cast` binary is a thin CLI over them.

pub mod cli;
pub mod codeview;
pub mod engine;
pub mod restore;
pub mod slrw;
pub mod state;
pub mod supervise;
pub mod sway;
pub mod tied;
