// SPDX-License-Identifier: AGPL-3.0-or-later
//! Cluster operations: workers (three tiers), capability map, resource inventory,
//! devices, optimiser advice.
//!
//! Sources: `tinyagentos/routes/cluster.py`, `routes/cluster_map.py`,
//! `routes/cluster_resources.py`, `routes/devices.py`, `routes/cluster_capability.py`,
//! `cluster/optimiser.py`.
//!
//! The workers list has three tiers depending on the caller:
//! * Reduced (member): name, status, tier_id, kind
//! * ClusterRead (token with `cluster_read` scope): adds capabilities, backends (allowlisted),
//!   resources, free_vram_mb, models
//! * Full (admin or headless token): everything including pairing state, hardware, leases

use serde::{Deserialize, Serialize};
use serde_json::Value;

use crate::client::{Client, Req};
use crate::error::Result;
use crate::models::{WorkerBackend, WorkerState};
use crate::util::{encode_segment, lenient_vec, string_enum};

string_enum! {
    /// Worker kind as the server reports it.
    pub enum WorkerKind {
        Worker => "worker",
        Device => "device",
    }
}

/// Liveness derived from heartbeat age (mirrors server thresholds).
#[derive(Debug, Clone, Copy, PartialEq, Eq, Deserialize, Serialize)]
pub enum Liveness {
    /// Heartbeat under 60 s old.
    Online,
    /// Under 300 s old.
    Stale,
    /// 300 s or older.
    Offline,
    /// No heartbeat recorded.
    Unknown,
}

/// A cluster worker with tier-appropriate fields.
///
/// The server returns different shapes depending on the caller's auth tier.
/// This struct holds the union; missing fields are empty/None.
#[derive(Debug, Clone, PartialEq, Deserialize, Serialize, Default)]
pub struct ClusterWorker {
    /// Worker name.
    #[serde(default)]
    pub name: String,
    /// Worker base URL.
    #[serde(default)]
    pub url: Option<String>,
    /// Server-side state.
    #[serde(default)]
    pub status: WorkerState,
    /// `worker` or `device`.
    #[serde(default)]
    pub kind: Option<WorkerKind>,
    /// Hardware tier id.
    #[serde(default)]
    pub tier_id: Option<String>,
    /// `linux`, `windows`, `macos`.
    #[serde(default)]
    pub platform: Option<String>,
    /// Last heartbeat, epoch seconds.
    #[serde(default)]
    pub last_heartbeat: Option<f64>,
    /// Backends (full or allowlisted for cluster_read).
    #[serde(default, deserialize_with = "lenient_vec")]
    pub backends: Vec<WorkerBackend>,
    /// Flat list of loaded models (older workers).
    #[serde(default, deserialize_with = "lenient_vec")]
    pub models: Vec<String>,
    /// What the worker can do now.
    #[serde(default, deserialize_with = "lenient_vec")]
    pub capabilities: Vec<String>,
    /// What it could do after loading more (admin tier).
    #[serde(default, deserialize_with = "lenient_vec")]
    pub potential_capabilities: Vec<String>,
    /// Hardware details (admin tier).
    #[serde(default)]
    pub hardware: Option<WorkerHardware>,
    /// Free VRAM in MB (cluster_read and admin).
    #[serde(default)]
    pub free_vram_mb: Option<i64>,
    /// Used VRAM in MB (admin tier).
    #[serde(default)]
    pub used_vram_mb: Option<i64>,
    /// Pairing state (admin tier): true if the worker's signing key is revoked.
    #[serde(default)]
    pub revoked: Option<bool>,
    /// Pairing state (admin tier): true if the worker is blocked from re-pairing.
    #[serde(default)]
    pub blocked: Option<bool>,
    /// Pairing state (admin tier): true if the worker has a live signing key.
    #[serde(default)]
    pub live_token: Option<bool>,
    /// Load (0.0-1.0, admin tier).
    #[serde(default)]
    pub load: Option<f64>,
    /// Resources / resource classes (cluster_read and admin).
    #[serde(default, deserialize_with = "lenient_vec")]
    pub resources: Vec<String>,
}

impl ClusterWorker {
    /// Liveness from `last_heartbeat` against `now` (epoch seconds).
    pub fn liveness(&self, now: f64) -> Liveness {
        match self.last_heartbeat {
            Some(hb) if hb > 0.0 => {
                let age = now - hb;
                if age < 60.0 {
                    Liveness::Online
                } else if age < 300.0 {
                    Liveness::Stale
                } else {
                    Liveness::Offline
                }
            }
            _ => Liveness::Unknown,
        }
    }

    /// True when the worker has a live signing key (not revoked or blocked).
    pub fn has_live_token(&self) -> bool {
        !self.is_revoked() && !self.is_blocked()
    }

    /// True when the worker is explicitly revoked.
    pub fn is_revoked(&self) -> bool {
        self.revoked.unwrap_or(false)
    }

    /// True when the worker is explicitly blocked.
    pub fn is_blocked(&self) -> bool {
        self.blocked.unwrap_or(false)
    }
}

/// Hardware details (admin tier).
#[derive(Debug, Clone, PartialEq, Deserialize, Serialize, Default)]
pub struct WorkerHardware {
    /// Total RAM in MB.
    #[serde(default)]
    pub ram_mb: u64,
    /// CPU info as a JSON object.
    #[serde(default)]
    pub cpu: Value,
    /// GPU info as a JSON object.
    #[serde(default)]
    pub gpu: Value,
    /// NPU info as a JSON object.
    #[serde(default)]
    pub npu: Value,
    /// Disk info as a JSON object.
    #[serde(default)]
    pub disk: Value,
}

/// Capability map response (`GET /api/cluster/map`).
#[derive(Debug, Clone, PartialEq, Deserialize, Serialize, Default)]
pub struct CapabilityMap {
    /// Generation timestamp (epoch seconds).
    #[serde(default)]
    pub generated_at: f64,
    /// Per-node detail.
    #[serde(default, deserialize_with = "lenient_vec")]
    pub nodes: Vec<CapabilityNode>,
    /// Capability buckets across the cluster.
    #[serde(default, deserialize_with = "lenient_vec")]
    pub capabilities: Vec<CapabilityBucket>,
}

/// One node in the capability map.
#[derive(Debug, Clone, PartialEq, Deserialize, Serialize, Default)]
pub struct CapabilityNode {
    /// Worker name.
    #[serde(default)]
    pub name: String,
    /// Worker base URL.
    #[serde(default)]
    pub url: Option<String>,
    /// `linux`, `windows`, `macos`.
    #[serde(default)]
    pub platform: Option<String>,
    /// Server-reported status (e.g. `online`, `offline`, `draining`).
    #[serde(default)]
    pub status: String,
    /// Health derived from heartbeat age (`online`, `stale`, `offline`, `unknown`).
    #[serde(default)]
    pub health: String,
    /// Last heartbeat, epoch seconds.
    #[serde(default)]
    pub last_heartbeat: Option<f64>,
    /// Heartbeat age in seconds.
    #[serde(default)]
    pub heartbeat_age_s: Option<f64>,
    /// Load (0.0-1.0).
    #[serde(default)]
    pub load: Option<f64>,
    /// Hardware tier id.
    #[serde(default)]
    pub tier_id: String,
    /// Hardware summary.
    #[serde(default)]
    pub hardware: NodeHardware,
    /// VRAM summary.
    #[serde(default)]
    pub vram: NodeVram,
    /// Capabilities currently served.
    #[serde(default, deserialize_with = "lenient_vec")]
    pub capabilities: Vec<String>,
    /// Capabilities the hardware could support.
    #[serde(default, deserialize_with = "lenient_vec")]
    pub potential_capabilities: Vec<String>,
    /// Backend summaries.
    #[serde(default, deserialize_with = "lenient_vec")]
    pub backends: Vec<NodeBackend>,
    /// Per-model placement rows.
    #[serde(default, deserialize_with = "lenient_vec")]
    pub placement: Vec<PlacementRow>,
    /// Active GPU leases.
    #[serde(default, deserialize_with = "lenient_vec")]
    pub leases: Vec<NodeLease>,
}

/// Hardware summary for a capability map node.
#[derive(Debug, Clone, PartialEq, Deserialize, Serialize, Default)]
pub struct NodeHardware {
    /// Total RAM in MB.
    #[serde(default)]
    pub ram_mb: u64,
    /// CPU info as a JSON object.
    #[serde(default)]
    pub cpu: Value,
    /// GPU info as a JSON object.
    #[serde(default)]
    pub gpu: Value,
    /// NPU info as a JSON object.
    #[serde(default)]
    pub npu: Value,
    /// Disk info as a JSON object.
    #[serde(default)]
    pub disk: Value,
}

/// VRAM summary for a capability map node.
#[derive(Debug, Clone, PartialEq, Deserialize, Serialize, Default)]
pub struct NodeVram {
    /// Free VRAM in MB.
    #[serde(default)]
    pub free_mb: Option<i64>,
    /// Used VRAM in MB.
    #[serde(default)]
    pub used_mb: Option<i64>,
    /// Total VRAM in MB.
    #[serde(default)]
    pub total_mb: Option<i64>,
}

/// Backend summary in the capability map.
#[derive(Debug, Clone, PartialEq, Deserialize, Serialize, Default)]
pub struct NodeBackend {
    /// Backend name.
    #[serde(default)]
    pub name: String,
    /// Backend type (e.g. `ollama`, `vllm`).
    #[serde(default)]
    pub type_: String,
    /// Backend type (alias for `type_` for JSON compatibility).
    #[serde(rename = "type", default)]
    pub kind: String,
    /// Backend status (e.g. `ok`, `running`, `stopped`).
    #[serde(default)]
    pub status: String,
    /// Capabilities this backend provides.
    #[serde(default, deserialize_with = "lenient_vec")]
    pub capabilities: Vec<String>,
    /// Total models in the backend's catalog.
    #[serde(default)]
    pub model_count: usize,
    /// Models declared as available in the manifest.
    #[serde(default)]
    pub available_model_count: usize,
}

/// One model placement row.
#[derive(Debug, Clone, PartialEq, Deserialize, Serialize, Default)]
pub struct PlacementRow {
    /// Model identifier.
    #[serde(default)]
    pub model_id: String,
    /// Capability this model provides.
    #[serde(default)]
    pub capability: String,
    /// Backend name.
    #[serde(default)]
    pub backend: String,
    /// Backend type.
    #[serde(default)]
    pub backend_type: String,
    /// Backend status.
    #[serde(default)]
    pub backend_status: String,
    /// `loaded` or `installed`.
    #[serde(default)]
    pub state: String,
    /// VRAM required in GB.
    #[serde(default)]
    pub vram_required_gb: f64,
    /// Health check URL.
    #[serde(default)]
    pub health_url: String,
}

/// Active GPU lease on a node.
#[derive(Debug, Clone, PartialEq, Deserialize, Serialize, Default)]
pub struct NodeLease {
    /// Lease identifier.
    #[serde(default)]
    pub lease_id: String,
    /// Resource identifier (e.g. `worker:gpu:0`).
    #[serde(default)]
    pub resource_id: String,
    /// Caller that holds the lease.
    #[serde(default)]
    pub caller: String,
    /// Lease expiry time (epoch seconds).
    #[serde(default)]
    pub expires_at: f64,
    /// VRAM required by the lease in MB.
    #[serde(default)]
    pub required_vram_mb: i64,
}

/// Capability bucket: active / installed / potential nodes.
#[derive(Debug, Clone, PartialEq, Deserialize, Serialize, Default)]
pub struct CapabilityBucket {
    /// Capability name.
    #[serde(default)]
    pub capability: String,
    /// Nodes actively serving this capability.
    #[serde(default, deserialize_with = "lenient_vec")]
    pub active_nodes: Vec<String>,
    /// Nodes with the capability installed but not serving.
    #[serde(default, deserialize_with = "lenient_vec")]
    pub installed_nodes: Vec<String>,
    /// Nodes whose hardware could support this capability.
    #[serde(default, deserialize_with = "lenient_vec")]
    pub potential_nodes: Vec<String>,
}

/// Resource inventory response (`GET /api/cluster/resources`).
#[derive(Debug, Clone, PartialEq, Deserialize, Serialize, Default)]
pub struct ResourceInventory {
    /// Generation timestamp (epoch seconds).
    #[serde(default)]
    pub generated_at: f64,
    /// Flat list of all resources.
    #[serde(default, deserialize_with = "lenient_vec")]
    pub resources: Vec<ResourceRow>,
    /// Source errors encountered during aggregation.
    #[serde(default, deserialize_with = "lenient_vec")]
    pub errors: Vec<String>,
}

/// One resource row.
#[derive(Debug, Clone, PartialEq, Deserialize, Serialize, Default)]
pub struct ResourceRow {
    /// `<type>:<name>` except backends are `backend:<worker>:<name>`.
    #[serde(default)]
    pub id: String,
    /// `agent` / `backend` / `app` / `controller`.
    #[serde(default)]
    pub type_: String,
    /// Resource name.
    #[serde(default)]
    pub name: String,
    /// Worker name.
    #[serde(default)]
    pub worker: String,
    /// Project id, if any.
    #[serde(default)]
    pub project: Option<String>,
    /// `running` / `stopped` / `frozen` / `unknown`.
    #[serde(default)]
    pub state: String,
    /// CPU cores allocated.
    #[serde(default)]
    pub cpu_cores: Option<i64>,
    /// Memory in MB.
    #[serde(default)]
    pub memory_mb: Option<i64>,
    /// Warning messages.
    #[serde(default, deserialize_with = "lenient_vec")]
    pub warnings: Vec<String>,
}

/// Device row (`GET /api/devices`).
#[derive(Debug, Clone, PartialEq, Deserialize, Serialize, Default)]
pub struct Device {
    /// Device identifier.
    #[serde(default)]
    pub device_id: String,
    /// Platform (`ios`, `watchos`, `android`, `wearos`).
    #[serde(default)]
    pub platform: String,
    /// User-facing display name.
    #[serde(default)]
    pub display_name: String,
    /// Push token (APNs token URL for Android, empty for others).
    #[serde(default)]
    pub push_token: String,
    /// True if the device's scoped token is revoked.
    #[serde(default)]
    pub revoked: bool,
    /// True if the device is blocked from re-pairing.
    #[serde(default)]
    pub blocked: bool,
    /// True if the device has a live scoped token (not revoked or blocked).
    #[serde(default)]
    pub live_token: bool,
    /// Creation time (epoch seconds).
    #[serde(default)]
    pub created_at: f64,
}

/// Device list response.
#[derive(Debug, Clone, PartialEq, Deserialize, Serialize, Default)]
pub struct DeviceList {
    /// List of devices.
    #[serde(default, deserialize_with = "lenient_vec")]
    pub items: Vec<Device>,
}

/// Optimiser suggestion.
#[derive(Debug, Clone, PartialEq, Deserialize, Serialize, Default)]
pub struct OptimiserSuggestion {
    /// Model or service name.
    #[serde(default)]
    pub model: String,
    /// Current worker (if any).
    #[serde(default)]
    pub current: Option<String>,
    /// Suggested worker.
    #[serde(default)]
    pub suggested: String,
    /// Reason for the suggestion.
    #[serde(default)]
    pub reason: String,
    /// Expected improvement.
    #[serde(default)]
    pub improvement: String,
}

/// Optimiser response (`GET /api/cluster/optimise`).
#[derive(Debug, Clone, PartialEq, Deserialize, Serialize, Default)]
pub struct OptimiserAdvice {
    /// List of suggestions.
    #[serde(default, deserialize_with = "lenient_vec")]
    pub suggestions: Vec<OptimiserSuggestion>,
    /// Summary text.
    #[serde(default)]
    pub summary: String,
    /// Worker summaries.
    #[serde(default, deserialize_with = "lenient_vec")]
    pub workers: Vec<OptimiserWorker>,
}

/// Worker summary in optimiser response.
#[derive(Debug, Clone, PartialEq, Deserialize, Serialize, Default)]
pub struct OptimiserWorker {
    /// Worker name.
    #[serde(default)]
    pub name: String,
    /// Worker status.
    #[serde(default)]
    pub status: String,
    /// Platform.
    #[serde(default)]
    pub platform: Option<String>,
    /// Load (0.0-1.0).
    #[serde(default)]
    pub load: Option<f64>,
    /// Capabilities.
    #[serde(default, deserialize_with = "lenient_vec")]
    pub capabilities: Vec<String>,
    /// Human-readable hardware summary.
    #[serde(default)]
    pub hardware_summary: String,
}

/// Cluster calls. Obtain with [`Client::cluster`].
#[derive(Debug, Clone)]
pub struct Cluster {
    client: Client,
}

impl Client {
    /// Cluster calls.
    pub fn cluster(&self) -> Cluster {
        Cluster {
            client: self.clone(),
        }
    }
}

impl Cluster {
    /// `GET /api/cluster/workers`.
    ///
    /// Returns the tier appropriate to the caller's credentials (reduced, cluster_read, or full).
    pub async fn workers(&self) -> Result<Vec<ClusterWorker>> {
        self.client.json(Req::get("/api/cluster/workers")).await
    }

    /// `POST /api/cluster/workers/{name}/revoke`.
    pub async fn revoke_worker(&self, name: &str) -> Result<RevokeResult> {
        let req = Req::post(format!("/api/cluster/workers/{}/revoke", encode_segment(name)));
        self.client.json(req).await
    }

    /// `POST /api/cluster/workers/{name}/block`.
    pub async fn block_worker(&self, name: &str) -> Result<BlockResult> {
        let req = Req::post(format!("/api/cluster/workers/{}/block", encode_segment(name)));
        self.client.json(req).await
    }

    /// `POST /api/cluster/workers/{name}/unblock`.
    pub async fn unblock_worker(&self, name: &str) -> Result<UnblockResult> {
        let req = Req::post(format!("/api/cluster/workers/{}/unblock", encode_segment(name)));
        self.client.json(req).await
    }

    /// `DELETE /api/cluster/workers/{name}`.
    pub async fn remove_worker(&self, name: &str) -> Result<RemoveResult> {
        let req = Req::delete(format!("/api/cluster/workers/{}", encode_segment(name)));
        self.client.json(req).await
    }

    /// `POST /api/cluster/workers/{name}/drain`.
    pub async fn drain_worker(&self, name: &str) -> Result<DrainResult> {
        let req = Req::post(format!("/api/cluster/workers/{}/drain", encode_segment(name)));
        self.client.json(req).await
    }

    /// `POST /api/cluster/workers/{name}/cancel-drain`.
    pub async fn cancel_drain(&self, name: &str) -> Result<DrainResult> {
        let req = Req::post(format!("/api/cluster/workers/{}/cancel-drain", encode_segment(name)));
        self.client.json(req).await
    }

    /// `POST /api/cluster/workers/{name}/update`.
    pub async fn update_worker(&self, name: &str) -> Result<UpdateResult> {
        let req = Req::post(format!("/api/cluster/workers/{}/update", encode_segment(name)));
        self.client.json(req).await
    }

    /// `POST /api/cluster/update-all`.
    pub async fn update_all_workers(&self) -> Result<UpdateAllResult> {
        let req = Req::post("/api/cluster/update-all");
        self.client.json(req).await
    }

    /// `GET /api/cluster/map`.
    pub async fn capability_map(&self) -> Result<CapabilityMap> {
        self.client.json(Req::get("/api/cluster/map")).await
    }

    /// `GET /api/cluster/resources`.
    pub async fn resources(&self) -> Result<ResourceInventory> {
        self.client.json(Req::get("/api/cluster/resources")).await
    }

    /// `GET /api/devices`.
    pub async fn devices(&self) -> Result<DeviceList> {
        self.client.json(Req::get("/api/devices")).await
    }

    /// `DELETE /api/devices/{device_id}`.
    pub async fn revoke_device(&self, device_id: &str) -> Result<RevokeDeviceResult> {
        let req = Req::delete(format!("/api/devices/{}", encode_segment(device_id)));
        self.client.json(req).await
    }

    /// `POST /api/devices/{device_id}/block`.
    pub async fn block_device(&self, device_id: &str) -> Result<BlockDeviceResult> {
        let req = Req::post(format!("/api/devices/{}/block", encode_segment(device_id)));
        self.client.json(req).await
    }

    /// `POST /api/devices/{device_id}/unblock`.
    pub async fn unblock_device(&self, device_id: &str) -> Result<UnblockDeviceResult> {
        let req = Req::post(format!("/api/devices/{}/unblock", encode_segment(device_id)));
        self.client.json(req).await
    }

    /// `GET /api/cluster/optimise`.
    pub async fn optimise(&self) -> Result<OptimiserAdvice> {
        self.client.json(Req::get("/api/cluster/optimise")).await
    }
}

/// `POST /api/cluster/workers/{name}/revoke` reply.
#[derive(Debug, Clone, PartialEq, Deserialize, Serialize, Default)]
pub struct RevokeResult {
    /// True if the worker was revoked.
    #[serde(default)]
    pub revoked: bool,
    /// True if the revocation changed the state.
    #[serde(default)]
    pub changed: bool,
}

/// `POST /api/cluster/workers/{name}/block` reply.
#[derive(Debug, Clone, PartialEq, Deserialize, Serialize, Default)]
pub struct BlockResult {
    /// True if the worker was blocked.
    #[serde(default)]
    pub blocked: bool,
    /// True if the block changed the state.
    #[serde(default)]
    pub changed: bool,
}

/// `POST /api/cluster/workers/{name}/unblock` reply.
#[derive(Debug, Clone, PartialEq, Deserialize, Serialize, Default)]
pub struct UnblockResult {
    /// True if the worker was unblocked.
    #[serde(default)]
    pub unblocked: bool,
    /// True if the unblock changed the state.
    #[serde(default)]
    pub changed: bool,
}

/// `DELETE /api/cluster/workers/{name}` reply.
#[derive(Debug, Clone, PartialEq, Deserialize, Serialize, Default)]
pub struct RemoveResult {
    /// Status text (e.g. `removed`).
    #[serde(default)]
    pub status: String,
    /// Worker name.
    #[serde(default)]
    pub name: String,
    /// Names of agents that were unpinned.
    #[serde(default, deserialize_with = "lenient_vec")]
    pub unpinned_agents: Vec<String>,
}

/// `POST /api/cluster/workers/{name}/drain` or `cancel-drain` reply.
#[derive(Debug, Clone, PartialEq, Deserialize, Serialize, Default)]
pub struct DrainResult {
    /// Status text (e.g. `draining`, `drain_cancelled`).
    #[serde(default)]
    pub status: String,
    /// Worker name.
    #[serde(default)]
    pub name: String,
}

/// `POST /api/cluster/workers/{name}/update` reply.
#[derive(Debug, Clone, PartialEq, Deserialize, Serialize, Default)]
pub struct UpdateResult {
    /// Status text.
    #[serde(default)]
    pub status: String,
    /// Worker name.
    #[serde(default)]
    pub name: String,
    /// Job id for polling.
    #[serde(default)]
    pub job_id: Option<String>,
}

/// `POST /api/cluster/update-all` reply.
#[derive(Debug, Clone, PartialEq, Deserialize, Serialize, Default)]
pub struct UpdateAllResult {
    /// Status text.
    #[serde(default)]
    pub status: String,
    /// Per-worker jobs.
    #[serde(default)]
    pub jobs: Vec<UpdateJob>,
}

/// One job in update-all response.
#[derive(Debug, Clone, PartialEq, Deserialize, Serialize, Default)]
pub struct UpdateJob {
    /// Worker name.
    #[serde(default)]
    pub name: String,
    /// Job id.
    #[serde(default)]
    pub job_id: String,
}

/// `DELETE /api/devices/{device_id}` reply.
#[derive(Debug, Clone, PartialEq, Deserialize, Serialize, Default)]
pub struct RevokeDeviceResult {
    /// True if the device was revoked.
    #[serde(default)]
    pub revoked: bool,
}

/// `POST /api/devices/{device_id}/block` reply.
#[derive(Debug, Clone, PartialEq, Deserialize, Serialize, Default)]
pub struct BlockDeviceResult {
    /// True if the device was blocked.
    #[serde(default)]
    pub blocked: bool,
    /// True if the block changed the state.
    #[serde(default)]
    pub changed: bool,
}

/// `POST /api/devices/{device_id}/unblock` reply.
#[derive(Debug, Clone, PartialEq, Deserialize, Serialize, Default)]
pub struct UnblockDeviceResult {
    /// True if the device was unblocked.
    #[serde(default)]
    pub unblocked: bool,
    /// True if the unblock changed the state.
    #[serde(default)]
    pub changed: bool,
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn worker_liveness_thresholds() {
        let now = 1000.0;
        let mut w = ClusterWorker::default();
        w.last_heartbeat = Some(950.0); // 50s ago
        assert_eq!(w.liveness(now), Liveness::Online);
        w.last_heartbeat = Some(750.0); // 250s ago
        assert_eq!(w.liveness(now), Liveness::Stale);
        w.last_heartbeat = Some(600.0); // 400s ago
        assert_eq!(w.liveness(now), Liveness::Offline);
        w.last_heartbeat = Some(0.0);
        assert_eq!(w.liveness(now), Liveness::Unknown);
        w.last_heartbeat = None;
        assert_eq!(w.liveness(now), Liveness::Unknown);
    }

    #[test]
    fn worker_token_state() {
        let mut w = ClusterWorker::default();
        assert!(w.has_live_token());
        assert!(!w.is_revoked());
        assert!(!w.is_blocked());
        w.revoked = Some(true);
        assert!(!w.has_live_token());
        assert!(w.is_revoked());
        w.revoked = Some(false);
        w.blocked = Some(true);
        assert!(!w.has_live_token());
        assert!(w.is_blocked());
    }
}
