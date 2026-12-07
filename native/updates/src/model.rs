use chrono::{DateTime, Utc};
use serde::{Deserialize, Serialize};
use uuid::Uuid;

#[derive(Debug, Clone, PartialEq, Eq, Hash, Serialize, Deserialize)]
pub struct ItemId(pub String);

#[derive(Debug, Clone, PartialEq, Eq, Hash, Serialize, Deserialize)]
pub struct MachineId(pub String);

#[derive(Debug, Clone, PartialEq, Eq, Hash, Serialize, Deserialize)]
pub struct OwnerAccount(pub String);

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum ItemKind {
    App,
    Runtime,
    Firmware,
    Config,
    Extension,
}

#[derive(Debug, Clone, Default, PartialEq, Eq, Serialize, Deserialize)]
pub struct Icon {
    pub name: Option<String>,
    pub data: Option<Vec<u8>>,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum Place {
    User,
    System,
    Global,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize, clap::ValueEnum)]
#[serde(rename_all = "snake_case")]
pub enum Group {
    Core,
    Apps,
    Drivers,
    Firmware,
    Custom,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum VersionState {
    Known(String),
    Unknown { reason: String, last_good: Option<DateTime<Utc>> },
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case", tag = "type", content = "value")]
pub enum Source {
    Registry(String),
    Git { url: String, rev: String },
    Local { path: String },
    Ota { channel: String },
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case", tag = "type", content = "value")]
pub enum Verification {
    None,
    Signed,
    Checksum { algorithm: String },
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum Effect {
    None,
    Restart,
    Reboot,
    Reload,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case", tag = "type", content = "value")]
pub enum InUseBy {
    User,
    System,
    Service(String),
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum Rollback {
    Supported,
    Unsupported,
    Manual,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum Policy {
    Auto,
    Manual,
    Hold,
    SecurityOnly,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum State {
    Pending,
    Checking,
    Downloading,
    Applying,
    Applied,
    RolledBack,
    Failed,
    UpToDate,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct Sizes {
    pub download: u64,
    pub installed: u64,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct Item {
    pub id: ItemId,
    pub kind: ItemKind,
    pub name: String,
    pub icon: Icon,
    pub place: Place,
    pub group: Group,
    pub machine: MachineId,
    pub owner_account: OwnerAccount,
    pub installed: Option<String>,
    pub available: Option<String>,
    pub version_state: VersionState,
    pub security: bool,
    pub sizes: Sizes,
    pub notes: String,
    pub published: DateTime<Utc>,
    pub source: Source,
    pub verification: Verification,
    pub effect: Effect,
    pub in_use_by: Vec<InUseBy>,
    pub rollback: Rollback,
    pub policy: Policy,
    pub state: State,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct Status {
    pub total: usize,
    pub up_to_date: usize,
    pub needs_update: usize,
    pub unknown: usize,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct HistoryEntry {
    pub id: Uuid,
    pub item_id: ItemId,
    pub timestamp: DateTime<Utc>,
    pub action: HistoryAction,
    pub version: Option<String>,
    pub details: String,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum HistoryAction {
    Check,
    Apply,
    Rollback,
    Failed,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct ListRequest {
    pub group: Option<Group>,
    pub machine: Option<MachineId>,
    pub all_machines: bool,
    pub needs_me: bool,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct ListResponse {
    pub items: Vec<Item>,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct ShowRequest {
    pub item_id: ItemId,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct ShowResponse {
    pub item: Item,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct HistoryRequest {
    pub item_id: Option<ItemId>,
    pub since: Option<DateTime<Utc>>,
    pub limit: Option<usize>,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct HistoryResponse {
    pub entries: Vec<HistoryEntry>,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct StatusResponse {
    pub status: Status,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(tag = "method", content = "params")]
pub enum Request {
    List(ListRequest),
    Status,
    Show(ShowRequest),
    History(HistoryRequest),
}

#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(tag = "method", content = "result")]
pub enum Response {
    List(ListResponse),
    Status(StatusResponse),
    Show(ShowResponse),
    History(HistoryResponse),
    Error { message: String },
}

impl Item {
    pub fn is_up_to_date(&self) -> bool {
        matches!(&self.version_state, VersionState::Known(available) if self.installed.as_ref() == Some(available))
    }

    pub fn is_unknown(&self) -> bool {
        matches!(&self.version_state, VersionState::Unknown { .. })
    }

    pub fn needs_update(&self) -> bool {
        !self.is_up_to_date() && !self.is_unknown()
    }
}

impl Status {
    pub fn from_items(items: &[Item]) -> Self {
        let total = items.len();
        let up_to_date = items.iter().filter(|i| i.is_up_to_date()).count();
        let needs_update = items.iter().filter(|i| i.needs_update()).count();
        let unknown = items.iter().filter(|i| i.is_unknown()).count();
        
        Self {
            total,
            up_to_date,
            needs_update,
            unknown,
        }
    }
}