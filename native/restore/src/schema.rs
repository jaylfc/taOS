// Snapshot schema for taos-restore.
// Strict (deny_unknown_fields): a snapshot holds catalogue references, never
// command lines or paths, and every field here is part of the documented
// format. Anything not in this schema makes restore refuse the file.

use serde::{Deserialize, Serialize};

pub const SNAPSHOT_VERSION: u64 = 1;

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Eq)]
#[serde(deny_unknown_fields)]
pub struct Snapshot {
    pub ver: u64,
    pub machine_id: String,
    pub windows: Vec<WindowEntry>,
}

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Eq)]
#[serde(tag = "kind", deny_unknown_fields)]
pub enum CatalogueRef {
    Native { id: String },
    Site { id: String },
    AppGroup { group: String, id: String },
    Tuiui { place: String },
}

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Eq)]
#[serde(deny_unknown_fields)]
pub struct WindowEntry {
    pub catalogue: CatalogueRef,
    #[serde(default)]
    pub place: Option<String>,
    #[serde(default)]
    pub tuiui: bool,
    #[serde(default)]
    pub elevated: bool,
    pub output: String,
    #[serde(default)]
    pub output_fallback: Vec<String>,
    pub desktop: String,
    pub geometry: Geometry,
    pub state: WindowState,
    #[serde(default)]
    pub stack: u32,
    #[serde(default)]
    pub command: Option<String>,
    #[serde(default)]
    pub path: Option<String>,
    #[serde(default)]
    pub taos_app_state: Option<AppState>,
}

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Eq)]
#[serde(deny_unknown_fields)]
pub struct Geometry {
    pub x: i32,
    pub y: i32,
    pub w: u32,
    pub h: u32,
}

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Eq)]
#[serde(rename_all = "snake_case")]
pub enum WindowState {
    Active,
    Minimised,
    Maximised,
    Fullscreen,
    Tiled,
}

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Eq)]
#[serde(transparent)]
pub struct AppState(pub serde_json::Value);

impl AppState {
    pub fn value(&self) -> &serde_json::Value {
        &self.0
    }
}

impl From<serde_json::Value> for AppState {
    fn from(value: serde_json::Value) -> Self {
        AppState(value)
    }
}
