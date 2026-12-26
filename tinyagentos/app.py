from __future__ import annotations

import asyncio
import logging
import os
from contextlib import asynccontextmanager
from pathlib import Path

import httpx
import yaml

import tinyagentos

logger = logging.getLogger(__name__)
from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles


class _CacheAwareStaticFiles(StaticFiles):
    """StaticFiles that sets Cache-Control by file type.

    index.html / manifests / the legacy sw.js must always revalidate so
    PWAs pick up rebuilds; everything else under /static/ is fingerprinted
    or static-forever (icons, wallpaper) and is safe to cache a long time.
    """

    async def get_response(self, path, scope):
        response = await super().get_response(path, scope)
        filename = path.rsplit("/", 1)[-1].lower()
        is_manifest_json = (
            filename.startswith("manifest") and filename.endswith(".json")
        )
        is_font = filename.endswith((".woff", ".woff2", ".ttf", ".otf", ".eot"))
        # excalidraw-assets fonts are not fingerprinted by content hash, so
        # their URL does not change across app versions; apply a short
        # revalidate window so a font byte change is not stuck with a
        # year-long immutable cache.
        is_excalidraw_asset = path.startswith("desktop/excalidraw-assets/")
        if (
            filename.endswith((".html", ".webmanifest"))
            or filename == "sw.js"
            or is_manifest_json
        ):
            response.headers["Cache-Control"] = "no-cache, no-store, must-revalidate"
        elif is_font and not is_excalidraw_asset:
            response.headers.setdefault(
                "Cache-Control", "public, max-age=31536000, immutable"
            )
        elif is_font and is_excalidraw_asset:
            response.headers.setdefault(
                "Cache-Control", "public, max-age=86400"
            )
        else:
            response.headers.setdefault(
                "Cache-Control", "public, max-age=86400"
            )
        return response

from tinyagentos.agent_image import ensure_all_base_images_present as _ensure_agent_images_present
from tinyagentos.agent_image import is_prefetch_enabled as _is_prefetch_enabled
from tinyagentos.agent_image import register_prefetch_endpoint
from tinyagentos.agent_messages import AgentMessageStore
from tinyagentos.app_containers import AppContainersStore
from tinyagentos.container_record import recorder
from tinyagentos.containers import set_creation_recorder
from tinyagentos.app_orchestrator import AppOrchestrator
from tinyagentos.auth import AuthManager
from tinyagentos.auth_context import current_user, require_owner_or_admin
from tinyagentos.auto_update import AutoUpdateService
from tinyagentos.backend_adapters import check_backend_health
from tinyagentos.backend_fallback import BackendFallback
from tinyagentos.benchmark import BenchmarkStore
from tinyagentos.bluez_bus import close_system_bus
from tinyagentos.broker import BrokerService, BrokerStore
from tinyagentos.broker.store import default_broker_path
from tinyagentos.capabilities import CapabilityChecker
from tinyagentos.channel_hub.adapter_manager import AdapterManager
from tinyagentos.channel_hub.router import MessageRouter
from tinyagentos.channels import ChannelStore
from tinyagentos.chat.canvas import CanvasStore
from tinyagentos.chat.channel_store import ChatChannelStore
from tinyagentos.chat.hub import ChatHub
from tinyagentos.chat.message_store import ChatMessageStore
from tinyagentos.chat.peer_outbox import PeerOutboxStore
from tinyagentos.client_log_store import ClientLogStore
from tinyagentos.cluster.manager import ClusterManager
from tinyagentos.cluster.router import TaskRouter
from tinyagentos.coding_workspaces import CodingWorkspaceStore
from tinyagentos.computer_use import ComputerUseManager
from tinyagentos.config import auto_register_from_manifest, load_config, save_config, save_config_locked
from tinyagentos.contacts_store import ContactsStore
from tinyagentos.conversion import ConversionManager
from tinyagentos.design_docs import DesignStore
from tinyagentos.desktop_settings import DesktopSettingsStore
from tinyagentos.download_manager import DownloadManager
from tinyagentos.expert_agents import ExpertAgentStore
from tinyagentos.feedback_store import FeedbackStore
from tinyagentos.frameworks import FRAMEWORKS, FrameworkManifestError, validate_framework_manifest
from tinyagentos.github_app_installations import GitHubAppInstallations
from tinyagentos.github_identities import GitHubIdentitiesStore
from tinyagentos.install_registry import InstallRegistryStore
from tinyagentos.installation_state import InstallationState
from tinyagentos.installed_apps import InstalledAppsStore
from tinyagentos.knowledge_categories import CategoryEngine
from tinyagentos.knowledge_ingest import IngestPipeline
from tinyagentos.knowledge_monitor import MonitorService
from tinyagentos.knowledge_store import KnowledgeStore
from tinyagentos.lazy_backend_wiring import (
    build_lazy_proxies,
    probe_target,
    start_lazy_proxies,
    stop_lazy_proxies,
)
from tinyagentos.lifecycle_manager import LifecycleManager
from tinyagentos.llm_proxy import LLMProxy
from tinyagentos.lora_store import LoraStore
from tinyagentos.mail_store import MailAccountStore
from tinyagentos.mcp import MCPServerStore, MCPSupervisor
from tinyagentos.mcp.marketplace import (
    MCPMarketplace,
    MCPRegistry,
)
from tinyagentos.metrics import MetricsStore
from tinyagentos.music_songs import SongStore
from tinyagentos.notifications import NotificationStore
from tinyagentos.notifications_push import NotificationPushStore
from tinyagentos.office_docs import OfficeDocStore
from tinyagentos.qmd_client import QmdClient
from tinyagentos.relationships import RelationshipManager
from tinyagentos.restart_orchestrator import RestartOrchestrator, apply_pending_restart_check, resume_agents_from_notes
from tinyagentos.scheduler import BackendCatalog, HistoryStore, ScoreCache, TaskScheduler
from tinyagentos.scheduler.discovery import build_scheduler as build_resource_scheduler
from tinyagentos.scheduler.gpu_arbiter import GpuArbiter
from tinyagentos.secrets import SecretsStore
from tinyagentos.shared_folders import SharedFolderManager
from tinyagentos.skills import SkillStore
from tinyagentos.store_submissions import StoreSubmissionStore
from tinyagentos.streaming import StreamingSessionStore
from tinyagentos.torrent_settings import TorrentSettingsStore
from tinyagentos.training import TrainingManager
from tinyagentos.user_memory import UserMemoryStore
from tinyagentos.user_personas import UserPersonaStore
from tinyagentos.vram_reservation import VramReservationManager
from tinyagentos.web_sites import WebSiteStore
from tinyagentos.webhook_notifier import WebhookNotifier

PROJECT_DIR = Path(__file__).parent.parent


def resolve_data_dir(data_dir: Path | None = None) -> Path:
    """Resolve the taOS data directory.

    Precedence:
      1. ``data_dir`` argument (what the caller configured)
      2. ``TAOS_DATA_DIR`` environment variable
      3. ``<project>/data`` default

    Raises ``RuntimeError`` when both the explicit argument and the environment
    variable are set to different paths, so the operator notices a misconfiguration
    instead of the server silently writing to one directory and reading from another.
    """
    env_data_dir = os.environ.get("TAOS_DATA_DIR")
    if env_data_dir and data_dir is not None:
        env_path = Path(env_data_dir).resolve()
        data_path = Path(data_dir).resolve()
        if env_path != data_path:
            raise RuntimeError(
                f"Refusing to start: TAOS_DATA_DIR={env_data_dir} conflicts with "
                f"configured data_dir={data_dir}. Unset one or make them match."
            )
        return env_path
    if env_data_dir:
        return Path(env_data_dir)
    if data_dir is not None:
        return Path(data_dir)
    return PROJECT_DIR / "data"


# Paths that must remain accessible before startup completes (health checks,
# static assets, auth endpoints).  Everything else gets 503 until the lifespan
# finishes its init sequence.
_STARTUP_EXEMPT_PATHS = frozenset({"/api/health", "/api/version", "/setup"})
_STARTUP_EXEMPT_PREFIXES = ("/static/", "/desktop/", "/chat-pwa/", "/ws/", "/auth/", "/setup/", "/shortcut/")

from tinyagentos.routes import device_state  # noqa: E402
from tinyagentos.task_utils import _create_supervised_task, cancel_and_wait  # noqa: E402


def _resolve_browser_cookie_key(data_dir: "Path") -> str:
    """Resolve the SQLCipher key for the browser cookie store.

    Precedence:
       1. TAOS_BROWSER_COOKIE_KEY_HEX env var (must be 64 hex chars) -- for
         recovery / pinned-key deployments.
      2. data_dir / "browser_cookie_key.hex" — read existing per-install
         random key, or create a new one with secrets.token_hex(32) if
         absent. File is mode 0o600.

    Returns a 64-char hex string suitable for BrowserCookieStore(key_hex=…).
    """
    import os
    import secrets

    env_key = os.environ.get("TAOS_BROWSER_COOKIE_KEY_HEX", "").strip()
    if env_key:
        if len(env_key) != 64:
            raise RuntimeError(
                "TAOS_BROWSER_COOKIE_KEY_HEX must be exactly 64 hex chars"
            )
        return env_key

    key_path = data_dir / "browser_cookie_key.hex"
    if key_path.exists():
        return key_path.read_text(encoding="utf-8").strip()

    new_key = secrets.token_hex(32)  # 256 bits
    key_path.parent.mkdir(parents=True, exist_ok=True)
    key_path.write_text(new_key, encoding="utf-8")
    try:
        os.chmod(key_path, 0o600)
    except OSError:
        # On Windows / non-POSIX this is a no-op; the env-var path is
        # the recommended fallback there.
        pass
    return new_key


def create_app(data_dir: Path | None = None, catalog_dir: Path | None = None) -> FastAPI:
    from tinyagentos.hardware import get_hardware_profile
    from tinyagentos.registry import AppRegistry

    data_dir = resolve_data_dir(data_dir)
    # Store lifecycle registry: tracks every BaseStore constructed below so the
    # lifespan can initialise them with bounded parallelism and close them all
    # on shutdown.
    from tinyagentos.store_lifecycle import StoreRegistry, set_current_store_registry

    _store_registry = StoreRegistry()
    set_current_store_registry(_store_registry)
    # Root the process-global taosmd agent registry at the app's resolved
    # data_dir so every consumer (the /api/agents/deploy route, the v2 persona
    # startup migration, CLI entry points) registers into a single source of
    # truth instead of the default "data/" process-global default. In tests
    # this keeps registration inside tmp_path and out of the repository's
    # data/ directory.
    import importlib
    _tm_agents = importlib.import_module("taosmd.agents")
    taosmd_agent_registry = _tm_agents.AgentRegistry(data_dir)
    _tm_agents._default_registry = taosmd_agent_registry
    # App-scoped consumers must use app.state.taosmd_agent_registry (not the
    # module-level wrapper). CLI entry points and other callers still rely on
    # taosmd.agents.register_agent, which routes through _default_registry above.
    config_path = data_dir / "config.yaml"
    # Copy example config on first run
    if not config_path.exists():
        example = data_dir / "config.yaml.example"
        if example.exists():
            import shutil
            shutil.copy2(example, config_path)
    config = load_config(config_path)
    controller_port = int(os.environ.get("TAOS_PORT", config.server.get("port", 6969)))

    # Sweep config.backends for duplicates accumulated over restarts —
    # auto-register and the manual /api/providers POST both write here,
    # and a manifest id rename or repeated registration could land two
    # entries that share (type, url) or even share name. johny saw this
    # on #312 with two rkllama entries and no way to remove them. Dedupe
    # by name first, then by (type, url) tuple — persist the cleaned
    # list so the file matches what we serve.
    if config.backends:
        seen_names: set[str] = set()
        seen_url_type: set[tuple[str, str]] = set()
        deduped: list[dict] = []
        for b in config.backends:
            name = b.get("name") or ""
            url = b.get("url") or ""
            btype = b.get("type") or ""
            url_type_key = (btype, url) if url and btype else None
            if name and name in seen_names:
                logger.warning(
                    "config.backends: dropping duplicate-by-name entry %r", name,
                )
                continue
            if url_type_key and url_type_key in seen_url_type:
                logger.warning(
                    "config.backends: dropping duplicate-by-(type,url) entry "
                    "name=%r type=%r url=%r",
                    name, btype, url,
                )
                continue
            if name:
                seen_names.add(name)
            if url_type_key:
                seen_url_type.add(url_type_key)
            deduped.append(b)
        if len(deduped) != len(config.backends):
            config.backends = deduped
            if config.config_path and config.config_path.exists():
                save_config(config, config.config_path)

    # Hardware profile drives auto-registration: a service whose manifest
    # declares e.g. ``arm-npu-*: full`` and ``x86-cuda-*: unsupported``
    # shouldn't be added as a backend on an x86 controller (rk-llama.cpp
    # was registering everywhere before this). Load it BEFORE the
    # auto-register loop so the gate is informed.
    hardware_path = data_dir / "hardware.json"
    hardware_profile = get_hardware_profile(hardware_path)

    # Auto-register any taOS-managed services that have a lifecycle block
    # in their app-catalog manifest but are not yet in config.backends.
    # This runs synchronously at create_app time (before the lifespan starts)
    # so the BackendCatalog is built with complete backend list.
    _services_dir = (PROJECT_DIR / "app-catalog" / "services")
    if _services_dir.exists():
        _any_added = False
        for _manifest in _services_dir.glob("*/manifest.yaml"):
            try:
                added = auto_register_from_manifest(
                    _manifest, config, hardware_profile=hardware_profile,
                )
                if added:
                    logger.info("auto-registered backend from manifest: %s", _manifest)
                    _any_added = True
            except Exception:
                logger.exception("failed to auto-register from manifest %s", _manifest)
        if _any_added and config.config_path and config.config_path.exists():
            # Persist newly registered backends to config.yaml synchronously
            # (lifespan hasn't started yet so we use the sync save).
            save_config(config, config.config_path)

    for fw_id, entry in FRAMEWORKS.items():
        try:
            validate_framework_manifest(
                fw_id, entry,
                require_update_fields=bool(entry.get("release_source")),
            )
        except FrameworkManifestError:
            logger.exception("framework manifest validation failed")
            # Do NOT raise — legacy manifests can still run agents; only update paths are disabled.

    catalog_dir = catalog_dir or PROJECT_DIR / "app-catalog"
    # hardware_path / hardware_profile already loaded above before the
    # auto-register loop; don't re-probe.
    installed_path = data_dir / "installed.json"

    from tinyagentos.store_signing import (
        load_or_create_signing_keypair as load_or_create_store_signing_keypair,
    )

    # Keypair loading is deferred to the lifespan so a read-only data_dir
    # does not block create_app().  The registry starts with signing_key=None;
    # the lifespan will attempt to load the keypair and call
    # registry.set_signing_key() if it succeeds.
    _store_priv: bytes | None = None
    _store_pub: bytes | None = None
    registry = AppRegistry(
        catalog_dir=catalog_dir, installed_path=installed_path, signing_key=None,
    )

    from tinyagentos.agent_registry_store import AgentRegistryStore, load_or_create_signing_keypair

    agent_registry_store = AgentRegistryStore(data_dir / "agent_registry.db")
    # Per-person agent view (looks only); its own database, never writes the registry, config or relationships.db.
    from tinyagentos.agent_view_store import AgentViewStore
    agent_view_store = AgentViewStore(data_dir / "agent_view.db")
    agent_registry_keypair = load_or_create_signing_keypair(data_dir)

    from tinyagentos.auth_requests_store import AuthRequestsStore
    auth_requests_store = AuthRequestsStore(data_dir / "auth_requests.db")
    from tinyagentos.password_reset_store import PasswordResetStore
    password_reset_store = PasswordResetStore(data_dir / "password_resets.db")
    from tinyagentos.agent_scope_requests_store import AgentScopeRequestsStore
    agent_scope_requests_store = AgentScopeRequestsStore(data_dir / "agent_scope_requests.db")
    from tinyagentos.agent_grants_store import AgentGrantsStore
    agent_grants_store = AgentGrantsStore(data_dir / "agent_grants.db")
    from tinyagentos.user_shares_store import UserSharesStore
    user_shares_store = UserSharesStore(data_dir / "user_shares.db")
    from tinyagentos.sharing_grants import SharingGrantStore
    sharing_grants_store = SharingGrantStore(data_dir / "sharing_grants.db")
    from tinyagentos.auth_broker import AuthBrokerStore
    auth_broker_store = AuthBrokerStore(data_dir / "auth_broker.db")
    from tinyagentos.app_grants_store import AppGrantsStore
    app_grants_store = AppGrantsStore(data_dir / "app_grants.db")
    from tinyagentos.knowledge_fetchers.x import XWatchStore
    x_watch_store = XWatchStore(data_dir / "x-watches.db")
    from tinyagentos.license_acceptances_store import LicenseAcceptancesStore
    license_acceptances_store = LicenseAcceptancesStore(data_dir / "license_acceptances.db")
    from tinyagentos.agent_model_key_store import AgentModelKeyStore
    agent_model_key_store = AgentModelKeyStore(data_dir / "agent_model_keys.db")
    from tinyagentos.gpu_placement_store import GpuPlacementStore
    gpu_placement_store = GpuPlacementStore(data_dir / "gpu_placement.db")
    from tinyagentos.gpu_broker.queue_store import QueueStore
    gpu_queue_store = QueueStore(data_dir / "gpu_queue.db")
    from tinyagentos.cluster.pairing_store import ClusterPairingStore
    cluster_pairing_store = ClusterPairingStore(data_dir / "cluster_pairing.db")
    from tinyagentos.cluster.capability_map import CapabilityMap
    capability_map_store = CapabilityMap(data_dir / "capability_map.db")
    # taOS #640: worker registry persistence + generation counter
    from tinyagentos.cluster.worker_registry_store import WorkerRegistryStore
    worker_registry_store = WorkerRegistryStore(data_dir / "cluster_workers.db")
    # Cluster SSO (tsk-fmz7xa): the store is constructed + wired by the helper
    # below; the name stays here for the store-wiring gate's name check.
    from tinyagentos.cluster_sso_wiring import ClusterSsoStore, start_desktop_sso_socket, wire_cluster_sso  # noqa: F401
    # taOS #640: circuit breaker for failing workers
    from tinyagentos.cluster.failure_tracker import FailureTracker
    failure_tracker = FailureTracker()

    metrics_store = MetricsStore(data_dir / "metrics.db")
    notif_store = NotificationStore(data_dir / "notifications.db")
    notif_push_store = NotificationPushStore(data_dir / "notif_push.db")
    mcp_store = MCPServerStore(data_dir / "mcp.db")
    # The marketplace registry is a directory of YAML manifests shipped with
    # the package; loading is deferred, so building it here costs nothing at
    # boot.  The supervisor is attached by the lifespan (the install path only
    # needs the store; uninstall uses the supervisor when one is wired).
    # Resolved from catalog_dir (not the source tree) so a relocated catalog
    # — e.g. create_app(catalog_dir=...) in tests — serves its own registry.
    mcp_marketplace = MCPMarketplace(
        registry=MCPRegistry(catalog_dir / "mcp-registry"),
        store=mcp_store,
        # Where a manifest's `{workspace}` placeholder is expanded to, and the
        # directory the install flow creates for it.  Deliberately NOT data_dir
        # itself: a filesystem/git MCP server pointed at the data dir would see
        # the secrets store and the SQLite databases.
        workspace_root=data_dir / "mcp-servers",
    )
    qmd_client = QmdClient(config.qmd.get("url", "http://localhost:7832"))
    http_client = httpx.AsyncClient(timeout=30)
    torrent_settings_store = TorrentSettingsStore(data_dir / "torrent_settings.json")
    download_manager = DownloadManager(torrent_settings_store=torrent_settings_store)
    secrets_store = SecretsStore(data_dir / "secrets.db")
    broker_store = BrokerStore(default_broker_path(data_dir))
    broker_service = BrokerService(broker_store)
    mail_store = MailAccountStore(data_dir / "mail.db")
    github_identities_store = GitHubIdentitiesStore(data_dir / "github_identities.db")
    github_app_installations = GitHubAppInstallations(data_dir)
    relationship_mgr = RelationshipManager(data_dir / "relationships.db")
    channel_store = ChannelStore(data_dir / "channels.db")
    scheduler = TaskScheduler(data_dir / "scheduler.db")
    benchmark_store = BenchmarkStore(data_dir / "benchmarks.db")
    score_cache = ScoreCache(benchmark_store, poll_interval_seconds=15.0)
    scheduler_history_store = HistoryStore(data_dir / "scheduler_history.db")

    from tinyagentos.council.member_store import MemberStore
    from tinyagentos.council.role_registry import RoleRegistry
    council_role_registry = RoleRegistry(data_dir / "council.db")
    council_member_store = MemberStore(data_dir / "council.db")

    # Choose lazy-proxy ports before anything copies a backend URL (knowledge
    # ingest, the catalog). A held or out-of-range port is replaced from the
    # safe range. Binding stays the last startup step.
    lazy_proxies = build_lazy_proxies(config.backends, controller_port=controller_port)

    async def _probe_backend(backend: dict) -> dict:
        # Lazy-wrapped backends (#63) are probed at their real server URL,
        # not the public proxy URL — probing the proxy would cold-start the
        # backend and keep it warm forever.
        return await check_backend_health(http_client, probe_target(backend))

    backend_catalog = BackendCatalog(
        backends=config.backends,
        probe_fn=_probe_backend,
        interval_seconds=30.0,
    )
    fallback = BackendFallback(config.backends, http_client)
    cluster_manager = ClusterManager(
        notifications=notif_store,
        worker_registry_store=worker_registry_store,
        failure_tracker=failure_tracker,
    )
    task_router = TaskRouter(cluster_manager, http_client)
    cap_checker = CapabilityChecker(hardware_profile, cluster_manager)
    cluster_manager._capabilities = cap_checker  # wire after creation (circular dep)
    # taOSusb Bluetooth pairing (S1) -- the controller side of
    # docs/taosusb-pairing-plan.md. bleak is an optional dependency (see
    # pyproject.toml's `ble` extra): BlePairingManager only imports it lazily
    # on first scan/connect, so constructing it here never requires it.
    from tinyagentos.cluster.ble.pairing import BlePairingManager
    ble_pairing_manager = BlePairingManager(
        data_dir=data_dir,
        cluster_manager=cluster_manager,
        pairing_store=cluster_pairing_store,
        bind_port=controller_port,
    )
    training_manager = TrainingManager(data_dir / "training.db")
    conversion_manager = ConversionManager(data_dir / "conversion.db")
    agent_messages = AgentMessageStore(data_dir / "agent_messages.db")
    shared_folders = SharedFolderManager(data_dir / "shared_folders.db", data_dir / "shared-folders")
    streaming_sessions = StreamingSessionStore(data_dir / "streaming.db")
    expert_agents = ExpertAgentStore(data_dir / "expert_agents.db")
    app_orchestrator = AppOrchestrator(cluster_manager, streaming_sessions, http_client)
    computer_use = ComputerUseManager()
    auth_manager = AuthManager(data_dir)
    webhook_notifier = WebhookNotifier(config.to_dict())
    notif_store.set_webhook_notifier(webhook_notifier)
    from tinyagentos.device_link import DeviceLinkStore
    device_link_store = DeviceLinkStore(data_dir)

    async def _on_mirror_add(row: dict) -> None:
        await device_link_store.enqueue_notification(row)

    async def _on_mirror_state(row: dict, state: str) -> None:
        provenance = await notif_store.get_mirror_origin(int(row["id"]))
        if provenance is not None:
            origin_did, origin_id = provenance
        else:
            origin_did = device_link_store.device_id
            origin_id = str(row["id"])
        await device_link_store.enqueue_state_sync(
            origin_did=origin_did,
            origin_id=origin_id,
            state=state,
            user_id=row.get("user_id"),
        )

    notif_store.set_mirror_hooks(on_add=_on_mirror_add, on_state=_on_mirror_state)
    # Per-agent key admin over the local key and budget stores. There is no
    # LiteLLM process any more (removal stage 2b-2a); ``port`` is the old
    # LiteLLM host port, kept only so the startup cutover can recognise proxy
    # devices that still point at it and move them to the gateway.
    llm_proxy = LLMProxy(
        port=config.server.get("litellm_port", 7834),
        data_dir=data_dir,
    )
    channel_hub_router = MessageRouter()
    adapter_manager = AdapterManager(channel_hub_router)
    chat_messages = ChatMessageStore(data_dir / "chat.db")
    chat_channels = ChatChannelStore(data_dir / "chat.db")
    from tinyagentos.session_turns import SessionTurnStore
    session_turns = SessionTurnStore(data_dir / "session_turns.db")
    channel_hub_router.set_session_turns(session_turns)
    from tinyagentos.turn_ingest import TurnIngestQueue
    turn_ingest = TurnIngestQueue(data_dir / "turn_ingest.db")
    channel_hub_router.set_turn_ingest(turn_ingest)
    peer_outbox_store = PeerOutboxStore(data_dir / "peer_outbox.db")
    from tinyagentos.chat.guest_outbox import GuestOutbox, prune_loop
    guest_outbox = GuestOutbox(data_dir / "guest_outbox.db")
    from tinyagentos.projects.canvas.snapshotter import CanvasSnapshotter
    from tinyagentos.projects.canvas.store import ProjectCanvasStore as ProjectCanvasStoreImpl
    from tinyagentos.projects.doc_review_store import DocReviewStore
    from tinyagentos.projects.element_store import ProjectElementStore
    from tinyagentos.projects.events import ProjectEventBroker
    from tinyagentos.projects.invite_store import ProjectInviteStore
    from tinyagentos.projects.project_store import ProjectStore
    from tinyagentos.projects.task_store import ProjectTaskStore
    project_store = ProjectStore(data_dir / "projects.db")
    project_invite_store = ProjectInviteStore(data_dir / "project_invites.db")
    project_event_broker = ProjectEventBroker()
    from tinyagentos.desktop_control import DesktopCommandBroker
    desktop_command_broker = DesktopCommandBroker()
    from tinyagentos.board_audit import BoardAuditLog
    board_audit_store = BoardAuditLog(data_dir / "board_audit.db")
    from tinyagentos.receipt_store import ReceiptStore
    receipt_store = ReceiptStore(data_dir / "receipts.db")
    from tinyagentos.projects.strike_store import StrikeStore
    strike_store = StrikeStore(data_dir / "task_strikes.db")
    project_task_store = ProjectTaskStore(
        data_dir / "projects.db",
        broker=project_event_broker,
        audit=board_audit_store,
        project_store=project_store,
        strikes=strike_store,
    )
    project_element_store = ProjectElementStore(data_dir / "projects.db")
    from tinyagentos.projects.routines_store import RoutineStore
    routine_store = RoutineStore(data_dir / "routines.db")
    from tinyagentos.projects.dispatcher_store import DispatcherStore
    dispatcher_store = DispatcherStore(data_dir / "projects.db")
    project_canvas_store = ProjectCanvasStoreImpl(data_dir / "projects.db", broker=project_event_broker)
    doc_review_store = DocReviewStore(data_dir / "projects.db")
    from tinyagentos.projects.notes_store import ProjectNotesStore
    project_notes_store = ProjectNotesStore(data_dir / "projects.db")
    from tinyagentos.projects.lists_store import ProjectListEntriesStore, ProjectListsStore
    project_lists_store = ProjectListsStore(data_dir / "projects.db")
    project_list_entries_store = ProjectListEntriesStore(data_dir / "projects.db")
    from tinyagentos.decisions.decision_store import DecisionStore
    decision_store = DecisionStore(data_dir / "decisions.db")
    decision_store.set_mirror_hook(on_created=device_link_store.enqueue_decision_mirror)
    from tinyagentos.governance.policy_store import ExecutionPolicyStore
    execution_policy_store = ExecutionPolicyStore(data_dir / "execution_policies.db")
    from tinyagentos.notes.shared_docs_store import SharedDocsStore
    shared_docs_store = SharedDocsStore(data_dir / "shared_docs.db")
    from tinyagentos.todo.todo_store import TodoStore
    todo_store = TodoStore(data_dir / "todo.db")
    from tinyagentos.coding_sessions.launcher import CodingSessionLauncher
    from tinyagentos.coding_sessions.store import CodingSessionStore
    coding_session_store = CodingSessionStore(data_dir / "coding_sessions.db")
    from tinyagentos.coding_live.store import CodingLiveStore
    coding_live_store = CodingLiveStore(data_dir / "coding_sessions.db")
    coding_launcher = CodingSessionLauncher()

    from tinyagentos.container_requests_store import ContainerRequestStore
    container_request_store = ContainerRequestStore(data_dir / "container_requests.db")
    projects_root = data_dir / "projects"
    chat_hub = ChatHub()
    canvas_store = CanvasStore(data_dir / "canvas.db")
    desktop_settings = DesktopSettingsStore(data_dir / "desktop.db")
    from tinyagentos.taos_agent_actions import TaosAgentActionStore
    taos_agent_actions = TaosAgentActionStore(data_dir / "taos_agent_actions.db")
    from tinyagentos.device_stores import LockFeedTokenStore, open_device_stores  # noqa: F401 (store-wiring gate names LockFeedTokenStore here)
    device_stores = open_device_stores(data_dir)
    from tinyagentos.device_removal import forget_removed_devices
    from tinyagentos.device_pair_requests_store import DevicePairRequestsStore
    device_pair_requests_store = DevicePairRequestsStore(data_dir / "device_pair_requests.db")
    from tinyagentos.push.apns import apns_sender_from_env
    apns_sender = apns_sender_from_env()
    from tinyagentos.push.unifiedpush import unifiedpush_sender_from_env
    unifiedpush_sender = unifiedpush_sender_from_env()
    user_memory = UserMemoryStore(data_dir / "user_memory.db")
    user_memory.set_owner_lookup(lambda: (auth_manager.get_primary_user() or {}).get("id"))
    user_personas = UserPersonaStore(data_dir / "user_personas.db")
    installed_apps = InstalledAppsStore(data_dir / "installed_apps.db")
    feedback_store = FeedbackStore(data_dir / "feedback.db")
    client_log_store = ClientLogStore(data_dir / "client_logs.db")
    from tinyagentos.userspace.data_store import UserspaceDataStore
    from tinyagentos.userspace.store import UserspaceAppStore
    userspace_apps = UserspaceAppStore(data_dir / "userspace_apps.db")
    userspace_data = UserspaceDataStore(data_dir / "userspace_data.db")
    office_docs = OfficeDocStore(data_dir / "office_docs.db")
    web_sites = WebSiteStore(data_dir / "web_sites.db")
    song_store = SongStore(data_dir / "songs.db")
    lora_store = LoraStore(data_dir / "loras.db")
    design_docs = DesignStore(data_dir / "design_docs.db")
    contacts_store = ContactsStore(data_dir / "contacts.db")
    coding_workspaces_store = CodingWorkspaceStore(
        data_dir / "coding_workspaces.db",
        data_dir / "coding-workspaces",
    )
    install_registry_store = InstallRegistryStore(
        data_dir / "install_registry.db",
    )
    app_containers_store = AppContainersStore(
        data_dir / "app_containers.db",
    )
    store_submissions = StoreSubmissionStore(
        data_dir / "store_submissions.db",
    )
    skills = SkillStore(data_dir / "skills.db")
    from tinyagentos.themes.store import ThemeStore
    themes = ThemeStore(data_dir / "themes.sqlite3")
    knowledge_store = KnowledgeStore(
        data_dir / "knowledge.db",
        media_dir=data_dir / "knowledge-media",
    )
    knowledge_category_engine = CategoryEngine(
        store=knowledge_store,
        http_client=http_client,
        llm_url=config.backends[0].get("url", "") if config.backends else "",
    )
    knowledge_ingest = IngestPipeline(
        store=knowledge_store,
        http_client=http_client,
        notifications=notif_store, config=config, registry=agent_registry_store, auth=auth_manager,
        category_engine=knowledge_category_engine,
        qmd_base_url=config.qmd.get("url", "http://localhost:7832"),
        llm_base_url=config.backends[0].get("url", "") if config.backends else "",
    )
    knowledge_monitor = MonitorService(store=knowledge_store, http_client=http_client)

    from tinyagentos.agent_browsers import AgentBrowsersManager
    agent_browsers = AgentBrowsersManager(db_path=data_dir / "agent-browsers.db", mock=True)

    from tinyagentos.browser_sessions import BrowserSessionManager
    browser_sessions = BrowserSessionManager(data_dir / "browser_sessions.db")

    from taosmd import BrowsingHistory as BrowsingHistoryStore
    browsing_history = BrowsingHistoryStore(db_path=data_dir / "browsing-history.db")

    from taosmd import KnowledgeGraph as TemporalKnowledgeGraph
    knowledge_graph = TemporalKnowledgeGraph(db_path=data_dir / "knowledge-graph.db")

    # The archive writer is NOT built here.  Nothing outside the lifespan
    # reads it (app.state.archive is only set once the lifespan has started),
    # so create_app stays free of any lock and tests can build the app many
    # times without starting it.  The lifespan takes the one writer for
    # <data>/archive (tinyagentos/archive_writer.py) and releases it on exit.
    from tinyagentos.archive_writer import open_archive_writer, release_archive_writer

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.store_registry = _store_registry
        # Ask the real `taosmd migrate --probe` what shape the memory store is in
        # BEFORE any taOSmd store is opened. A store written by a newer taOSmd, or
        # one in a state taOSmd cannot vouch for, stops start-up with plain
        # instructions; an older store is served as is (nothing converts on open).
        from tinyagentos import memory_store_guard

        app.state.memory_store_status = await memory_store_guard.check_at_startup(data_dir)
        app.state.memory_store_last_convert = None
        # Arm the startup guard: block non-exempt requests until init completes.
        app.state._startup_complete = False
        # The console starts locked, so no session signed in at the device's own
        # screen before this start survives it.
        try:
            app.state.auth.revoke_console_sessions()
        except Exception:  # noqa: BLE001
            logger.exception("could not end console sessions at startup")
        await _store_registry.init_all([
            agent_registry_store, auth_requests_store, password_reset_store,
            agent_scope_requests_store, agent_grants_store, x_watch_store,
            agent_view_store,
        ])
        app.state.agent_grants = agent_grants_store
        app.state.x_watch_store = x_watch_store

        # user_personas is NOT a BaseStore (plain class, own sync init()); keep
        # its init explicit and AFTER the registry block, the device_link_store
        # convention from #4688: a bad user-persona db degrades this store's
        # features instead of failing the whole boot. Idempotent (init() guards
        # on _initialized) and failure-tolerant.
        try:
            user_personas.init()
        except Exception:  # noqa: BLE001
            logger.warning(
                "user_personas: initialization failed; user-persona features"
                " disabled for this boot",
                exc_info=True,
            )

        # First-boot identity for the OS-native agent.  Runs on EVERY start, not
        # only on a fresh install: it is how an install that upgraded into this
        # code gets an identity without the owner doing anything, and it is
        # idempotent by install id.  An ownerless install (setup not completed
        # yet) is skipped and picked up by the setup route the moment an owner
        # exists.
        #
        # Never fatal.  An install with no agent identity is degraded -- the
        # agent keeps working through the owner's credential exactly as it did
        # before this existed -- and refusing to boot over it would turn that
        # into an outage.
        try:
            from tinyagentos.native_agent_identity import ensure_native_agent_identity

            _owner = auth_manager.get_primary_user()
            await ensure_native_agent_identity(
                registry=agent_registry_store,
                grants=agent_grants_store,
                data_dir=data_dir,
                signing_key_pem=agent_registry_keypair[0],
                user_id=(_owner or {}).get("id", ""),
            )
        except Exception:
            logger.exception("native agent identity could not be ensured at startup")
        # First-boot service identity for the controller.  The memory service is
        # where history records live and a record has to name a real writer, so
        # the controller registers a service principal for itself and writes its
        # token to the secrets area under the data directory.  Runs on EVERY
        # start (idempotent by install id), is never fatal, and defers until an
        # owner exists.  The service principal holds records:write only -- a
        # service-principal token is not accepted anywhere an agent or human
        # token is required.
        try:
            from tinyagentos.controller_service_identity import (
                ensure_controller_service_identity,
            )

            _owner = auth_manager.get_primary_user()
            # Fixed-vocabulary state for /api/health (never token material).
            app.state.controller_identity = {"status": "deferred", "reason": "not_run"}
            await ensure_controller_service_identity(
                registry=agent_registry_store,
                grants=agent_grants_store,
                data_dir=data_dir,
                signing_key_pem=agent_registry_keypair[0],
                user_id=(_owner or {}).get("id", ""),
                status=app.state.controller_identity,
            )
        except Exception as exc:
            app.state.controller_identity = {"status": "error", "reason": "startup_failed"}
            # Type only: nothing about the identity or its token is logged.
            logger.error(
                "controller service identity could not be ensured at startup (%s)",
                type(exc).__name__,
            )
        # Renew the token before it expires while the controller stays up.
        # Supervised, so start-up never waits on it and shutdown cancels it.
        try:
            from tinyagentos import controller_service_identity as _csi

            _create_supervised_task(
                _csi.run_controller_token_renewal(
                    registry=agent_registry_store,
                    grants=agent_grants_store,
                    data_dir=data_dir,
                    signing_key_pem=agent_registry_keypair[0],
                    owner_id=lambda: (auth_manager.get_primary_user() or {}).get("id", ""),
                    status=app.state.controller_identity,
                ),
                app.state._background_tasks,
            )
        except Exception as exc:
            logger.error(
                "controller service token renewal loop not started (%s)",
                type(exc).__name__,
            )
        # Keep the OS agent's token file fresh on disk, well before it expires.
        try:
            from tinyagentos import native_agent_identity as _nai

            _create_supervised_task(
                _nai.run_native_agent_token_renewal(
                    registry=agent_registry_store,
                    grants=agent_grants_store,
                    data_dir=data_dir,
                    signing_key_pem=agent_registry_keypair[0],
                    owner_id=lambda: (auth_manager.get_primary_user() or {}).get("id", ""),
                ),
                app.state._background_tasks,
            )
        except Exception as exc:
            logger.error("agent token renewal loop not started (%s)", type(exc).__name__)
        # Memory shelf grants for agents deployed before shelf grants existed:
        # each active agent gets its own shelf, so its memory keeps working
        # once the memory service enforces shelf access.  Idempotent, never fatal.
        try:
            from tinyagentos.shelf_grants import backfill_agent_shelf_grants

            _added = await backfill_agent_shelf_grants(
                agent_grants_store, agent_registry_store, list(getattr(config, "agents", None) or [])
            )
            if _added:
                logger.info("memory shelf grants added for %d existing agent(s)", _added)
        except Exception as exc:
            logger.error("memory shelf grant backfill failed (%s)", type(exc).__name__)
        await _store_registry.init_all([
            user_shares_store, sharing_grants_store, auth_broker_store,
            app_grants_store, license_acceptances_store, gpu_placement_store, gpu_queue_store,
            agent_model_key_store, cluster_pairing_store,
            worker_registry_store, capability_map_store, metrics_store,
            notif_store, notif_push_store, secrets_store, sso_store,
        ])
        app.state.user_shares = user_shares_store
        app.state.sharing_grants = sharing_grants_store
        app.state.auth_broker = auth_broker_store
        app.state.cluster_pairing = cluster_pairing_store
        app.state.worker_registry = worker_registry_store
        # capability_map_store, metrics_store, notif_store and notif_push_store
        # initialising above via the registry init_all (bounded parallel).
        # qmd_client is not a BaseStore; keep its own init.
        # device_link_store is NOT a BaseStore (DecisionLinkMixin only); its
        # init stays explicit and failure-tolerant so a bad device-link db
        # disables device-link for this boot instead of the whole app.
        try:
            await device_link_store.init()
        except Exception:
            logger.warning("device_link: initialization failed; device-link disabled for this boot", exc_info=True)
            app.state.device_link = None
        await qmd_client.init()
        # The harness decision ran at create_app time, before the Secrets
        # store was readable: re-decide now for the harnesses that need a
        # secret (claude_code, hermes, kilo, grok-build).
        from tinyagentos.taos_agent_runtime import redecide_after_secrets_open
        await redecide_after_secrets_open(app.state)
        # -------------------------------------------------------------------
        # Migrate legacy github_app_private_key from config.yaml → SecretsStore.
        # The key was previously stored as plaintext in config and re-serialized
        # on every config save.  Now it lives encrypted in SecretsStore under
        # the well-known name ``github-app-private-key``.  This one-shot
        # migration reads the old value, stores it, and strips it from config.
        # -------------------------------------------------------------------
        _cfg_raw = yaml.safe_load(config_path.read_text()) if config_path and config_path.exists() else {}
        if isinstance(_cfg_raw, dict) and "github_app_private_key" in _cfg_raw:
            _legacy_key = str(_cfg_raw.get("github_app_private_key", "") or "")
            if _legacy_key:
                _existing = await secrets_store.get("github-app-private-key", source="internal:app-migration")
                # Treat an existing row with an empty value as missing so the
                # migration writes the real key instead of silently skipping it.
                if not _existing or not _existing.get("value"):
                    if _existing and not _existing.get("value"):
                        await secrets_store.update(
                            name="github-app-private-key",
                            value=_legacy_key,
                            category="credentials",
                            description="GitHub App RSA private key (migrated from config.yaml)",
                        )
                    else:
                        await secrets_store.add(
                            name="github-app-private-key",
                            value=_legacy_key,
                            category="credentials",
                            description="GitHub App RSA private key (migrated from config.yaml)",
                        )
                    logger.info(
                        "migrated github_app_private_key from config.yaml to SecretsStore"
                    )
                # save_config uses the AppConfig object (which no longer carries
                # the field), so the legacy key is stripped from the file on this
                # next save regardless of _cfg_raw mutations.
                save_config(config, config_path)
        await _store_registry.init_all([
            broker_store, mail_store, github_identities_store,
            github_app_installations, relationship_mgr, channel_store,
            scheduler, training_manager, conversion_manager,
            agent_messages, shared_folders, streaming_sessions,
            expert_agents, chat_messages, chat_channels, session_turns,
            turn_ingest, peer_outbox_store, guest_outbox, project_store,
            dispatcher_store, project_invite_store, board_audit_store,
            receipt_store, strike_store, project_task_store,
            project_element_store, routine_store, project_canvas_store,
            doc_review_store, project_notes_store, project_lists_store,
            project_list_entries_store, decision_store,
            execution_policy_store, shared_docs_store, todo_store,
            coding_session_store, coding_live_store, container_request_store, canvas_store,
            desktop_settings, taos_agent_actions, device_stores.device, device_stores.lock_feed,
            device_pair_requests_store, user_memory, installed_apps,
            feedback_store, client_log_store, userspace_apps,
            userspace_data, office_docs, web_sites, song_store, lora_store,
            design_docs, contacts_store, coding_workspaces_store,
            install_registry_store, app_containers_store, store_submissions,
            skills, themes, knowledge_store, mcp_store,
        ])
        set_creation_recorder(recorder(app_containers_store, cluster_pairing_store, app.state))
        await guest_outbox.prune()
        await forget_removed_devices(device_stores.device, device_pair_requests_store)
        app.state.mail_store = mail_store
        app.state.todo_store = todo_store
        app.state.coding_launcher = coding_launcher
        projects_root.mkdir(parents=True, exist_ok=True)
        try:
            from tinyagentos.userspace.seed import seed_bundled_apps
            await seed_bundled_apps(userspace_apps, data_dir / "apps")
        except Exception:
            logger.warning("bundled app seeding failed", exc_info=True)
        mcp_supervisor = MCPSupervisor(mcp_store, catalog=registry, notif_store=notif_store, secrets_store=secrets_store)
        app.state.mcp_supervisor = mcp_supervisor
        # The marketplace uninstall path delegates to the supervisor (it drops
        # the server's attachments and mcp:<id>: secrets with it).
        mcp_marketplace.supervisor = mcp_supervisor
        await knowledge_monitor.start()
        await _store_registry.init_all([agent_browsers, browser_sessions])
        app.state.agent_browsers = agent_browsers
        if hasattr(agent_browsers, "set_change_notifier"):
            from tinyagentos.live_changes import publish_live_change
            async def _ab_notify(*, kind="agent_browsers.changed", user_ids=None, include_admins=True, payload=None):
                await publish_live_change(app.state, kind=kind, user_ids=user_ids, include_admins=include_admins, payload=payload)
            agent_browsers.set_change_notifier(_ab_notify)
        app.state.browser_sessions = browser_sessions
        import secrets as _secrets
        app.state.browser_session_signing_key = _secrets.token_bytes(32)
        # Wire the unified browser runtime: populate browser_container_runner +
        # host_hardware on app.state, and fold existing agent_browsers profiles
        # into the unified session store (idempotent on each restart).
        try:
            from tinyagentos.browser_sessions import wire_browser_runtime
            from tinyagentos.services.mdns_publisher import _detect_primary_ipv4
            _host_ips = _detect_primary_ipv4()
            _host_ip = _host_ips[0] if _host_ips else "127.0.0.1"
            await wire_browser_runtime(
                app.state, hardware_profile, agent_browsers, browser_sessions,
                host_ip=_host_ip,
            )
        except Exception:
            logger.exception("browser runtime wiring failed — host browser sessions unavailable")
        await _store_registry.init_all([browsing_history, knowledge_graph])
        app.state.browsing_history = browsing_history
        app.state.knowledge_graph = knowledge_graph
        # The one controller-side writer for <data>/archive.  A second writer
        # (another app in this process, or any other opener) is refused.
        archive = open_archive_writer(
            "controller.app", data_dir / "archive",
            index_path=data_dir / "archive-index.db",
        )
        app.state._archive_writer = archive
        await archive.init()
        app.state.archive = archive

        # BrowserApp v2 stores. Cookie store uses a per-install random
        # key persisted in data_dir; PR 5+ will replace this with a
        # per-user Argon2-derived key bound to the login password.
        #
        # The key file is created with mode 0o600 (owner read/write only).
        # Override via TAOS_BROWSER_COOKIE_KEY_HEX env var for recovery
        # (must be 64 hex chars). PR 5+ migration will need to either
        # call PRAGMA rekey to re-encrypt existing DB with the per-user
        # key, or wipe browser_cookies.sqlite3 and accept one-time logout.
        from tinyagentos.routes.desktop_browser.store import (
            BrowserCookieStore,
            BrowserStore,
        )
        browser_store = BrowserStore(data_dir / "browser.sqlite3")
        await _store_registry.init(browser_store)
        app.state.browser_store = browser_store

        cookie_key_hex = _resolve_browser_cookie_key(data_dir)
        browser_cookie_store = BrowserCookieStore(
            data_dir / "browser_cookies.sqlite3",
            key_hex=cookie_key_hex,
        )
        await _store_registry.init(browser_cookie_store)
        app.state.browser_cookie_store = browser_cookie_store

        from tinyagentos.routes.desktop_browser.copilot_ws import CopilotHub, CopilotTicketStore
        app.state.copilot_ticket_store = CopilotTicketStore()
        app.state.copilot_hub = CopilotHub()

        from tinyagentos.routes.desktop_browser.vapid import load_or_create_vapid_keypair
        app.state.vapid_keypair = load_or_create_vapid_keypair(data_dir)

        await _store_registry.init_all([
            benchmark_store, scheduler_history_store,
            council_role_registry, council_member_store,
        ])

        # Backfill all agents to the v2 persona shape and register each with
        # taosmd.  Idempotent — safe to run on every startup.
        try:
            from tinyagentos.migrations import migrate_persona_v2
            migrate_persona_v2(config.agents, register_fn=taosmd_agent_registry.register_agent)
            if config.config_path and config.config_path.exists():
                await save_config_locked(config, config.config_path)
        except Exception:
            logger.exception("persona_v2 startup migration failed")

        # Give every ownerless config/imported agent a registry owner (the
        # install owner) so its per-agent token has a user. Idempotent.
        try:
            from tinyagentos.migrations.agent_owner import assign_ownerless_agents
            _assigned = await assign_ownerless_agents(config, agent_registry_store, auth_manager)
            if _assigned and config.config_path and config.config_path.exists():
                await save_config_locked(config, config.config_path)
        except Exception:
            logger.exception("agent_owner startup migration failed")

        # Agent DM channels list the literal "user" as a member; record the
        # agent's registry owner on each so the owner keeps reading their own
        # DM now that channel reads check membership. Idempotent.
        try:
            from tinyagentos.migrations.agent_dm_owner import backfill_agent_dm_owners
            _dm_owned = await backfill_agent_dm_owners(config, agent_registry_store, chat_channels)
            if _dm_owned:
                logger.info("agent DM owner backfill: %d channel(s)", len(_dm_owned))
        except Exception:
            logger.exception("agent DM owner backfill failed")

        # Archive any agent DM channels left live by a removal path that
        # bypassed archive (a cleaned-up failed deploy, a hard-delete of a
        # never-used config row).  Idempotent -- safe on every startup.
        try:
            from tinyagentos.chat.orphan_reconcile import (
                reconcile_orphan_dm_channels,
            )
            try:
                _reg_rows = await agent_registry_store.list_all()
                _registry_ids = [
                    r.get("canonical_id") for r in _reg_rows if r.get("canonical_id")
                ]
            except Exception:  # noqa: BLE001
                _registry_ids = []
            reconciled = await reconcile_orphan_dm_channels(
                config, chat_channels, registry_ids=_registry_ids
            )
            if reconciled:
                logger.info(
                    "orphan reconcile: archived %d orphan DM channel(s) at startup",
                    len(reconciled),
                )
        except Exception:
            logger.exception("orphan DM channel reconcile failed")

        # Report (do NOT auto-clean) taOS containers with no backing agent
        # record.  Cleaning destroys a live container, so startup only surfaces
        # them; an operator cleans via POST /api/agents/reconcile-orphan-containers
        # ?clean=true.  Idempotent; only inspects taOS-prefixed containers.
        try:
            from tinyagentos.agent_orphan_reconcile import (
                find_orphaned_agent_containers,
            )
            _orphan_containers = await find_orphaned_agent_containers(config)
            if _orphan_containers:
                logger.warning(
                    "orphan reconcile: %d taOS container(s) have no backing agent "
                    "record: %s -- clean via POST "
                    "/api/agents/reconcile-orphan-containers?clean=true",
                    len(_orphan_containers),
                    ", ".join(c["name"] for c in _orphan_containers),
                )
        except Exception:
            logger.exception("orphan container reconcile (report) failed")
        # Probe installed framework versions in the BACKGROUND so the UI can
        # show whether each agent is up-to-date before any manual check is
        # triggered. Each probe does an `incus exec` into the agent container,
        # which is 1-3s cold; serialising 6+ of them blocks uvicorn from
        # accepting requests for 10-20s after a restart. The Update modal
        # polls /api/settings/update-status and feels "hung" that whole time.
        # Backgrounding this makes the restart feel instant; tags populate
        # a few seconds later and the Framework tab re-probes on open anyway.
        async def _probe_framework_versions() -> None:
            try:
                from tinyagentos.framework_update import _read_installed_tag
                for agent_dict in config.agents:
                    if agent_dict.get("framework_version_tag") is not None:
                        continue
                    fw_id = agent_dict.get("framework")
                    manifest = FRAMEWORKS.get(fw_id, {})
                    if not manifest.get("service_name"):
                        continue
                    container = f"taos-agent-{agent_dict['name']}"
                    try:
                        tag = await _read_installed_tag(container)
                        if tag:
                            agent_dict["framework_version_tag"] = tag
                    except Exception:
                        logger.warning("framework probe failed for %s", agent_dict.get("name"))
                if config.config_path:
                    await save_config_locked(config, config.config_path)
            except Exception:
                logger.exception("framework version probe failed")

        _create_supervised_task(_probe_framework_versions(), app.state._background_tasks)

        async def _ephemeral_sweep_loop(app: FastAPI) -> None:
            import asyncio as _asyncio
            _store = app.state.chat_messages
            _hub = getattr(app.state, "chat_hub", None)
            while True:
                try:
                    deleted = await _store.sweep_expired()
                    if _hub is not None:
                        for mid, cid in deleted:
                            await _hub.broadcast(cid, {
                                "type": "message_delete",
                                "seq": _hub.next_seq(),
                                "channel_id": cid,
                                "message_id": mid,
                                "deleted_at": __import__("time").time(),
                            })
                except Exception as _e:
                    logger.warning("ephemeral sweep failed: %s", _e)
                await _asyncio.sleep(300)

        _create_supervised_task(_ephemeral_sweep_loop(app), app.state._background_tasks)
        from tinyagentos.a2a_names_sender import start_registry_loops
        start_registry_loops(app)

        async def _browser_reap_loop(app: FastAPI) -> None:
            import asyncio as _asyncio
            mgr = app.state.browser_sessions
            cluster = app.state.cluster_manager
            while True:
                try:
                    auth_token = getattr(app.state, "browser_worker_auth_token", None)
                    reaped = await mgr.reap_idle()  # flips stale running→idle, returns ids
                    for sid in reaped:
                        try:
                            s = await mgr.get_session(sid)
                            if s and s.get("node") and s.get("container_id"):
                                w = cluster.get_worker(s["node"])
                                if w is not None:
                                    await mgr.stop_on_worker(
                                        sid, worker_url=w.url, container_id=s["container_id"],
                                        auth_token=auth_token, set_status=None,
                                    )
                        except Exception as _sid_e:
                            logger.warning("browser reap: stop for %s failed: %s", sid, _sid_e)
                except Exception as _e:
                    logger.warning("browser reap failed: %s", _e)
                await _asyncio.sleep(300)

        _create_supervised_task(_browser_reap_loop(app), app.state._background_tasks)

        _create_supervised_task(prune_loop(app.state.guest_outbox), app.state._background_tasks)

        # Per-agent state lives on the host and is mounted into containers.
        # See docs/design/framework-agnostic-runtime.md.
        app.state.agent_workspaces_dir.mkdir(parents=True, exist_ok=True)
        app.state.agent_memory_dir.mkdir(parents=True, exist_ok=True)
        app.state.models_dir = data_dir / "models"
        app.state.models_dir.mkdir(parents=True, exist_ok=True)
        # Shared model layout root (~/models/<backend>/<family>/<id>/...)
        # — the new home for everything backend installers download.
        # Kept distinct from the legacy data/models scan target so old
        # files there still get discovered.
        from tinyagentos.installers.model_paths import models_root
        app.state.models_root = models_root()
        app.state.models_root.mkdir(parents=True, exist_ok=True)
        app.state.torrent_settings_store = torrent_settings_store

        # Ensure the local token file exists before any request can arrive.
        # Logs the path at INFO so the user can find it.
        _local_token_path = auth_manager.local_token_path()
        auth_manager.get_local_token()
        logger.info("local auth token path: %s", _local_token_path)
        channel_hub_router.set_archive(archive)  # Wire archive for zero-loss channel message capture
        # Deliver queued conversation turns to taOSmd's ingest (session fields
        # included) off the chat path; see tinyagentos/turn_ingest.py.
        from tinyagentos.turn_ingest import TurnIngestWorker, http_sender, taosmd_base_url
        app.state.turn_ingest_worker = TurnIngestWorker(
            turn_ingest,
            http_sender(lambda: app.state.http_client, lambda: taosmd_base_url(app.state)),
        )
        app.state.turn_ingest_worker.start()
        # channel_hub_connectors, deploy_tasks, and idempotency_cache are
        # already set by the eager section; do not create new instances here.
        app.state.todo_store = todo_store
        from tinyagentos.chat.group_policy import GroupPolicy
        app.state.group_policy = GroupPolicy()
        from tinyagentos.chat.reactions import WantsReplyRegistry
        app.state.wants_reply = WantsReplyRegistry()
        from tinyagentos.chat.typing_registry import TypingRegistry
        app.state.typing = TypingRegistry()
        from tinyagentos.agent_chat_router import AgentChatRouter
        app.state.agent_chat_router = AgentChatRouter(app.state)
        app.state.benchmark_store = benchmark_store
        app.state.score_cache = score_cache
        app.state.scheduler_history_store = scheduler_history_store
        orchestrator = RestartOrchestrator(app.state)
        app.state.orchestrator = orchestrator
        # Boot-time: check if a pending restart was applied successfully
        try:
            await apply_pending_restart_check(app.state)
        except Exception:
            logger.exception("boot-time pending restart check failed")
        # Boot-time: refresh stored agent hosts from incus before resuming
        try:
            from tinyagentos.restart_orchestrator import refresh_all_agent_hosts
            await refresh_all_agent_hosts(app.state)
        except Exception:
            logger.exception("boot-time agent host refresh failed")
        # Boot-time: resume any agents that have resume notes from a prior shutdown
        try:
            await resume_agents_from_notes(app.state)
        except Exception:
            logger.exception("boot-time agent resume failed")
        # Kick off the one-time agent base image import in the background.
        # Only runs when the user has explicitly opted in via
        # TAOS_PREFETCH_BASE_IMAGE=1. Non-fatal — if GitHub is
        # unreachable or the tarball isn't published yet, deploys
        # fall back to images:debian/bookworm.
        try:
            if _is_prefetch_enabled():
                _create_supervised_task(
                    _ensure_agent_images_present(), app.state._background_tasks
                )
            else:
                logger.debug(
                    "agent_image: base image prefetch disabled "
                    "(set TAOS_PREFETCH_BASE_IMAGE=1 to enable)"
                )
        except Exception:
            logger.exception("agent base image bootstrap scheduling failed")

        # Start background health monitor
        from tinyagentos.health import HealthMonitor
        monitor = HealthMonitor(config, metrics_store, qmd_client, http_client, notif_store)
        app.state.health_monitor = monitor
        await monitor.start()

        # Store popularity: warm the GitHub-star cache in the background so the
        # /api/store catalog list reads stars from cache and never blocks on
        # GitHub. The catalog has more github.com homepages than the
        # unauthenticated rate limit allows in one pass, so the warmer walks
        # them over several passes, backing off when GitHub signals the limit.
        from tinyagentos import store_popularity
        store_popularity.configure_persistence(data_dir)

        async def _popularity_warm_loop(app: FastAPI) -> None:
            import asyncio as _asyncio
            while True:
                try:
                    repos = sorted({
                        r for a in app.state.registry.list_available()
                        if (r := store_popularity.parse_repo(getattr(a, "homepage", "") or ""))
                    })
                    if repos:
                        await store_popularity.warm_popularity_cache(repos)
                except Exception as _e:
                    logger.warning("store popularity warm failed: %s", _e)
                await _asyncio.sleep(600)

        _create_supervised_task(_popularity_warm_loop(app), app.state._background_tasks)

        # Upstream release detection for docker-image apps: the warmer
        # queries each app's container registry (daily TTL per app) so
        # the Store's Updates tab can surface apps whose catalog pin is
        # stale. The request path only reads the cache, never the
        # registry; failures read as "unknown", never as "no update".
        from tinyagentos import upstream_versions
        upstream_versions.configure_persistence(data_dir)

        async def _upstream_warm_loop(app: FastAPI) -> None:
            import asyncio as _asyncio
            while True:
                try:
                    apps = app.state.registry.list_available()
                    await upstream_versions.warm_upstream_cache(apps)
                except Exception as _e:
                    logger.warning("upstream version warm failed: %s", _e)
                # Hourly pass; warm_upstream_cache skips entries whose
                # 24h TTL has not expired, so each app is checked ~daily.
                await _asyncio.sleep(3600)

        _create_supervised_task(_upstream_warm_loop(app), app.state._background_tasks)

        # Hourly auto-update checker. Polls the git remote, notifies the
        # user on new commits, optionally applies automatically (user
        # toggle via /api/preferences/auto-update).
        auto_updater = AutoUpdateService(
            project_dir=PROJECT_DIR,
            notif_store=notif_store,
            settings_store=desktop_settings,
            app_state=app.state,
        )
        app.state.auto_updater = auto_updater
        try:
            await auto_updater.start()
        except Exception:
            logger.exception("auto-update service failed to start")
        # Seed the models cache from persisted config model lists so the first
        # picker open returns the last-known catalog without a live fetch.
        try:
            from tinyagentos.routes.providers import seed_cache_from_config
            seed_cache_from_config(app.state)
        except Exception:
            logger.exception("models cache seed failed")
        # Keep LiteLLM's model_list fresh as cloud provider catalogs change
        # upstream (e.g. a newly published model), without a restart.
        from tinyagentos.provider_refresh import CloudProviderRefresher
        provider_refresher = CloudProviderRefresher(app.state)
        app.state.provider_refresher = provider_refresher
        try:
            await provider_refresher.start()
        except Exception:
            logger.exception("cloud provider refresher failed to start")
        # Reverse sync: detect when a user changes the model in the
        # framework's native TUI and update the taOS agent record.
        from tinyagentos.framework_model_sync import FrameworkModelReconciler
        framework_reconciler = FrameworkModelReconciler(app.state)
        app.state.framework_reconciler = framework_reconciler
        try:
            await framework_reconciler.start()
        except Exception:
            logger.exception("framework model reconciler failed to start")
        await cluster_manager.start()
        # Enroll this controller as the 'local' cluster worker so route-layer
        # code (get_local_worker) picks up the in-memory signing key.
        from dataclasses import asdict as _asdict

        from tinyagentos.cluster.local_worker import enroll_local_worker
        from tinyagentos.cluster.worker_registry import set_active_manager
        _bind_port = controller_port
        # Give the local worker the controller's own hardware + backends so the
        # Cluster view shows the host's real CPU/RAM/NPU and loaded backends.
        _local_hw = _asdict(hardware_profile) if hardware_profile is not None else {}
        await enroll_local_worker(
            cluster_manager,
            bind_port=_bind_port,
            hardware=_local_hw,
            backends=list(config.backends or []),
        )
        set_active_manager(cluster_manager)
        # Self-heartbeat the local worker so it stays online + refreshes its
        # backends/loaded-models like a real worker (it never gets heartbeats
        # from elsewhere — it IS the controller). Source backends from the LIVE
        # catalog (which probes for loaded models), not config.backends (static,
        # no model data). The lambda is evaluated each tick so it self-heals
        # once the catalog has completed its first probe.
        from tinyagentos.cluster.local_worker import local_heartbeat_loop
        app.state.local_heartbeat_task = asyncio.create_task(
            local_heartbeat_loop(
                cluster_manager,
                config,
                backends_provider=lambda: [e.to_dict() for e in backend_catalog.backends()],
            ),
            name="local-heartbeat",
        )
        # After the first probe, mark auto-managed backends that are not
        # currently reachable as "stopped" so the scheduler knows to start
        # them on demand rather than treating them as permanently broken.
        # tsk-xjwolt: BackendCatalog.start() no longer blocks on the first
        # probe, so this reconcile runs once via a one-shot subscriber
        # instead of reading the (still-empty) entries dict immediately after
        # start() returns. It has to be defined HERE, above the subscribe()
        # call: a nested def is a local binding of lifespan(), so naming it
        # any earlier raises UnboundLocalError and fails app startup.
        _lifecycle_reconciled = {"done": False}

        async def _reconcile_auto_manage_lifecycle() -> None:
            """Reconcile auto-managed backend lifecycle state, once, against
            the first completed probe pass."""
            if _lifecycle_reconciled["done"]:
                return
            _lifecycle_reconciled["done"] = True
            for _entry in backend_catalog.backends():
                _b_conf = next(
                    (b for b in config.backends if b["name"] == _entry.name), {}
                )
                if _b_conf.get("auto_manage") and _entry.status != "ok":
                    backend_catalog.set_lifecycle_state(_entry.name, "stopped")

        app.state.lazy_backend_proxies = lazy_proxies

        # Start the live backend catalog — everything that asks "what's
        # available?" reads from this rather than the filesystem.
        # tsk-xjwolt: start() does NOT block on the first probe anymore.
        # Unreachable backends would otherwise stack their connect timeouts
        # before :6969 can accept a single request. Probes run in the
        # background; subscribe() is registered before start() so the very
        # first probe pass cannot fire past an unregistered subscriber.
        backend_catalog.subscribe(_reconcile_auto_manage_lifecycle)
        try:
            await backend_catalog.start()
        except Exception:
            logger.exception("backend catalog failed to start — routes will fall back to static config")
        app.state.backend_catalog = backend_catalog

        # LifecycleManager — on-demand start/stop for auto-managed backends.
        lifecycle_manager = LifecycleManager(backend_catalog)
        lifecycle_manager.shared_client = http_client  # reuse shared client (#660)
        app.state.lifecycle_manager = lifecycle_manager

        # Trace registry — per-agent hourly-bucketed SQLite for zero-loss capture.
        from tinyagentos.trace_store import TraceStoreRegistry
        app.state.trace_registry = TraceStoreRegistry(data_dir)

        # OTel receiver + emitter — Phase 2 observability.
        # SpanStoreRegistry is created here (lifespan) and stored on app.state
        # so both the /v1/traces receiver route and the /otel-spans read route
        # share the same registry instance.
        from tinyagentos.otel.emitter import OTelEmitter
        from tinyagentos.otel.receiver import setup_receiver
        _span_registry = setup_receiver(app.state, data_dir)
        # Wire the emitter into each AgentTraceStore so record() → emit() works.
        # Emitter points at this process's own /v1/traces route (same port as the
        # main app).  The port is read from config; default 6969.
        _bind_port_for_emitter = controller_port
        _otel_emitter = OTelEmitter(
            receiver_url=f"http://localhost:{_bind_port_for_emitter}"
        )
        app.state.otel_emitter = _otel_emitter
        # Inject the emitter into the trace registry so AgentTraceStore.record()
        # can call it after each write.
        app.state.trace_registry.set_emitter(_otel_emitter)
        # Phase 4: reasoning judge — fire on lifecycle session_end.
        from tinyagentos.otel.judge import ReasoningJudge
        # The gateway on this controller, as the host (local token = the
        # admin kind). The gateway is always mounted (LiteLLM removal 2b-2a).
        _judge = ReasoningJudge(
            litellm_base_url=f"http://127.0.0.1:{controller_port}/api/llm/v1",
            litellm_api_key=app.state.auth.get_local_token() or "",
        )
        app.state.trace_registry.set_judge(_judge)

        # Bridge session registry — per-agent queue + accumulator for openclaw.
        from tinyagentos.bridge_session import BridgeSessionRegistry
        app.state.bridge_sessions = BridgeSessionRegistry(
            trace_registry=app.state.trace_registry,
            chat_messages=chat_messages,
            chat_channels=chat_channels,
            chat_hub=chat_hub,
            archive=getattr(app.state, "archive", None),
            session_turns=session_turns,
            turn_ingest=turn_ingest,
        )
        app.state.bridge_sessions._router = app.state.agent_chat_router
        app.state.bridge_sessions._guest_outbox = guest_outbox
        # A guest is any slug without a config agent of that name.
        app.state.bridge_sessions._is_guest = lambda slug: not any(
            str(a.get("name") or "").strip().lower() == str(slug).lower()
            for a in (getattr(app.state.config, "agents", None) or [])
        )

        # Joined view of the registry cache + live catalog probes.
        # Used by the Store / Dashboard / Models routes instead of
        # registry.is_installed() / list_installed() directly.
        app.state.installation_state = InstallationState(registry, backend_catalog)

        # In-memory install progress store. Read by /api/store/install-progress*
        # endpoints; written by the install-v2 dispatcher and the
        # download_file callback.
        from tinyagentos.install_progress import get_global_store
        app.state.install_progress_store = get_global_store()


        # Start the score cache — bridges the async benchmark store to the
        # scheduler's sync admission path via a 15s polling loop.
        try:
            await score_cache.start()
        except Exception:
            logger.exception("score cache failed to start — scheduler will route by tier only")

        # Build the resource scheduler from hardware profile + live catalog.
        # Phase 1: local resources only (NPU + CPU), capability-based routing
        # with fallback and priority. Cluster-aware dispatch is Phase 3.
        resource_scheduler = None
        try:
            resource_scheduler = build_resource_scheduler(
                hardware_profile,
                backend_catalog,
                benchmark_store=benchmark_store,
                score_cache=score_cache,
                history_store=scheduler_history_store,
            )
            app.state.resource_scheduler = resource_scheduler
            logger.info(
                "resource scheduler ready: %s",
                [r.name for r in resource_scheduler.resources()],
            )
        except Exception:
            logger.exception("resource scheduler failed to build — routes will use static config")
            app.state.resource_scheduler = None

        # Single VRAM authority (taOS #185). One VramReservationManager is the
        # sole ledger: it does atomic check-and-reserve so two concurrent model
        # loads cannot both pass a VRAM check before either consumes physical
        # VRAM (TOCTOU, #1706). The GPU arbiter reserves against THIS SAME
        # instance for scheduler tasks, and the model-load path
        # (routes/models.py) reserves against it too, so there is exactly one
        # ledger and no double-counting.
        vram_reservation = VramReservationManager()
        app.state.vram_reservation = vram_reservation

        # Build the GPU arbiter — VRAM-accounted admission control, queuing, and
        # eviction for GPU-bound scheduler workloads, layered on the resource
        # scheduler. It shares the reservation ledger above (does not keep its
        # own), so admission for tasks and model loads draws from one authority.
        try:
            gpu_arbiter = GpuArbiter(
                scheduler=resource_scheduler if resource_scheduler is not None else None,
                cluster_manager=cluster_manager,
                vram_reservation=vram_reservation,
                max_queue_size=100,
                eviction_enabled=True,
            )
            await gpu_arbiter.start()
            app.state.gpu_arbiter = gpu_arbiter
            cluster_manager._gpu_arbiter = gpu_arbiter
            logger.info("GPU arbiter ready (queue size=100, eviction=enabled, shared VRAM ledger)")
        except Exception:
            logger.exception("GPU arbiter failed to start — GPU tasks will use vanilla scheduler")
            app.state.gpu_arbiter = None

        # Container runtime was configured eagerly in create_app (so tests
        # that never enter the lifespan still get a backend); the settings
        # route re-applies it immediately on change, so no re-detect here.

        # Disk quota monitor — build and attach to app state so the route
        # handler can reuse the same instance (preserves in-memory last_state).
        try:
            from tinyagentos.containers.backend import get_backend as _get_container_backend
            from tinyagentos.disk_quota import DiskQuotaMonitor
            _dq_backend = _get_container_backend()
            app.state.disk_quota_monitor = DiskQuotaMonitor(config, _dq_backend, notif_store, registry=agent_registry_store, auth=auth_manager)
        except Exception:
            logger.exception(
                "disk quota monitor failed to initialise (likely because no container backend is "
                "configured); container-quota tracking disabled, system-wide disk usage still "
                "reported via shutil.disk_usage()"
            )
            app.state.disk_quota_monitor = None

        try:
            from tinyagentos.projects.a2a import backfill_all as _a2a_backfill_all
            _n = await _a2a_backfill_all(
                chat_channels, project_store, config=config,
                agent_registry=agent_registry_store,
            )
            logger.info("a2a backfill: ensured channels for %d active projects", _n)
        except Exception:
            logger.exception("a2a backfill failed")

        # Beads bridge: project task graph ↔ A2A coordination channel.
        # See docs/superpowers/specs/2026-04-27-projects-beads-bridge-design.md.
        # Construction failure must not break boot — log and continue
        # without a bridge; routes already null-check app.state.beads_bridge.
        try:
            from tinyagentos.projects.beads_bridge import BeadsBridge
            beads_bridge = BeadsBridge(
                project_store=project_store,
                task_store=project_task_store,
                channel_store=chat_channels,
                msg_store=chat_messages,
                broker=project_event_broker,
                data_root=projects_root,
                config=config,
            )
            await beads_bridge.start()
            await beads_bridge.backfill_active()
            app.state.beads_bridge = beads_bridge
            logger.info("beads bridge ready")
        except Exception:
            logger.exception("beads bridge failed to start — continuing without")
            app.state.beads_bridge = None

        # Routines executor: sweeps due cron routines every 60s, creating a
        # project task and best-effort waking the assignee for each. A plain
        # supervised loop (not a class with its own start/stop) so it rides
        # the existing bounded cancel_and_wait shutdown path below like every
        # other background loop.
        from tinyagentos.projects.routine_runner import routine_tick_loop
        _create_supervised_task(routine_tick_loop(app.state), app.state._background_tasks)

        # Scheduled tasks executor: sweeps due TaskScheduler entries every 60s
        # and dispatches each via an allow-listed handler (v1: create_backup
        # only). Always runs; cheap no-op unless a task is due.
        from tinyagentos.scheduler.task_runner import scheduled_task_tick_loop
        _create_supervised_task(scheduled_task_tick_loop(app.state), app.state._background_tasks)

        # Agent heartbeat: every 60s, wakes each idle running agent with its
        # next ready task (opt-in via config.server["agent_heartbeat_enabled"],
        # default off). Same supervised-loop pattern as routine_tick_loop above.
        from tinyagentos.agent_heartbeat import agent_heartbeat_loop
        _create_supervised_task(agent_heartbeat_loop(app.state), app.state._background_tasks)

        from tinyagentos.projects.dispatcher import DispatcherService, dispatcher_tick_loop
        app.state.dispatcher_service = DispatcherService(app.state)
        _create_supervised_task(dispatcher_tick_loop(app.state), app.state._background_tasks)

        try:
            canvas_snapshotter = CanvasSnapshotter(
                project_store=project_store,
                canvas_store=project_canvas_store,
                broker=project_event_broker,
                data_root=projects_root,
            )
            await canvas_snapshotter.start()
            await canvas_snapshotter.backfill_active()
            app.state.canvas_snapshotter = canvas_snapshotter
        except Exception:
            logger.exception("canvas snapshotter failed to start")
            app.state.canvas_snapshotter = None

        # mDNS publisher -- advertises http://taos.local:<port>/ on the LAN.
        # Failure must never break startup; the publisher swallows its own
        # errors but wrap it again here for belt-and-braces.
        mdns_enabled = config.mdns.get("enabled", True)
        if isinstance(mdns_enabled, str):
            mdns_enabled = mdns_enabled.strip().lower() not in {"0", "false", "no", "off"}
        if not mdns_enabled or (
            os.environ.get("TAOS_MDNS", "") == "0"
        ):
            app.state.mdns_publisher = None
        else:
            try:
                from tinyagentos.services.mdns_publisher import MdnsPublisher

                # Discovery service (#119): advertise this controller to
                # fresh workers under its hub identity fingerprint and
                # hardware tier. Best-effort -- if the identity is not
                # available the publisher simply skips the discovery
                # service and still publishes taos.local.
                discovery_kwargs: dict = {}
                try:
                    from tinyagentos.hub.identity import (
                        exists as identity_exists,
                    )
                    from tinyagentos.hub.identity import (
                        signing_fingerprint,
                    )

                    # Only advertise a fingerprint when this node already
                    # has a hub identity. signing_fingerprint() is
                    # load-or-create: calling it on a cold node MINTS a
                    # keystore as a side effect of advertising. That write
                    # lands in the globally-resolved data dir
                    # (resolve_data_dir: TAOS_DATA_DIR or the project
                    # default), NOT create_app's data_dir, so on a fresh
                    # checkout the first mDNS-enabled boot wrote
                    # <project>/data/hub/identity.json -- which the
                    # data-guard plugin (tests/_data_guard_plugin.py) fails
                    # the whole test run for, and which in production mints
                    # a keypair the operator never asked for. The discovery
                    # service is only meaningful with an identity to verify
                    # against, so a cold node skips it and still publishes
                    # taos.local (workers fall back to manual URL entry --
                    # the publisher's documented no-fingerprint path).
                    if identity_exists():
                        discovery_kwargs["fingerprint"] = signing_fingerprint()
                except Exception:
                    logger.debug(
                        "mDNS: hub identity unavailable -- discovery "
                        "service will not be published",
                        exc_info=True,
                    )
                if hardware_profile is not None:
                    discovery_kwargs["tier"] = hardware_profile.profile_id
                # The advertised tier reveals the hardware profile to
                # the whole LAN; mdns.advertise_tier: false in config
                # keeps it out of the TXT records (default: advertise).
                tier_opt = config.mdns.get("advertise_tier", True)
                if isinstance(tier_opt, str):
                    tier_opt = tier_opt.strip().lower() not in {
                        "0", "false", "no", "off",
                    }
                if not tier_opt:
                    # Only passed on opt-out: the publisher defaults to
                    # advertising the tier, and the construction seam
                    # stays minimal for the common case -- the same
                    # pattern as the fingerprint/tier kwargs above, and
                    # the one the version-endpoint test doubles record.
                    discovery_kwargs["advertise_tier"] = False
                mdns_publisher = MdnsPublisher(
                    data_dir=data_dir, port=controller_port,
                    **discovery_kwargs,
                )
                await mdns_publisher.start()
                app.state.mdns_publisher = mdns_publisher
            except Exception:
                logger.exception("mdns publisher failed to start — continuing without")
                app.state.mdns_publisher = None

        # Bundled mDNS reflector for cast discovery across a container
        # bridge. Opt-in via config.yaml ``mdns_reflector.enabled``; when on,
        # start() never raises and a broken bridge is reported by
        # GET /api/cast/discovery/status rather than hidden.
        app.state.mdns_reflector = None
        app.state.mdns_reflector_start_error = None
        if (config.mdns_reflector or {}).get("enabled") is True:
            try:
                from tinyagentos.services.mdns_reflector import MdnsReflector
                mdns_reflector = MdnsReflector.from_config(config.mdns_reflector)
                await mdns_reflector.start()
                app.state.mdns_reflector = mdns_reflector
            except Exception as exc:
                logger.exception("mdns reflector failed to start, continuing without")
                app.state.mdns_reflector_start_error = str(exc) or type(exc).__name__

        # System event bus — unified typed-event broadcast.
        from tinyagentos.events import EventBus, SystemEventStore
        from tinyagentos.events.bus import SystemEvent as _SystemEvent
        _system_events = SystemEventStore(data_dir / "system-events.db")
        await _store_registry.init(_system_events)
        app.state.system_events = _system_events
        app.state.event_bus = EventBus()
        # tsk-yh36f7: late-bind the bus to the task store so every task mutation
        # is announced on /api/os/events as projects.task.changed (project-scoped).
        project_task_store.set_event_bus(app.state.event_bus)

        # Model Activity feed (#208): bounded in-process ring buffer that the
        # scheduler and LLM gateway record into; the Activity app reads it via
        # GET /api/activity/models and the SSE stream. No init()/close(): it is
        # pure in-memory state, deliberately not persisted.
        from tinyagentos.model_activity import ModelActivityFeed
        app.state.model_activity = ModelActivityFeed()

        # Core-aware model scheduler (tsk-mo6f5o): manages resident model
        # records with NPU-core-aware scheduling and in-use accounting.
        # Constructed with the activity feed for lifecycle events. Pressure
        # eviction stays registry-only (no evict_fn); TTL idle eviction
        # (#62) is wired with a real unload hook below.
        from typing import Optional as _Optional

        from tinyagentos.backend_unload import unload_model as _unload_model
        from tinyagentos.scheduler.core_aware_scheduler import CoreAwareModelScheduler
        from tinyagentos.scheduler.loaded_model import LoadedModel as _LoadedModel
        from tinyagentos.scheduler.loaded_model import (
            parse_ttl_seconds as _parse_ttl_seconds,
        )
        from tinyagentos.scheduler.resource_shape import get_default_shape

        # Idle TTL eviction (#62): the sweep unloads residents idle past
        # their per-class TTL through backend_unload, honouring the
        # catalog ttl_seconds override (manifest lifecycle.ttl_seconds).
        # The closures resolve the resident's backend name against the
        # live config on every call, so backends added after startup
        # are covered.
        def _backend_config_for(name: str) -> _Optional[dict]:
            for b in config.backends:
                if b.get("name") == name:
                    return b
            return None

        async def _idle_unload(model: _LoadedModel) -> bool:
            backend = _backend_config_for(model.backend)
            if backend is None:
                return False
            async with httpx.AsyncClient() as client:
                return await _unload_model(
                    client,
                    backend_type=backend.get("type", ""),
                    base_url=backend.get("url", ""),
                    model=model.model_id,
                )

        def _ttl_resolver(model: _LoadedModel) -> _Optional[float]:
            backend = _backend_config_for(model.backend)
            if backend is None:
                return None
            # Shared guarded parser: a manifest value like "30s" or
            # "nan" must fall back to the class TTL, never raise into
            # (or silently corrupt) the idle sweep.
            return _parse_ttl_seconds(backend.get("ttl_seconds"))

        def _backend_type_lookup(name: str) -> str:
            backend = _backend_config_for(name)
            return (backend or {}).get("type", "")

        app.state.model_scheduler = CoreAwareModelScheduler(
            shape_lookup=get_default_shape,
            activity_feed=app.state.model_activity,
            idle_unload_fn=_idle_unload,
            ttl_resolver=_ttl_resolver,
            backend_type_lookup=_backend_type_lookup,
        )
        _create_supervised_task(
            app.state.model_scheduler.idle_eviction_loop(),
            app.state._background_tasks,
        )

        # Wire NotificationStore → EventBus so SSE clients get instant push.
        # The emitter is best-effort: failures are logged and never break add().
        async def _notify_emitter(row: dict) -> None:
            ev = _SystemEvent(
                kind="notification.added",
                source="system",
                targets=["broadcast"],
                payload=row,
            )
            user_id = row.get("user_id")
            if user_id:
                await app.state.event_bus.publish_to(f"user:{user_id}", ev)
            else:
                await app.state.event_bus.broadcast(ev)

        notif_store.set_event_emitter(_notify_emitter)

        # Wire NotificationStore -> OS-level PWA web-push so notifications reach
        # an installed PWA even when taOS is closed. Uses its own VAPID keypair
        # (separate file + purpose from the Browser copilot push). Strictly
        # best-effort: keypair-load failure disables push but never blocks
        # startup, and the sender itself is dispatched off-loop inside add().
        try:
            from tinyagentos.device_push_audience import broadcast_check
            from tinyagentos.notifications_push import send_device_push, send_web_push
            from tinyagentos.routes.desktop_browser.vapid import load_or_create_vapid_keypair

            app.state.notif_vapid_keypair = load_or_create_vapid_keypair(
                data_dir, filename="notif_vapid.pem"
            )

            async def _web_push_sender(row: dict) -> None:
                # Broadcast rows were decided in the store with default
                # prefs (there is no recipient at insert time); apply each
                # subscription owner's own mute / style / DND before the
                # fan-out so a suppressed broadcast never reaches them
                # (#206). Personal rows pass no check: add() decided them.
                delivery_check = None
                persistent_check = None
                if not row.get("user_id"):
                    _source = row.get("source") or "system"

                    delivery_check = broadcast_check(app.state.auth, notif_store, _source)

                    async def _broadcast_persistent(
                        user_id: str, _src: str = _source
                    ) -> bool:
                        return (
                            await notif_store.live_delivery_style(user_id, _src)
                            == "alert"
                        )

                    persistent_check = _broadcast_persistent

                await send_web_push(
                    row,
                    store=app.state.notif_push_store,
                    vapid=app.state.notif_vapid_keypair,
                    delivery_check=delivery_check,
                    persistent_check=persistent_check,
                )
                await send_device_push(
                    row,
                    device_store=app.state.device_store,
                    apns_sender=app.state.apns_sender,
                    up_sender=app.state.unifiedpush_sender, delivery_check=delivery_check,
                )

            notif_store.set_push_sender(_web_push_sender)
        except Exception:
            app.state.notif_vapid_keypair = None
            logger.warning("notif web-push disabled: VAPID keypair unavailable", exc_info=True)

        # Load the store signing keypair — deferred to the lifespan so a
        # read-only data_dir does not brick startup.  When the keypair
        # cannot be loaded, signing is silently disabled and the install
        # gate skips signature verification.
        try:
            _store_priv, _store_pub = load_or_create_store_signing_keypair(data_dir)
            if _store_priv is not None:
                registry.set_signing_key(_store_priv)
                app.state.store_signing_pubkey = _store_pub
        except (OSError, PermissionError):
            logger.warning(
                "store signing keypair could not be created (data_dir=%s may be "
                "read-only) — catalog signatures will not be available",
                data_dir,
            )

        # All startup init complete — allow requests through.
        from tinyagentos.agent_budget_store import AgentBudgetStore, default_budget_path
        app.state.agent_budget_store = AgentBudgetStore(default_budget_path(data_dir))

        # Gateway cutover: point every agent proxy device still on an old
        # LiteLLM port at the gateway agent listener (there is no LiteLLM to
        # go back to). A no-op unless __main__ recorded the listener port.
        from tinyagentos.llm_gateway.cutover import run_startup_reconcile
        _create_supervised_task(run_startup_reconcile(app.state), app.state._background_tasks)
        from tinyagentos.agent_controller_listener import run_startup_reconcile as _agent_ctl_reconcile
        _create_supervised_task(_agent_ctl_reconcile(app.state), app.state._background_tasks)

        from tinyagentos.qmd_service import run_qmd_service_check
        _create_supervised_task(run_qmd_service_check(app.state), app.state._background_tasks)

        app.state._startup_complete = True
        # Repair the installed stop script when this process can write it.
        # A service user cannot write /usr/local/bin or /etc; that case logs
        # once and names the install step that owns the write.
        from tinyagentos.startup_graceful_stop import refresh_installed_stop_files

        app.state.graceful_stop_refresh = await refresh_installed_stop_files(
            PROJECT_DIR,
            notifications=getattr(app.state, "notifications", None),
        )
        logger.info("startup complete — accepting requests")

        # Desktop single sign-on socket. Never fatal. The cluster-SSO remote
        # issuer is wired inside the helper (file-size ratchet, tsk-fmz7xa).
        _sso = await start_desktop_sso_socket(app, auth_manager)

        # Bind lazy proxies last. Ports were chosen earlier so callers
        # already use them. start_lazy_proxies never raises.
        await start_lazy_proxies(getattr(app.state, "lazy_backend_proxies", {}))

        yield
        if _sso is not None:
            await _sso.stop()
        # NOTE: controller restart/shutdown does NOT touch agent containers --
        # agents keep running independently across a controller restart, so
        # there's nothing to gracefully drain here. Only true system halt
        # (system-shutdown) and explicit agent pause/stop go through the
        # orchestrator.

        # Cancel supervised background tasks (fire-and-forget loops etc.) plus
        # the local-heartbeat loop under ONE bounded budget. An unbounded gather
        # here is what stranded shutdown in the FastAPI lifespan: if any loop did
        # not unwind promptly on cancel, the context manager blocked until systemd
        # SIGKILLed the process at TimeoutStopUSec (~45s). cancel_and_wait caps the
        # wait and logs any straggler by name instead of blocking forever.
        _tiw = getattr(app.state, "turn_ingest_worker", None)
        if _tiw is not None:
            await _tiw.stop()
        _bg = set(getattr(app.state, "_background_tasks", set()))
        _hb_task = getattr(app.state, "local_heartbeat_task", None)
        if _hb_task is not None:
            _bg.add(_hb_task)
        await cancel_and_wait(_bg, timeout=5.0)

        # Unregister mDNS first so the goodbye packet goes out before other
        # services start tearing down (and potentially blocking the loop).
        _mdns = getattr(app.state, "mdns_publisher", None)
        if _mdns is not None:
            try:
                await _mdns.stop()
            except Exception:
                logger.exception("mdns publisher stop failed")
        _refl = getattr(app.state, "mdns_reflector", None)
        if _refl is not None:
            try:
                await _refl.stop()
            except Exception:
                logger.exception("mdns reflector stop failed")
        adapter_manager.stop_all()
        for c in list(getattr(app.state, "channel_hub_connectors", {}).values()):
            await c.stop()
        await score_cache.stop()
        await backend_catalog.stop()
        await stop_lazy_proxies(getattr(app.state, "lazy_backend_proxies", {}))
        # local_heartbeat_task is cancelled+awaited above under the bounded
        # cancel_and_wait budget alongside the supervised background tasks.
        await cluster_manager.stop()
        if app.state.gpu_arbiter is not None:
            await app.state.gpu_arbiter.stop()
        try:
            from tinyagentos.taos_agent_runtime import stop_taos_opencode_server
            await stop_taos_opencode_server(app.state)
        except Exception:
            logger.exception("taos opencode server stop failed")
        await monitor.stop()
        try:
            await auto_updater.stop()
        except Exception:
            pass
        try:
            await provider_refresher.stop()
        except Exception:
            pass
        try:
            await framework_reconciler.stop()
        except Exception:
            pass
        await app.state.mcp_supervisor.stop_all()
        await app.state.trace_registry.close_all()
        _emitter = getattr(app.state, "otel_emitter", None)
        if _emitter is not None:
            try:
                await _emitter.close()
            except Exception:
                pass
        _span_reg = getattr(app.state, "span_store_registry", None)
        if _span_reg is not None:
            try:
                await _span_reg.close_all()
            except Exception:
                pass
        await mcp_store.close()
        await scheduler_history_store.close()
        await benchmark_store.close()
        await skills.close()
        await themes.close()
        await knowledge_monitor.stop()
        await knowledge_store.close()
        await agent_browsers.close()
        await browser_sessions.close()
        await browsing_history.close()
        await knowledge_graph.close()
        await release_archive_writer(archive)
        app.state.archive = None
        try:
            from tinyagentos.routes import hardware_bluetooth as _bt_routes
            _bt_routes.cancel_discovery_timers()
        except Exception:
            pass
        await close_system_bus()
        await installed_apps.close()
        await feedback_store.close()
        await client_log_store.close()
        await userspace_apps.close()
        await userspace_data.close()
        await office_docs.close()
        await web_sites.close()
        await song_store.close()
        await lora_store.close()
        await design_docs.close()
        await contacts_store.close()
        await coding_workspaces_store.close()
        await install_registry_store.close()
        set_creation_recorder(None)
        await app_containers_store.close()
        await user_memory.close()
        await desktop_settings.close()
        await taos_agent_actions.close()
        await device_stores.close()
        await device_pair_requests_store.close()
        # Close the APNs sender's httpx client (self-created by HttpApnsSender);
        # guarded so the Null sender or a missing attribute is a no-op.
        _apns = getattr(app.state, "apns_sender", None)
        if _apns is not None and hasattr(_apns, "aclose"):
            try:
                await _apns.aclose()
            except Exception:
                logger.exception("apns sender aclose failed")
        _up = getattr(app.state, "unifiedpush_sender", None)
        if _up is not None and hasattr(_up, "aclose"):
            try:
                await _up.aclose()
            except Exception:
                logger.exception("unifiedpush sender aclose failed")
        await canvas_store.close()
        try:
            bb = getattr(app.state, "beads_bridge", None)
            if bb is not None:
                await bb.stop()
        except Exception:
            logger.exception("beads bridge stop failed")
        cs_snap = getattr(app.state, "canvas_snapshotter", None)
        if cs_snap is not None:
            try:
                await cs_snap.stop()
            except Exception:
                logger.exception("canvas snapshotter stop failed")
        await project_canvas_store.close()
        await doc_review_store.close()
        await project_notes_store.close()
        await project_lists_store.close()
        await project_list_entries_store.close()
        await project_invite_store.close()
        await strike_store.close()
        await project_task_store.close()
        await project_element_store.close()
        await routine_store.close()
        await dispatcher_store.close()
        await project_store.close()
        await chat_channels.close()
        await chat_messages.close()
        await session_turns.close()
        await turn_ingest.close()
        await peer_outbox_store.close()
        await guest_outbox.close()
        await expert_agents.close()
        await streaming_sessions.close()
        await shared_folders.close()
        await agent_messages.close()
        await conversion_manager.close()
        await training_manager.close()
        await scheduler.close()
        await channel_store.close()
        await relationship_mgr.close()
        await browser_cookie_store.close()
        await browser_store.close()
        await secrets_store.close()
        await broker_store.close()
        await mail_store.close()
        await notif_store.close()
        await device_link_store.close()
        await notif_push_store.close()
        await app.state.system_events.close()
        await metrics_store.close()
        await qmd_client.close()
        await http_client.aclose()
        await agent_grants_store.close()
        await x_watch_store.close()
        await app_grants_store.close()
        await license_acceptances_store.close()
        await gpu_placement_store.close()
        await gpu_queue_store.close()
        await agent_model_key_store.close()
        await auth_requests_store.close()
        await password_reset_store.close()
        await cluster_pairing_store.close()
        await agent_registry_store.close()
        await agent_view_store.close()
        await github_identities_store.close()
        await github_app_installations.close()
        # Backstop: close every aiosqlite-backed store opened during this
        # lifespan. Stores register themselves in BaseStore.init, so this
        # covers stores wired to app.state as well as any store opened outside
        # it -- no idle connection worker thread outlives the app. close() is
        # idempotent, so explicit closes above are harmless no-ops here.
        from tinyagentos.base_store import open_stores as _open_stores

        for _store in list(_open_stores()):
            try:
                await _store.close()
            except Exception:
                logger.exception("shutdown: close failed for %s", type(_store).__name__)

        # Close every store tracked by the lifecycle registry (per-store error
        # logging so one failure never skips the rest).
        try:
            _reg = getattr(app.state, "store_registry", None)
            if _reg is not None:
                await _reg.close_all()
        except Exception:
            logger.exception("store registry close_all failed")

    @asynccontextmanager
    async def _lifespan_releasing_archive(app: FastAPI):
        # Release the archive writer on every exit path, including a start-up
        # that fails after the writer was taken.  Only the object this start
        # registered is released (app.state._archive_writer), so a start that
        # was refused because another app holds the directory frees nothing.
        try:
            async with lifespan(app):
                yield
        finally:
            held = getattr(app.state, "_archive_writer", None)
            if held is not None:
                await release_archive_writer(held)

    app = FastAPI(title="TinyAgentOS", version=tinyagentos.__version__, lifespan=_lifespan_releasing_archive)

    # An unreadable account store must never be answered with a plausible
    # empty result — "no such user" and "cannot read the users" are different
    # facts, and conflating them is what produced the 2026-08-21 onboarding
    # screen. Reads therefore raise, and one handler turns that into a single
    # honest answer instead of an opaque 500 per route.
    from fastapi.responses import JSONResponse

    from tinyagentos.auth import AuthStoreCorruptError

    @app.exception_handler(AuthStoreCorruptError)
    async def _account_store_unreadable(request, exc):  # noqa: ANN001
        logger.error("account store unreadable serving %s: %s", request.url.path, exc)
        return JSONResponse(
            {
                "error": "account_store_unreadable",
                "detail": (
                    "The account store exists but cannot be read. Accounts are "
                    "not lost; restore it from a backup — see "
                    "docs/runbooks/controller-rescue.md."
                ),
            },
            status_code=503,
        )

    # LLM gateway keys: the default keystore location for mint/revoke callers
    # (node pairing, agent lifecycle) that pass no data_dir.
    from tinyagentos.llm_gateway.auth import configure_gateway_keystore
    configure_gateway_keystore(data_dir)

    # Auth middleware -- added first so it is innermost. Starlette builds the
    # middleware stack in reverse add order (last added is outermost), so the
    # first-added middleware wraps the route last in the request chain, keeping
    # Auth sitting between the route and every downstream header/compression/
    # cookie layer.
    from tinyagentos.auth_middleware import AuthMiddleware
    app.add_middleware(AuthMiddleware)

    from tinyagentos.middleware.version_header import VersionHeaderMiddleware
    app.add_middleware(VersionHeaderMiddleware)

    from tinyagentos.middleware.security_headers import SecurityHeadersMiddleware
    app.add_middleware(SecurityHeadersMiddleware)

    # GZip compression for faster transfers on slow SD card / network.
    # Added BEFORE CSRF so it is innermost to the cookie-setting layer: the
    # body is compressed but Set-Cookie headers are not (BREACH precondition).
    app.add_middleware(GZipMiddleware, minimum_size=500)

    from tinyagentos.middleware.csrf import CSRFMiddleware
    app.add_middleware(CSRFMiddleware)

    # Startup guard — return 503 for non-exempt requests that arrive before
    # the lifespan has finished initialising app state.  Added last so it is
    # outermost (Starlette wraps in reverse add_middleware order) and runs
    # before auth, preventing partially-constructed state from reaching routes.
    from starlette.responses import JSONResponse as _JSONResponse
    from starlette.types import ASGIApp, Receive, Scope, Send

    class _StartupGuardMiddleware:
        """Plain ASGI middleware: no per-request anyio task group.

        Unlike BaseHTTPMiddleware this adds no wrapping to the request path
        once startup has completed -- one state flag check, then straight
        through to the inner app.  Before startup completes it returns 503
        for non-exempt paths and lets exempt paths and non-HTTP scopes
        through untouched.
        """

        def __init__(self, app: ASGIApp) -> None:
            self.app = app

        async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
            # Default True so that test clients that don't run the lifespan
            # pass through uninhibited.  The lifespan explicitly sets this to
            # False at startup entry and True once init is complete, so the
            # guard is only active during a real server boot sequence.
            if scope["type"] != "http" or getattr(
                scope["app"].state, "_startup_complete", True
            ):
                await self.app(scope, receive, send)
                return
            path = scope.get("path", "")
            if path not in _STARTUP_EXEMPT_PATHS and not any(
                path.startswith(p) for p in _STARTUP_EXEMPT_PREFIXES
            ):
                response = _JSONResponse(
                    {"detail": "Service starting, please retry shortly"},
                    status_code=503,
                )
                await response(scope, receive, send)
                return
            await self.app(scope, receive, send)

    app.add_middleware(_StartupGuardMiddleware)

    # Upload body caps — added last so it is the outermost layer and the cap is
    # armed before anything downstream (FastAPI's multipart parsing included)
    # pulls a byte of the body. See the module docstring for why a route-level
    # read(cap + 1) is too late to stop the spooling.
    from tinyagentos.middleware.upload_body_limit import UploadBodyLimitMiddleware
    app.add_middleware(UploadBodyLimitMiddleware)
    # _background_tasks collects all fire-and-forget asyncio.Task handles so
    # they can be cancelled on shutdown and exceptions can be logged.
    # _startup_complete is NOT set here — the lifespan arms the guard (False)
    # at entry and clears it (True) once all init is done.  Tests that do not
    # run the lifespan leave the attribute absent, so the middleware defaults
    # to True (ready) and lets requests through.
    app.state._background_tasks: set = set()

    # Set state eagerly so it's available even without lifespan (e.g. tests)
    app.state.config = config
    from tinyagentos.activity.bus import BusReader
    from tinyagentos.activity.feed import ActivityFeed
    app.state.activity_feed = ActivityFeed()
    app.state.activity_bus = BusReader(app.state.activity_feed)
    app.state.config_path = config_path
    app.state.data_dir = data_dir
    device_state.seed_id_epoch(app.state.data_dir)
    app.state.agent_workspaces_dir = data_dir / "agent-workspaces"
    app.state.agent_memory_dir = data_dir / "agent-memory"
    app.state.agent_workspaces_dir.mkdir(parents=True, exist_ok=True)
    app.state.agent_memory_dir.mkdir(parents=True, exist_ok=True)
    app.state.metrics = metrics_store
    app.state.notifications = notif_store
    app.state.device_link = device_link_store
    # Cluster SSO (tsk-fmz7xa): one helper call creates the store, attaches
    # app.state.sso and installs the logout sign-out middleware, keeping this
    # size-ratcheted file at its baseline (the store registry inits the schema).
    sso_store = wire_cluster_sso(app, data_dir)
    app.state.notif_push_store = notif_push_store
    app.state.notif_vapid_keypair = None
    app.state.qmd_client = qmd_client
    app.state.http_client = http_client
    app.state.download_manager = download_manager
    app.state.secrets = secrets_store
    app.state.broker = broker_service
    app.state.broker_store = broker_store
    app.state.github_identities = github_identities_store
    app.state.github_app_installations = github_app_installations
    app.state.relationships = relationship_mgr
    app.state.channels = channel_store
    # live-change notifiers: stores publish after committed writes so web/CLI/agent
    # writes all emit the same OS events.
    from tinyagentos.live_changes import publish_live_change

    def _make_notifier(default_kind, *, default_include_admins=False):
        async def _notify(*, kind=default_kind, user_ids=None, include_admins=default_include_admins, payload=None):
            await publish_live_change(app.state, kind=kind, user_ids=user_ids, include_admins=include_admins, payload=payload)
        return _notify

    if hasattr(secrets_store, "set_change_notifier"):
        secrets_store.set_change_notifier(_make_notifier("secrets.changed", default_include_admins=True))
    if hasattr(channel_store, "set_change_notifier"):
        channel_store.set_change_notifier(_make_notifier("channels.changed", default_include_admins=True))
    if hasattr(desktop_settings, "set_change_notifier"):
        desktop_settings.set_change_notifier(_make_notifier("settings.changed", default_include_admins=True))
    # skills/agent_browsers are assigned to app.state later; wire their notifiers
    # after assignment below as well.
    app.state.fallback = fallback
    app.state.scheduler = scheduler
    app.state.registry = registry
    app.state.store_signing_pubkey = None  # set by lifespan
    app.state.hardware_profile = hardware_profile
    app.state.cluster_manager = cluster_manager
    app.state.task_router = task_router
    app.state.capabilities = cap_checker
    app.state.training = training_manager
    app.state.conversion = conversion_manager
    app.state.agent_messages = agent_messages
    app.state.shared_folders = shared_folders
    app.state.streaming_sessions = streaming_sessions
    app.state.expert_agents = expert_agents
    app.state.app_orchestrator = app_orchestrator
    app.state.computer_use = computer_use
    app.state.auth = auth_manager
    app.state.webhook_notifier = webhook_notifier
    app.state.llm_proxy = llm_proxy
    app.state.channel_hub_router = channel_hub_router
    app.state.adapter_manager = adapter_manager
    app.state.channel_hub_connectors = {}
    app.state.deploy_tasks = {}
    from tinyagentos.routes.agents import IdempotencyCache
    app.state.idempotency_cache = IdempotencyCache()
    app.state.chat_messages = chat_messages
    app.state.chat_channels = chat_channels
    app.state.session_turns = session_turns
    app.state.turn_ingest = turn_ingest
    app.state.project_store = project_store
    app.state.dispatcher_store = dispatcher_store
    app.state.project_invites = project_invite_store
    app.state.board_audit = board_audit_store
    app.state.receipt_store = receipt_store
    app.state.task_strikes = strike_store
    app.state.project_task_store = project_task_store
    app.state.project_element_store = project_element_store
    app.state.routine_store = routine_store
    app.state.project_event_broker = project_event_broker
    app.state.desktop_command_broker = desktop_command_broker
    # Screencast cast tokens (in memory: a restart revokes every cast).
    from tinyagentos.cast_tokens import CastTokenStore, install_access_log_redaction
    app.state.cast_tokens = CastTokenStore()
    install_access_log_redaction()
    app.state.project_canvas_store = project_canvas_store
    app.state.doc_review_store = doc_review_store
    app.state.project_notes_store = project_notes_store
    app.state.project_lists_store = project_lists_store
    app.state.project_list_entries_store = project_list_entries_store
    app.state.decision_store = decision_store
    app.state.execution_policies = execution_policy_store
    app.state.shared_docs_store = shared_docs_store
    app.state.todo_store = todo_store
    app.state.coding_session_store = coding_session_store
    app.state.coding_live_store = coding_live_store
    app.state.container_request_store = container_request_store
    from tinyagentos.containers.provisioning_policy import PolicyConfig, ProvisioningPolicy
    app.state.provisioning_policy = ProvisioningPolicy(
        PolicyConfig.from_app_config(config)
    )
    app.state.beads_bridge = None
    app.state.canvas_snapshotter = None
    projects_root.mkdir(parents=True, exist_ok=True)
    app.state.projects_root = projects_root
    app.state.chat_hub = chat_hub
    # wants_reply and typing are initialised by the lifespan — do not create
    # duplicate instances here that would shadow the lifespan-created ones.
    app.state.wants_reply = None
    app.state.typing = None
    app.state.canvas_store = canvas_store
    app.state.desktop_settings = desktop_settings
    if hasattr(desktop_settings, "set_change_notifier"):
        from tinyagentos.live_changes import publish_live_change
        async def _desktop_notify(*, kind="settings.changed", user_ids=None, include_admins=True, payload=None):
            await publish_live_change(app.state, kind=kind, user_ids=user_ids, include_admins=include_admins, payload=payload)
        desktop_settings.set_change_notifier(_desktop_notify)
    # taOS Agent action gate (spec section 3.1): pending/confirmed rows plus
    # the per-kind executors that run a confirmed action exactly once.
    app.state.taos_agent_actions = taos_agent_actions
    app.state.taos_agent_action_executors = {}
    # Which harness runs the system taOS Agent (opencode, or PicoClaw on a
    # taOSmobile handset). Decided now so the lock screen and the config
    # endpoint report it from the first request; a PicoClaw key left over
    # from before a switch back to opencode is revoked here.
    from tinyagentos.taos_agent_runtime import startup_framework_reconcile
    startup_framework_reconcile(app.state)
    device_stores.attach_to(app)
    app.state.device_pair_requests = device_pair_requests_store
    app.state.apns_sender = apns_sender
    app.state.unifiedpush_sender = unifiedpush_sender
    app.state.user_memory = user_memory
    app.state.user_personas = user_personas
    app.state.installed_apps = installed_apps
    app.state.feedback_store = feedback_store
    app.state.client_log_store = client_log_store
    app.state.userspace_apps = userspace_apps
    app.state.userspace_data = userspace_data
    app.state.office_docs = office_docs
    app.state.web_sites = web_sites
    app.state.song_store = song_store
    app.state.lora_store = lora_store
    app.state.design_docs = design_docs
    app.state.contacts_store = contacts_store
    app.state.peer_outbox = peer_outbox_store
    app.state.guest_outbox = guest_outbox
    app.state.coding_workspaces = coding_workspaces_store
    app.state.install_registry = install_registry_store
    app.state.app_containers = app_containers_store
    app.state.store_submissions = store_submissions
    app.state.skills = skills
    if hasattr(skills, "set_change_notifier"):
        from tinyagentos.live_changes import publish_live_change
        async def _skills_notify(*, kind="agents.skills.changed", user_ids=None, include_admins=True, payload=None):
            await publish_live_change(app.state, kind=kind, user_ids=user_ids, include_admins=include_admins, payload=payload)
        skills.set_change_notifier(_skills_notify)
    app.state.themes = themes
    app.state.knowledge_store = knowledge_store
    app.state.ingest_pipeline = knowledge_ingest
    app.state.knowledge_monitor = knowledge_monitor
    app.state.mcp_store = mcp_store
    app.state.mcp_marketplace = mcp_marketplace
    # mcp_supervisor, orchestrator, trace_registry, bridge_sessions,
    # copilot_ticket_store, copilot_hub, and vapid_keypair are all created by
    # the lifespan.  Setting None here ensures attribute-existence checks in
    # routes work correctly during any brief pre-startup window, and that the
    # lifespan-created instances are never shadowed by stale eager objects.
    app.state.mcp_supervisor = None
    app.state.orchestrator = None
    app.state.latest_framework_versions = {}
    import platform as _platform
    app.state.host_arch = _platform.machine()
    app.state.trace_registry = None
    app.state.otel_emitter = None
    app.state.span_store_registry = None
    app.state.bridge_sessions = None
    app.state.copilot_ticket_store = None
    app.state.copilot_hub = None
    app.state.vapid_keypair = None
    # agent_registry (AgentRegistryStore) and its keypair are created by the
    # lifespan; None here ensures attribute-existence checks work during the
    # pre-startup window. In-app taosmd registration uses the separate
    # taosmd_agent_registry key so the two stores do not shadow each other.
    app.state.agent_registry = agent_registry_store
    app.state.agent_view = agent_view_store
    app.state.taosmd_agent_registry = taosmd_agent_registry
    app.state.agent_registry_keypair = agent_registry_keypair
    app.state.agent_model_keys = agent_model_key_store
    app.state.auth_requests = auth_requests_store
    app.state.password_reset = password_reset_store
    app.state.agent_scope_requests = agent_scope_requests_store
    app.state.agent_grants = agent_grants_store
    app.state.x_watch_store = x_watch_store
    app.state.app_grants = app_grants_store
    app.state.license_acceptances = license_acceptances_store
    app.state.gpu_placement_store = gpu_placement_store
    app.state.gpu_queue_store = gpu_queue_store
    app.state.cluster_pairing = cluster_pairing_store
    from tinyagentos.cluster.worker_link import install_registry
    app.state.worker_links = install_registry(config.server)
    app.state.ble_pairing = ble_pairing_manager
    app.state.capability_map = capability_map_store
    app.state.council_roles = council_role_registry
    app.state.council_members = council_member_store

    # Detect and set container runtime (eager, so tests work without lifespan)
    try:
        from tinyagentos.containers.backend import configure_container_runtime
        configure_container_runtime(config)
    except Exception:
        logger.exception("container backend auto-init failed")

    # Mount static files
    static_dir = PROJECT_DIR / "static"
    if static_dir.exists():
        app.mount("/static", _CacheAwareStaticFiles(directory=str(static_dir)), name="static")

    # Mount workspace for serving generated images and other workspace files
    # NOTE: The StaticFiles mount is replaced by a custom route below that adds
    # per-user authorization for paths under /data/workspace/users/<uid>/.
    workspace_dir = data_dir / "workspace"
    workspace_dir.mkdir(parents=True, exist_ok=True)

    # Desktop SPA assets are served by the desktop route handler (routes/desktop.py)

    # Register all routers (extracted to routes/register_all_routers)
    from tinyagentos.routes import register_all_routers
    # Device TLS cert: generate on first boot, persist under data dir (0600).
    # The fingerprint is served to pairing devices so they can pin it.
    try:
        from tinyagentos.device_tls import load_or_create_device_tls_cert
        _cert_path, _key_path, _tls_fp = load_or_create_device_tls_cert(data_dir)
        app.state.device_tls_cert_path = _cert_path
        app.state.device_tls_key_path = _key_path
        app.state.device_tls_fingerprint = _tls_fp
    except Exception:
        logger.exception("device TLS cert could not be created")

    register_all_routers(app)

    # Declared per-agent permissions (tsk-yfoaf3, #133): recorded, not enforced.
    # Mounted separately because routes/__init__.py is at its size baseline.
    from fastapi import Depends as _declared_perms_dep
    from tinyagentos.middleware.csrf import verify_csrf as _declared_perms_csrf
    from tinyagentos.routes import agent_permissions as _declared_perms_router
    app.include_router(
        _declared_perms_router.router, dependencies=[_declared_perms_dep(_declared_perms_csrf)]
    )

    # Agent base image prefetch status endpoint
    register_prefetch_endpoint(app)

    # Workspace file serving with per-user authorization
    # This route replaces the bare StaticFiles mount to enforce ownership checks
    # for user-scoped paths while keeping legacy shared paths session-gated only.
    @app.get("/data/workspace/{path:path}")
    async def serve_workspace_file(request: Request, path: str):
        """Serve files from the workspace directory with per-user authorization.

        Path structure:
        - /data/workspace/users/<uid>/images/generated/<file> -> requires ownership or admin
        - /data/workspace/users/<uid>/music/generated/<file> -> requires ownership or admin
        - /data/workspace/images/generated/<file> (legacy) -> session gate only
        - /data/workspace/music/generated/<file> (legacy) -> session gate only
        - Other paths under /data/workspace/ -> session gate only (existing behavior)
        """
        # Resolve the requested path relative to workspace_dir
        workspace_root = workspace_dir.resolve()
        try:
            requested_path = (workspace_dir / path).resolve()
            # Path traversal protection: the resolved path must stay inside
            # the workspace. ``relative_to`` raises ValueError otherwise.
            rel_parts = requested_path.relative_to(workspace_root).parts
        except (ValueError, OSError):
            raise HTTPException(status_code=404, detail="Not found")

        # Owner decision comes from the RESOLVED path, never the raw one.
        # Starlette percent-decodes the path parameter, so a raw-path check is
        # bypassed by dot segments: ``%2e/users/<uid>/...`` or
        # ``images/%2e%2e/users/<uid>/...`` resolve into users/<uid>/ while
        # their first raw segment is not ``users`` (tsk-shj7wq).
        if len(rel_parts) >= 2 and rel_parts[0] == "users":
            # This is a user-scoped path, require ownership or admin
            target_user_id = rel_parts[1]
            user = current_user(request)
            require_owner_or_admin(user, target_user_id)

        # For legacy paths (non-user-scoped), the session gate from AuthMiddleware
        # already ensures the request is authenticated (401 if not)

        if not requested_path.exists() or not requested_path.is_file():
            raise HTTPException(status_code=404, detail="Not found")

        return FileResponse(requested_path)

    return app


def _recover_password_cli(argv) -> int:
    """``taos recover-password`` -- offline reset of a local account password.

    For when the admin is locked out of the web login. Runs directly against
    the auth store (no server, no token) using the same data directory the
    controller uses, then revokes that account's sessions. Restart the
    controller afterwards so open sessions re-authenticate.
    """
    import argparse
    import getpass
    import os
    import sys

    from tinyagentos.auth import AuthManager

    parser = argparse.ArgumentParser(
        prog="taos recover-password",
        description="Reset a local taOS account password (offline recovery).",
    )
    parser.add_argument(
        "--username", help="Username to reset (default: the only user, single-user mode)."
    )
    parser.add_argument(
        "--password", help="New password (min 8 chars). Omit to be prompted without echo."
    )
    parser.add_argument(
        "--data-dir", help="Data directory (default: TAOS_DATA_DIR env, else <project>/data)."
    )
    ns = parser.parse_args(argv)

    override = ns.data_dir or os.environ.get("TAOS_DATA_DIR")
    data_dir = resolve_data_dir(Path(override) if override else None)

    new_password = ns.password
    if not new_password:
        new_password = getpass.getpass("New password: ")
        if new_password != getpass.getpass("Confirm password: "):
            print("passwords do not match", file=sys.stderr)
            return 1
    if len(new_password) < 8:
        print("password must be at least 8 characters", file=sys.stderr)
        return 1

    try:
        who = AuthManager(data_dir).recover_password(new_password, username=ns.username)
    except ValueError as exc:
        print(f"recovery failed: {exc}", file=sys.stderr)
        return 1
    print(f"Password reset for '{who}' in {data_dir}.")
    print("Restart the taOS controller so open sessions re-authenticate.")
    return 0


def main():
    import sys
    # `taos rollback [ref]` -- undo the last update (restore branch + version) and
    # restart. Delegates to the pure-shell recovery script so it behaves the same
    # whether the app is healthy or a bad update left it broken.
    if len(sys.argv) > 1 and sys.argv[1] == "rollback":
        import subprocess
        script = PROJECT_DIR / "scripts" / "rollback.sh"
        raise SystemExit(subprocess.call(["bash", str(script), *sys.argv[2:]]))

    # `taos recover-password [--username U] [--password P]` -- offline recovery
    # of a local account when the admin is locked out of the web login. Resets
    # the auth store directly (no running server needed).
    if len(sys.argv) > 1 and sys.argv[1] == "recover-password":
        raise SystemExit(_recover_password_cli(sys.argv[2:]))

    # `taos reset --onboarding` -- offline re-arm of first-run onboarding.
    if len(sys.argv) > 1 and sys.argv[1] == "reset":
        from tinyagentos.reset_cli import reset_cli
        raise SystemExit(reset_cli(sys.argv[2:]))

    # `taos desktop enable|disable|run|status` -- manage local desktop session.
    if len(sys.argv) > 1 and sys.argv[1] == "desktop":
        from tinyagentos.desktop_cli import desktop_cli
        raise SystemExit(desktop_cli(sys.argv[2:]))

    import uvicorn
    config = load_config(PROJECT_DIR / "data" / "config.yaml")
    app = create_app()
    uvicorn.run(
        app,
        host=config.server.get("host", "0.0.0.0"),
        port=config.server.get("port", 6969),
        backlog=128,
        server_header=False,
    )


def gui():
    """Launch the TinyAgentOS web UI in a browser window."""
    import subprocess
    import sys
    import webbrowser

    spa_index = PROJECT_DIR / "static" / "desktop" / "index.html"
    if not spa_index.exists():
        print(
            "Desktop shell not built -- the SPA bundle is missing. "
            "Run: cd desktop && npm run build",
            file=sys.stderr,
        )
        raise SystemExit(503)

    port = 6969
    url = f"http://localhost:{port}"
    # Try Chromium in app mode first (cleanest look), fall back to default browser
    for browser in ["chromium-browser", "chromium", "google-chrome"]:
        try:
            subprocess.Popen([browser, f"--app={url}"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return
        except FileNotFoundError:
            continue
    # Fallback: open in default browser
    webbrowser.open(url)
