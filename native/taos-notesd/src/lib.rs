// SPDX-License-Identifier: AGPL-3.0-or-later
//! taos-notesd: the taOS notes engine (UI-less).
//! Vault, parser, index, atomic save, history, watcher, events, CLI.

pub mod vault;
pub mod parser;
pub mod index;
pub mod history;
pub mod watcher;
pub mod events;
pub mod cli;
pub mod error;

pub use error::{Error, Result};
