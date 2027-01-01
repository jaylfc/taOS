from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field

logger = logging.getLogger(__name__)


# Scheduler resource-class grammar (docs/design/resource-scheduler.md).
#
# A worker advertises the resources it owns as `Resource.name` values, and the
# controller trusts that list when authorising lease claims
# (ClusterManager._worker_for_resource). The list is also stored per worker and
# rendered in the cluster UI, so an unchecked class is an operator-controlled
# string that reaches the scheduler. install-worker.sh exports
# TAOS_WORKER_RESOURCES, which makes the inventory an operator knob, so the
# controller validates the grammar before it stores anything.
#
# Grammar (one entry per class):
#   cpu-inference            everything; the universal fallback
#   gpu-cuda-<n>             NVIDIA GPU index
#   gpu-rocm-<n>             AMD GPU index
#   gpu-vulkan-<n>           Vulkan GPU index
#   gpu-sycl-<n>             SYCL GPU index
#   gpu-metal                Apple Silicon (Metal)
#   gpu-mali                 Mali (experimental)
#   npu-<soc>                NPU, e.g. npu-rk3588
#   accel-<name>             accelerator boards, e.g. accel-hailo
#
# Anchored with \Z rather than $: $ also matches immediately before a trailing
# newline, so "gpu-cuda-0\n" would validate and then be stored and compared
# verbatim by the lease path.
# Seconds between two worker heartbeats (the worker run loop's sleep). Shared
# so freshness bounds on heartbeat-carried samples can be derived from it.
WORKER_HEARTBEAT_INTERVAL_S = 5

# The most disk entries a worker may carry in ``hardware.disks`` (tsk-bguwkt).
# ONE shared constant for both sides: the worker caps its list at this limit
# before sending (CR 4999710109: a worker with more than 64 TYPE=disk rows used
# to send them all and be rejected with a 400, failing registration and every
# heartbeat), and the controller validates against the same number. Importing
# it here keeps the two from drifting; this module imports nothing from routes.
MAX_DISK_INVENTORY_ENTRIES = 64

RESOURCE_CLASS_RE = re.compile(
    r"^(?:"
    r"cpu-inference"
    r"|gpu-(?:cuda|rocm|vulkan|sycl)-\d+"
    r"|gpu-(?:metal|mali)"
    r"|npu-[a-z0-9][a-z0-9-]*"
    r"|accel-[a-z0-9][a-z0-9-]*"
    r")\Z"
)


def invalid_resource_classes(resources: list[str] | None) -> list[str]:
    """Return the entries of a resource inventory that break the class grammar.

    Empty/None inventories are valid: an older worker that registers without an
    inventory falls back to the legacy grammar check at lease time.
    """
    if not resources:
        return []
    return [
        name for name in resources
        if not isinstance(name, str) or not RESOURCE_CLASS_RE.match(name)
    ]


# Legacy speech capability labels (taOS #3231). Workers shipped before the
# rename report "asr" / "tts"; the worker vocabulary is the long names from
# scheduler/types.py -- "speech-to-text" / "text-to-speech" -- the same
# labels discovery, scoring and benchmarks already use. ONE shared map for
# both sides: the controller canonicalises whatever a worker registers or
# heartbeats, so an un-upgraded worker keeps routing during an upgrade.
LEGACY_CAPABILITY_ALIASES: dict[str, str] = {
    "asr": "speech-to-text",
    "tts": "text-to-speech",
}


def canonical_capability(name: str) -> str:
    """The canonical capability label for ``name`` (legacy aliases mapped)."""
    return LEGACY_CAPABILITY_ALIASES.get(name, name)


def canonical_capabilities(names) -> list[str]:
    """``names`` with legacy aliases mapped to their canonical labels,
    de-duplicated, order preserved."""
    result: list[str] = []
    for name in names or []:
        canon = canonical_capability(name)
        if canon not in result:
            result.append(canon)
    return result


@dataclass
class WorkerInfo:
    """Cluster worker record populated by register/heartbeat."""
    name: str
    url: str                          # Worker's base URL
    hardware: dict = field(default_factory=dict)  # From hardware detection
    # Each entry's `url` is the worker-local probe address (e.g. http://localhost:11434).
    # Cross-host callers must route through the worker agent (worker.url) -- never dial backend url directly.
    backends: list[dict] = field(default_factory=list)  # Available inference backends; name is "type:port"
    models: list[str] = field(default_factory=list)     # Currently loaded models
    available_models: list[dict] = field(default_factory=list)  # Models this worker CAN load (from local manifest)
    capabilities: list[str] = field(default_factory=list)  # embed, chat, rerank, image-gen, text-to-speech, etc
    # "worker" (a job-running cluster worker) or "device" (a taOSusb board
    # paired over Bluetooth -- see cluster/ble/pairing.py). A device is
    # never a placement candidate for any job type, the model mesh
    # included: see ClusterManager.get_workers_for_capability() and
    # browser_sessions._capable_workers(), which both filter on this field
    # rather than trusting `capabilities` to stay empty of job capabilities.
    kind: str = "worker"
    status: str = "online"            # online | offline | busy
    last_heartbeat: float = 0
    registered_at: float = 0
    load: float = 0.0                 # 0-1 utilization estimate
    platform: str = ""                # linux | windows | macos
    tier_id: str = ""                 # catalog hardware tier, e.g. "x86-cuda-12gb"
    potential_capabilities: list[str] = field(default_factory=list)  # derived from catalog + tier
    # Scheduler resource inventory: Resource.name values the worker has registered (gpu-cuda-0, npu-rk3588, cpu-inference)
    resources: list[str] = field(default_factory=list)
    # KV cache quantization support exposed as separate K and V type lists
    # plus a boundary-layer-protect flag. Research (NexusQuant llama.cpp#21591
    # plus Ziskind empirical) shows asymmetric K/V is the correct default:
    # keys need more bits than values because softmax amplifies key-side
    # noise, while values are linearly combined. Qwen2.5 breaks with turbo K
    # unless boundary layers are kept at fp16.
    #
    # Defaults to k=["fp16"], v=["fp16"], boundary=False so old workers that
    # predate these fields are treated as fp16-only.
    #
    # A worker running TheTom/llama-cpp-turboquant or a TurboQuant-capable
    # vLLM build will probe its backends and report what llama-cli's -ctk/-ctv
    # flags actually accept, e.g.
    #   k = ["f16", "bf16", "q8_0", "q4_0", "q5_0", "turbo2", "turbo3", "turbo4"]
    #   v = ["f16", "bf16", "q8_0", "q4_0", "q5_0", "turbo2", "turbo3", "turbo4"]
    #   boundary_layer_protect = True
    #
    # The legacy kv_cache_quant_support field is retained as a read-only
    # aggregate (union of k and v) for backwards compatibility with any
    # consumer that hasn't learned the split yet.
    kv_cache_quant_support: list[str] = field(default_factory=lambda: ["fp16"])
    kv_cache_quant_k_support: list[str] = field(default_factory=lambda: ["fp16"])
    kv_cache_quant_v_support: list[str] = field(default_factory=lambda: ["fp16"])
    kv_cache_quant_boundary_layer_protect: bool = False
    # Shortcut / worker-registry fields (Tasks 22-23)
    worker_url: str | None = None          # Public URL used by shortcut proxy
    signing_key: bytes = field(default_factory=bytes)  # HMAC key for ticket signing
    tls_cert_provider: str | None = None   # e.g. "letsencrypt", None = plain HTTP
    # LXC capacity fields (Task 1 — worker-as-LXC architecture)
    host_lan_ip: str | None = None          # Bare host's LAN IP
    storage_cap_bytes: int = 0              # Worker btrfs pool loopback max
    storage_used_bytes: int = 0             # Current actual usage across agent containers
    bytes_deduped_total: int = 0            # Cumulative bytes reclaimed by bees dedup
    worker_lxc_image_version: str | None = None  # Ubuntu image version, e.g. "ubuntu/24.04/amd64"
    degraded: bool = False
    degraded_reason: str | None = None
    # Real-time GPU VRAM reported on every heartbeat (free/used in MiB).
    # Default None means unreported / no probe available (e.g. non-NVIDIA
    # hardware such as RK3588, Apple Silicon, or CPU-only workers) and must
    # stay distinct from an explicit 0 -- consumers (Skald's TaosDispatcher,
    # the lease pre-claim VRAM check) treat None as "unknown", not "no VRAM
    # free", so those workers are never permanently un-leasable.
    free_vram_mb: int | None = None
    used_vram_mb: int | None = None
    # Wall-clock timestamp of the most recent heartbeat that carried a VRAM
    # sample.  Used by claim_lease to age out only leases granted after the
    # last actual VRAM report, so a vram-less heartbeat does not cause live
    # leases to drop out of already_held.
    last_vram_report_at: float = 0.0
    # Wall-clock timestamp when the sampled VRAM was taken (worker-monotonic).
    # Used by claim_lease to count leases granted during heartbeat transit.
    # None = unknown (legacy workers, or receipts without age).
    vram_sampled_at: float | None = None
    # Per-card report (tsk-3whzhd): one dict per GPU the worker could probe,
    # any vendor (see tinyagentos/cluster/gpu_devices.py for the row shape).
    # None = this worker never sent the list (older worker: the single
    # free_vram_mb figure above is all there is). In memory only: a sample
    # is meaningless after a controller restart, so it is never persisted.
    gpu_devices: list[dict] | None = None
    # Controller-clock time the per-card sample was TAKEN (receipt minus the
    # worker-reported age). Readers compare it with a freshness bound; an old
    # sample reads as unknown, never as the last value or as zero.
    gpu_devices_sampled_at: float | None = None
    # Unified device stats (tsk-6c6fyh): kept in memory only, replaced each
    # heartbeat, gone when the worker is removed.
    stats: dict | None = None
    stats_sampled_at: float | None = None


@dataclass
class GpuLease:
    """A time-limited reservation of GPU capacity on a cluster worker.

    Created by ``POST /api/cluster/leases/claim`` and tracked in the
    controller's in-memory ``ClusterManager._leases`` dict.  Expired
    leases are swept by the same monitor loop that marks workers
    offline.

    Attributes:
        lease_id: Short unique id (``l_<8 hex>``).
        resource_id: ``{worker_name}:{resource_name}``, e.g.
            ``"hognehermes:gpu-cuda-0"``.
        caller: Human-readable label for the lease holder
            (``"skald-dispatcher"``, ``"a2a-agent:extract"``). Exposed as
            ``caller`` consistently across the dataclass and every API
            response (claim, release, renew, list).
        expires_at: wall-clock timestamp (``time.time()``) after which the
            lease is considered stale and automatically freed.
        required_vram_mb: How many MiB of VRAM the caller declared it
            needs.  Used by the pre-claim check to refuse a claim when
            the worker's ``free_vram_mb`` is too low.
        granted_at: wall-clock timestamp (``time.time()``) when the lease
            was granted.  Used to age VRAM accounting against the worker's
            last heartbeat so already-allocated VRAM is not double-counted.
        claim_channel: The coordination thread this lease's peer-visible
            claim was published on (empty for a lease with no bus claim,
            e.g. one taken by the dispatcher through the cluster API).
            Kept so a keep-alive refreshes the SAME thread: the channel is
            an input to the claim, never to its renewal.
    """
    lease_id: str
    resource_id: str
    caller: str = ""
    expires_at: float = 0.0
    required_vram_mb: int = 0
    granted_at: float = 0.0
    claim_channel: str = ""
    epoch: str = ""
    # The card the lease was admitted against, as read at grant time
    # (tsk-3whzhd). None for a worker with no per-card report.
    device: dict | None = None
    # tsk-nu7htk: the name of the resident engine this claim unloaded to make
    # room (or None when the claim needed no swap). The claim unloads it through
    # the adapter under a claim-scoped holder, sized to the lease, and gives it
    # back after a release, an expiry, a forced release or a post-unload refusal.
    swap_engine: str | None = None
