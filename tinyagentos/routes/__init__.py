def register_all_routers(app):
    """Register all application routers on the FastAPI app.

    Imports are kept function-local (mirroring the original inline block in
    create_app) to preserve lazy import behaviour and avoid circular imports
    at package import time.
    """
    from fastapi import Depends

    from tinyagentos.middleware.csrf import verify_csrf

    _csrf = [Depends(verify_csrf)]

    # Re-export-only router names: the deleted-symbols gate reads every
    # ImportFrom alias in this file as a public symbol of the package, and
    # dev carried them function-local the same way. Registration stays on
    # _mount below; these imports exist so `from tinyagentos.routes import
    # <name>` keeps working (noqa: F401 marks them re-export-only).
    from tinyagentos.routes.auth import router as auth_router  # noqa: F401
    from tinyagentos.routes.system import router as system_router  # noqa: F401
    from tinyagentos.routes.drain import router as drain_router  # noqa: F401
    from tinyagentos.routes.offline_model import router as offline_model_router  # noqa: F401
    from tinyagentos.routes.other_systems import router as other_systems_router  # noqa: F401
    from tinyagentos.routes.hardware_wifi import router as hardware_wifi_router  # noqa: F401
    from tinyagentos.routes.hardware_bluetooth import router as hardware_bluetooth_router  # noqa: F401
    from tinyagentos.routes.dashboard import router as dashboard_router  # noqa: F401
    from tinyagentos.routes.memory_store import router as memory_store_router  # noqa: F401
    from tinyagentos.routes.agent_registry import router as agent_registry_router  # noqa: F401
    from tinyagentos.routes.agent_auth_requests import router as agent_auth_requests_router  # noqa: F401
    from tinyagentos.routes.delegation import router as delegation_router  # noqa: F401
    from tinyagentos.routes.project_invites import router as project_invites_router  # noqa: F401
    from tinyagentos.routes.agents import router as agents_router  # noqa: F401
    from tinyagentos.routes.agent_terminals import router as agent_terminals_router  # noqa: F401
    from tinyagentos.routes.agent_versions import router as agent_versions_router  # noqa: F401
    from tinyagentos.routes.librarian import router as librarian_router  # noqa: F401
    from tinyagentos.routes.memory import router as memory_router  # noqa: F401
    from tinyagentos.routes.user_memory import router as user_memory_router  # noqa: F401
    from tinyagentos.routes.user_personas import router as user_personas_router  # noqa: F401
    from tinyagentos.routes.settings import router as settings_router  # noqa: F401
    from tinyagentos.routes.lock_settings import router as lock_settings_router  # noqa: F401
    from tinyagentos.routes.share import router as share_router  # noqa: F401
    from tinyagentos.routes.store import router as store_router  # noqa: F401
    from tinyagentos.routes import projects as projects_routes  # noqa: F401
    from tinyagentos.routes.dispatcher import router as dispatcher_router  # noqa: F401
    from tinyagentos.routes.community import router as community_router  # noqa: F401
    from tinyagentos.routes import routines as routines_routes  # noqa: F401
    from tinyagentos.routes.github_sync import router as github_sync_router  # noqa: F401
    from tinyagentos.routes.decisions import router as decisions_router  # noqa: F401
    from tinyagentos.routes.devices import router as devices_router  # noqa: F401
    from tinyagentos.routes.device_pair_requests import router as device_pair_requests_router  # noqa: F401
    from tinyagentos.routes.device_voice import router as device_voice_router  # noqa: F401
    from tinyagentos.routes.device_state import router as device_state_router  # noqa: F401
    from tinyagentos.routes.device_avatar import router as device_avatar_router  # noqa: F401
    from tinyagentos.routes.observatory import router as observatory_router  # noqa: F401
    from tinyagentos.routes.store_install import router as store_install_router  # noqa: F401
    from tinyagentos.routes.guides import router as guides_router  # noqa: F401
    from tinyagentos.routes.models import router as models_router  # noqa: F401
    from tinyagentos.routes.images import router as images_router  # noqa: F401
    from tinyagentos.routes.music import router as music_router  # noqa: F401
    from tinyagentos.routes.images_edit import router as images_edit_router  # noqa: F401
    from tinyagentos.routes.a2a_bus import router as a2a_bus_router  # noqa: F401
    from tinyagentos.routes.agent_chat_session import router as agent_chat_session_router  # noqa: F401
    from tinyagentos.routes.a2a_gpu_lease import router as a2a_gpu_lease_router  # noqa: F401
    from tinyagentos.routes.gpu_bookings import router as gpu_bookings_router  # noqa: F401
    from tinyagentos.routes.scheduler import router as scheduler_router  # noqa: F401
    from tinyagentos.routes.benchmarks import router as benchmarks_router  # noqa: F401
    from tinyagentos.routes.torrent import router as torrent_router  # noqa: F401
    from tinyagentos.routes.video import router as video_router  # noqa: F401
    from tinyagentos.routes.notifications import router as notifications_router  # noqa: F401
    from tinyagentos.routes.relationships import router as relationships_router  # noqa: F401
    from tinyagentos.routes.secrets import router as secrets_router  # noqa: F401
    from tinyagentos.routes.broker import router as broker_router  # noqa: F401
    from tinyagentos.routes.mail import router as mail_router  # noqa: F401
    from tinyagentos.routes.desktop_browser import router as desktop_browser_router  # noqa: F401
    from tinyagentos.routes.channels import router as channels_router  # noqa: F401
    from tinyagentos.routes.tasks import router as tasks_router  # noqa: F401
    from tinyagentos.routes.import_data import router as import_router  # noqa: F401
    from tinyagentos.routes.cluster import router as cluster_router  # noqa: F401
    from tinyagentos.routes.cluster_migrate import router as cluster_migrate_router  # noqa: F401
    from tinyagentos.routes.cluster_capability import router as cluster_capability_router  # noqa: F401
    from tinyagentos.routes.cluster_map import router as cluster_map_router  # noqa: F401
    from tinyagentos.routes.cluster_resources import router as cluster_resources_router  # noqa: F401
    from tinyagentos.routes.cluster_ble import router as cluster_ble_router  # noqa: F401
    from tinyagentos.routes.orb import router as orb_router  # noqa: F401
    from tinyagentos.routes.training import router as training_router  # noqa: F401
    from tinyagentos.routes.conversion import router as conversion_router  # noqa: F401
    from tinyagentos.routes.workspace import router as workspace_router  # noqa: F401
    from tinyagentos.routes.user_workspace import router as user_workspace_router  # noqa: F401
    from tinyagentos.routes.agent_workspace import router as agent_workspace_router  # noqa: F401
    from tinyagentos.routes.photos_location import router as photos_location_router  # noqa: F401
    from tinyagentos.routes.agent_desktop import router as agent_desktop_router  # noqa: F401
    from tinyagentos.routes.project_files import router as project_files_router  # noqa: F401
    from tinyagentos.routes.project_canvas import router as project_canvas_router  # noqa: F401
    from tinyagentos.routes.project_doc_review import router as project_doc_review_router  # noqa: F401
    from tinyagentos.routes.project_notes import router as project_notes_router  # noqa: F401
    from tinyagentos.routes.project_lists import router as project_lists_router  # noqa: F401
    from tinyagentos.routes.desktop_control import router as desktop_control_router  # noqa: F401
    from tinyagentos.routes.cast import router as cast_router  # noqa: F401
    from tinyagentos.routes.shared_folders import router as shared_folders_router  # noqa: F401
    from tinyagentos.routes.providers import router as providers_router  # noqa: F401
    from tinyagentos.routes.channel_hub import router as channel_hub_router_routes  # noqa: F401
    from tinyagentos.routes.search import router as search_router  # noqa: F401
    from tinyagentos.routes.streaming import router as streaming_router  # noqa: F401
    from tinyagentos.routes.templates import router as templates_router  # noqa: F401
    from tinyagentos.routes.chat import router as chat_router  # noqa: F401
    from tinyagentos.routes.chat_files import router as chat_files_router  # noqa: F401
    from tinyagentos.routes.chat_admin import router as chat_admin_router  # noqa: F401
    from tinyagentos.routes.chat_unified_bus_view import router as chat_unified_bus_view_router  # noqa: F401
    from tinyagentos.routes.canvas import router as canvas_router  # noqa: F401
    from tinyagentos.routes.desktop import router as desktop_router  # noqa: F401
    from tinyagentos.routes.games import router as games_router  # noqa: F401
    from tinyagentos.routes.game_assets import router as game_assets_router  # noqa: F401
    from tinyagentos.routes.terminal import router as terminal_router  # noqa: F401
    from tinyagentos.routes.skills import router as skills_router  # noqa: F401
    from tinyagentos.routes.skill_exec import router as skill_exec_router  # noqa: F401
    from tinyagentos.routes.activity import router as activity_router  # noqa: F401
    from tinyagentos.routes.model_activity import router as model_activity_router  # noqa: F401
    from tinyagentos.routes.frameworks import router as frameworks_router  # noqa: F401
    from tinyagentos.routes.knowledge import router as knowledge_router  # noqa: F401
    from tinyagentos.routes.agent_browsers import router as agent_browsers_router  # noqa: F401
    from tinyagentos.routes.browser_sessions import router as browser_sessions_router  # noqa: F401
    from tinyagentos.routes.reddit import router as reddit_router  # noqa: F401
    from tinyagentos.routes.github import router as github_router  # noqa: F401
    from tinyagentos.routes.github_oauth import router as github_oauth_router  # noqa: F401
    from tinyagentos.routes.youtube import router as youtube_router  # noqa: F401
    from tinyagentos.routes.x import router as x_router  # noqa: F401
    from tinyagentos.routes.browsing_history import router as browsing_history_router  # noqa: F401
    from tinyagentos.routes.knowledge_graph import router as kg_router  # noqa: F401
    from tinyagentos.routes.archive import router as archive_router  # noqa: F401
    from tinyagentos.routes.catalog import router as catalog_router  # noqa: F401
    from tinyagentos.routes.memory_management import router as memory_mgmt_router  # noqa: F401
    from tinyagentos.routes.jobs import router as jobs_router  # noqa: F401
    from tinyagentos.routes.mcp import router as mcp_router  # noqa: F401
    from tinyagentos.routes.mcp_marketplace import router as mcp_marketplace_router  # noqa: F401
    from tinyagentos.routes.trace import router as trace_router  # noqa: F401
    from tinyagentos.routes.openclaw import router as openclaw_router  # noqa: F401
    from tinyagentos.routes.disk_quota import router as disk_quota_router  # noqa: F401
    from tinyagentos.routes.cast_discovery import router as cast_discovery_router  # noqa: F401
    from tinyagentos.routes.recycle import router as recycle_router  # noqa: F401
    from tinyagentos.routes.service_proxy import router as service_proxy_router  # noqa: F401
    from tinyagentos.routes.apps import router as apps_router  # noqa: F401
    from tinyagentos.routes import admin_prompts as admin_prompts_routes  # noqa: F401
    from tinyagentos.routes import themes as themes_routes  # noqa: F401
    from tinyagentos.routes import framework as framework_routes  # noqa: F401
    from tinyagentos.routes.agent_debugger import router as agent_debugger_router  # noqa: F401
    from tinyagentos.routes.shortcuts import router as shortcuts_router  # noqa: F401
    from tinyagentos.routes.shortcut_proxy import router as shortcut_proxy_router  # noqa: F401
    from tinyagentos.routes.taos_agent import router as taos_agent_router  # noqa: F401
    from tinyagentos.routes.taos_agent_actions import router as taos_agent_actions_router  # noqa: F401
    from tinyagentos.routes.taosmd import router as taosmd_router  # noqa: F401
    from tinyagentos.routes.setup import router as setup_router  # noqa: F401
    from tinyagentos.routes.gh_webhook import router as gh_webhook_router  # noqa: F401
    from tinyagentos.routes.events import router as events_router  # noqa: F401
    from tinyagentos.routes.event_stream import router as event_stream_router  # noqa: F401
    from tinyagentos.routes.os_events import router as os_events_router  # noqa: F401
    from tinyagentos.routes.userspace_apps import router as userspace_apps_router  # noqa: F401
    from tinyagentos.routes.feedback import router as feedback_router  # noqa: F401
    from tinyagentos.routes.client_logs import router as client_logs_router  # noqa: F401
    from tinyagentos.routes.system_logs import router as system_logs_router  # noqa: F401
    from tinyagentos.routes.account_proxy import router as account_proxy_router  # noqa: F401
    from tinyagentos.routes.taosgo import router as taosgo_router  # noqa: F401
    from tinyagentos.routes.hub import router as hub_router  # noqa: F401
    from tinyagentos.routes.office import router as office_router  # noqa: F401
    from tinyagentos.routes.songs import router as songs_router  # noqa: F401
    from tinyagentos.routes.web import router as web_router  # noqa: F401
    from tinyagentos.routes.designs import router as designs_router  # noqa: F401
    from tinyagentos.routes.coding import router as coding_router  # noqa: F401
    from tinyagentos.routes.sharing import router as sharing_router  # noqa: F401
    from tinyagentos.routes.auth_broker import router as auth_broker_router  # noqa: F401
    from tinyagentos.routes.store_submissions import router as store_submissions_router  # noqa: F401
    from tinyagentos.routes.install_registry import router as install_registry_router  # noqa: F401
    from tinyagentos.routes.manifest import router as manifest_router  # noqa: F401
    from tinyagentos.routes.app_permissions import router as app_permissions_router  # noqa: F401
    from tinyagentos.routes.user_shares import router as user_shares_router  # noqa: F401
    from tinyagentos.routes.agent_model_api import router as agent_model_api_router  # noqa: F401
    from tinyagentos.routes.ollama_compat import router as ollama_compat_router  # noqa: F401
    from tinyagentos.routes.agent_model_keys import router as agent_model_keys_router  # noqa: F401
    from tinyagentos.routes.agent_images import router as agent_images_router  # noqa: F401
    from tinyagentos.routes.container_requests import router as container_requests_router  # noqa: F401
    from tinyagentos.routes.notes import router as notes_router  # noqa: F401
    from tinyagentos.routes.todo import router as todo_router  # noqa: F401
    from tinyagentos.routes.coding_sessions import router as coding_sessions_router  # noqa: F401
    from tinyagentos.routes.receipts import router as receipts_router  # noqa: F401
    from tinyagentos.routes.library import router as library_router  # noqa: F401
    from tinyagentos.routes.lora_studio import router as lora_studio_router  # noqa: F401
    from tinyagentos.routes import wallhaven as wallhaven_routes  # noqa: F401
    from tinyagentos.routes.council import router as council_router  # noqa: F401

    import importlib

    def _mount(app, module_name, csrf=None, optional=False):
        """Import one router module lazily and mount it (file-size ratchet)."""
        try:
            module = importlib.import_module(module_name)
        except ImportError:
            if optional:
                return
            raise
        app.include_router(module.router, dependencies=csrf)

    _mount(app, 'tinyagentos.routes.auth', _csrf)
    _mount(app, 'tinyagentos.routes.system', _csrf)
    _mount(app, 'tinyagentos.routes.offline_model', _csrf)
    _mount(app, 'tinyagentos.routes.other_systems', _csrf)
    _mount(app, 'tinyagentos.routes.hardware_wifi', _csrf)
    _mount(app, 'tinyagentos.routes.hardware_bluetooth', _csrf)
    _mount(app, 'tinyagentos.routes.dashboard', _csrf)
    _mount(app, 'tinyagentos.routes.memory_store', _csrf)

    # Before /api/agents/{name}, so an agent named "view" cannot swallow it.
    _mount(app, 'tinyagentos.routes.agent_view', _csrf)
    # Agent registry must be registered before the generic /api/agents/{name}
    # route so that /api/agents/registry/* paths resolve correctly.
    _mount(app, 'tinyagentos.routes.agent_registry_transfer', _csrf)
    _mount(app, 'tinyagentos.routes.agent_registry', _csrf)

    # Consent loop - registered before /api/agents/{name} so that
    # /api/agents/auth-requests/* paths are not captured as an agent name.
    _mount(app, 'tinyagentos.routes.agent_auth_requests', _csrf)

    # Gated delegation (#161) - registered before /api/agents/{name} so that
    # /api/agents/{from_agent}/delegate is unambiguous even though it shares
    # the {name} path segment (path length differs so this isn't strictly
    # required, but it keeps every /api/agents/... override grouped here).
    _mount(app, 'tinyagentos.routes.delegation', _csrf)

    # project_invites is registered before the agents router because it owns the
    # literal /api/agents/invites routes, which must win over the agents router's
    # /api/agents/{name} dynamic route (otherwise GET/DELETE resolve to "agent
    # not found"). Its own routes are all literal, so this reorder cannot shadow
    # any dynamic route in the projects/agents routers.
    _mount(app, 'tinyagentos.routes.project_invites', _csrf)
    _mount(app, 'tinyagentos.routes.agents', _csrf)

    # Persistent terminal lifecycle (#617): /api/agents/{name}/terminals...
    _mount(app, 'tinyagentos.routes.agent_terminals', _csrf)
    _mount(app, 'tinyagentos.routes.agent_versions', _csrf)
    _mount(app, 'tinyagentos.routes.librarian', _csrf)
    _mount(app, 'tinyagentos.routes.memory', _csrf)
    _mount(app, 'tinyagentos.routes.user_memory', _csrf)
    _mount(app, 'tinyagentos.routes.user_personas', _csrf)
    _mount(app, 'tinyagentos.routes.settings', _csrf)

    # Settings -> Lock screen. NOT on the settings router: that one is admin-
    # only, and every signed-in user owns their own unlock method.
    _mount(app, 'tinyagentos.routes.lock_settings', _csrf)
    _mount(app, 'tinyagentos.routes.share', _csrf)
    _mount(app, 'tinyagentos.routes.store', _csrf)
    _mount(app, 'tinyagentos.routes.projects', _csrf)
    _mount(app, 'tinyagentos.routes.dispatcher', _csrf)
    _mount(app, 'tinyagentos.routes.community', _csrf)
    _mount(app, 'tinyagentos.routes.routines', _csrf)
    _mount(app, 'tinyagentos.routes.github_sync', _csrf)
    _mount(app, 'tinyagentos.routes.decisions', _csrf)
    _mount(app, 'tinyagentos.routes.devices', _csrf)

    # Device-bearer routers (pair, voice, state, avatar), CSRF-exempt.
    from tinyagentos.routes.device_group import include_device_routers
    include_device_routers(app)

    _mount(app, 'tinyagentos.routes.observatory', _csrf)
    _mount(app, 'tinyagentos.routes.store_install', _csrf)
    _mount(app, 'tinyagentos.routes.guides', _csrf)
    _mount(app, 'tinyagentos.routes.models', _csrf)
    _mount(app, 'tinyagentos.routes.images', _csrf)
    _mount(app, 'tinyagentos.routes.music', _csrf)
    _mount(app, 'tinyagentos.routes.images_edit', _csrf)
    _mount(app, 'tinyagentos.routes.a2a_bus', _csrf)
    _mount(app, 'tinyagentos.routes.agent_chat_session', _csrf)
    _mount(app, 'tinyagentos.routes.a2a_gpu_lease', _csrf)

    _mount(app, "tinyagentos.routes.gpu_bookings", _csrf)
    _mount(app, 'tinyagentos.routes.scheduler', _csrf)

    _mount(app, 'tinyagentos.routes.benchmarks', _csrf)

    _mount(app, 'tinyagentos.routes.torrent', _csrf)

    _mount(app, 'tinyagentos.routes.video', _csrf)

    _mount(app, 'tinyagentos.routes.notifications', _csrf)

    # Device-link wire routes are bearer + Ed25519 signed (no cookies, CSRF-exempt);
    # Settings management routes stay behind session auth + CSRF.
    from tinyagentos.routes.device_link import (
        settings_router as device_link_settings_router,
    )
    from tinyagentos.routes.device_link import (
        wire_router as device_link_wire_router,
    )
    app.include_router(device_link_wire_router)
    app.include_router(device_link_settings_router, dependencies=_csrf)

    # Cluster SSO issue (tsk-fmz7xa): a paired node vouches for a linked local
    # account. Bearer + Ed25519 envelope auth (verified in-handler via
    # device_link.verify_inbound), so no CSRF dependency; the path is in the
    # auth middleware's exempt tuple.
    from tinyagentos.routes.cluster_sso import router as cluster_sso_router
    app.include_router(cluster_sso_router)
    # Device-approval routes (Jay 2026-12-09 ruling, PR #4787) are owner-session
    # + CSRF, so they mount WITH the _csrf dependency (the issue route above is
    # bearer-authenticated and CSRF-exempt).
    from tinyagentos.routes.cluster_sso import approvals_router as cluster_sso_approvals_router
    app.include_router(cluster_sso_approvals_router, dependencies=_csrf)

    _mount(app, 'tinyagentos.routes.relationships', _csrf)

    _mount(app, 'tinyagentos.routes.secrets', _csrf)

    _mount(app, 'tinyagentos.routes.broker', _csrf)

    _mount(app, 'tinyagentos.routes.mail', _csrf)

    _mount(app, 'tinyagentos.routes.desktop_browser', _csrf)

    _mount(app, 'tinyagentos.routes.channels', _csrf)

    _mount(app, 'tinyagentos.routes.tasks', _csrf)

    _mount(app, 'tinyagentos.routes.import_data', _csrf)

    # cluster + drain + lock_feed routers wired together (tsk-iwcu2s rework).
    from tinyagentos.routes.cluster_group import include_cluster_routers
    include_cluster_routers(app, _csrf)

    _mount(app, 'tinyagentos.routes.cluster_migrate', _csrf)

    _mount(app, 'tinyagentos.routes.cluster_capability', _csrf)

    _mount(app, 'tinyagentos.routes.cluster_map', _csrf)

    _mount(app, 'tinyagentos.routes.cluster_resources', _csrf)

    _mount(app, 'tinyagentos.routes.cluster_ble', _csrf)

    _mount(app, 'tinyagentos.routes.orb', _csrf)

    _mount(app, 'tinyagentos.routes.training', _csrf)

    _mount(app, 'tinyagentos.routes.conversion', _csrf)

    _mount(app, 'tinyagentos.routes.workspace', _csrf)

    _mount(app, 'tinyagentos.routes.user_workspace', _csrf)

    _mount(app, 'tinyagentos.routes.agent_workspace', _csrf)

    # Built-in Photos location (~/Pictures of the controller user) plus the
    # /api/files/locations discovery endpoint the Files app lists from.
    _mount(app, 'tinyagentos.routes.photos_location', _csrf)

    _mount(app, 'tinyagentos.routes.agent_desktop', _csrf)

    _mount(app, 'tinyagentos.routes.project_files', _csrf)

    _mount(app, 'tinyagentos.routes.project_canvas', _csrf)

    _mount(app, 'tinyagentos.routes.project_doc_review', _csrf)

    _mount(app, 'tinyagentos.routes.project_notes', _csrf)

    _mount(app, 'tinyagentos.routes.project_lists', _csrf)

    _mount(app, 'tinyagentos.routes.desktop_control', _csrf)

    _mount(app, 'tinyagentos.routes.cast', _csrf)

    _mount(app, 'tinyagentos.routes.shared_folders', _csrf)

    _mount(app, 'tinyagentos.routes.providers', _csrf)

    _mount(app, 'tinyagentos.routes.channel_hub', _csrf)

    _mount(app, 'tinyagentos.routes.search', _csrf)

    _mount(app, 'tinyagentos.routes.streaming', _csrf)

    _mount(app, 'tinyagentos.routes.templates', _csrf)

    _mount(app, 'tinyagentos.routes.chat', _csrf)
    _mount(app, 'tinyagentos.routes.chat_files', _csrf)
    _mount(app, 'tinyagentos.routes.chat_admin', _csrf)

    _mount(app, 'tinyagentos.routes.chat_unified_bus_view', _csrf)

    _mount(app, 'tinyagentos.routes.canvas', _csrf)

    _mount(app, 'tinyagentos.routes.desktop', _csrf)

    _mount(app, 'tinyagentos.routes.games', _csrf)

    _mount(app, 'tinyagentos.routes.game_assets', _csrf)

    _mount(app, 'tinyagentos.routes.terminal', _csrf)

    for _name in ('skills', 'skill_exec', 'mcp_agent'):
        _mount(app, f'tinyagentos.routes.{_name}', _csrf)

    _mount(app, 'tinyagentos.routes.activity', _csrf)

    # Model Activity feed (#208): ring-buffer snapshot + SSE stream. Owned by
    # routes/model_activity.py; the buffer itself is app.state.model_activity.
    _mount(app, 'tinyagentos.routes.model_activity', _csrf)

    _mount(app, 'tinyagentos.routes.frameworks', _csrf)

    _mount(app, 'tinyagentos.routes.knowledge', _csrf)

    _mount(app, 'tinyagentos.routes.agent_browsers', _csrf)

    _mount(app, 'tinyagentos.routes.browser_sessions', _csrf)

    _mount(app, 'tinyagentos.routes.reddit', _csrf)

    _mount(app, 'tinyagentos.routes.github', _csrf)

    _mount(app, 'tinyagentos.routes.github_oauth', _csrf)

    _mount(app, 'tinyagentos.routes.youtube', _csrf)

    _mount(app, 'tinyagentos.routes.x', _csrf)

    _mount(app, 'tinyagentos.routes.browsing_history', _csrf)

    _mount(app, 'tinyagentos.routes.knowledge_graph', _csrf)

    _mount(app, 'tinyagentos.routes.archive', _csrf)

    _mount(app, 'tinyagentos.routes.catalog', _csrf)

    _mount(app, 'tinyagentos.routes.memory_management', _csrf)

    _mount(app, 'tinyagentos.routes.jobs', _csrf)

    _mount(app, 'tinyagentos.routes.mcp', _csrf)

    _mount(app, 'tinyagentos.routes.mcp_marketplace', _csrf)

    _mount(app, 'tinyagentos.routes.trace', _csrf)

    _mount(app, 'tinyagentos.routes.openclaw', _csrf)

    _mount(app, 'tinyagentos.routes.disk_quota', _csrf)

    _mount(app, 'tinyagentos.routes.cast_discovery', _csrf)

    _mount(app, 'tinyagentos.routes.recycle', _csrf)

    _mount(app, 'tinyagentos.routes.service_proxy', _csrf)

    _mount(app, 'tinyagentos.routes.apps', _csrf)

    _mount(app, 'tinyagentos.routes.admin_prompts', _csrf)

    _mount(app, 'tinyagentos.routes.themes', _csrf)

    _mount(app, 'tinyagentos.routes.framework', _csrf)

    # Lobby demo (internal only - not included in public builds)
    try:
        from tinyagentos.lobby.routes import router as lobby_router
        app.include_router(lobby_router, dependencies=_csrf)
    except ImportError:
        pass  # Lobby not present in public release

    _mount(app, 'tinyagentos.routes.agent_debugger', _csrf)

    _mount(app, 'tinyagentos.routes.shortcuts', _csrf)

    _mount(app, 'tinyagentos.routes.shortcut_proxy', _csrf)

    _mount(app, 'tinyagentos.routes.taos_agent', _csrf)
    _mount(app, 'tinyagentos.routes.taos_agent_actions', _csrf)

    _mount(app, 'tinyagentos.routes.taosmd', _csrf)

    _mount(app, 'tinyagentos.routes.setup', _csrf)

    _mount(app, 'tinyagentos.routes.gh_webhook', _csrf)

    _mount(app, 'tinyagentos.routes.events', _csrf)

    _mount(app, 'tinyagentos.routes.event_stream', _csrf)

    _mount(app, 'tinyagentos.routes.os_events', _csrf)

    # OTLP/HTTP+JSON receiver -- Phase 2 observability.
    # POST /v1/traces accepts ExportTraceServiceRequest JSON and writes spans
    # to the per-agent SpanStore (app.state.span_store_registry).
    from tinyagentos.otel.receiver import router as otel_receiver_router
    app.include_router(otel_receiver_router, dependencies=_csrf)

    _mount(app, 'tinyagentos.routes.userspace_apps', _csrf)

    _mount(app, 'tinyagentos.routes.feedback', _csrf)

    _mount(app, 'tinyagentos.routes.client_logs', _csrf)

    # Logs app backend (#1548 part 1): journald/file log sources + bug-report bundle.
    _mount(app, 'tinyagentos.routes.system_logs', _csrf)

    _mount(app, 'tinyagentos.routes.account_proxy', _csrf)

    _mount(app, 'tinyagentos.routes.taosgo', _csrf)

    # Local hub API (hub social slice 2): the node's own profile + object store.
    _mount(app, 'tinyagentos.routes.hub', _csrf)

    _mount(app, 'tinyagentos.routes.office', _csrf)
    _mount(app, 'tinyagentos.routes.songs', _csrf)
    _mount(app, 'tinyagentos.routes.web', _csrf)
    _mount(app, 'tinyagentos.routes.designs', _csrf)
    _mount(app, 'tinyagentos.routes.coding', _csrf)

    _mount(app, 'tinyagentos.routes.sharing', _csrf)

    _mount(app, 'tinyagentos.routes.auth_broker', _csrf)

    _mount(app, 'tinyagentos.routes.store_submissions', _csrf)
    _mount(app, 'tinyagentos.routes.install_registry', _csrf)

    _mount(app, 'tinyagentos.routes.manifest', _csrf)

    _mount(app, 'tinyagentos.routes.app_permissions', _csrf)

    _mount(app, 'tinyagentos.routes.user_shares', _csrf)

    _mount(app, 'tinyagentos.routes.agent_model_api', _csrf)

    _mount(app, 'tinyagentos.routes.ollama_compat', _csrf)

    # In-process LLM gateway (/api/llm/v1), the LiteLLM replacement. Always
    # mounted: since LiteLLM removal 2b-2a it is the only LLM path, and
    # TAOS_LLM_GATEWAY=0 is a logged no-op (see llm_gateway.enabled).
    from tinyagentos import llm_gateway
    llm_gateway.enabled()  # logs once if the old off switch is still set
    from tinyagentos.llm_gateway.router import mount as mount_llm_gateway
    mount_llm_gateway(app, dependencies=_csrf)

    _mount(app, 'tinyagentos.routes.agent_model_keys', _csrf)

    _mount(app, 'tinyagentos.routes.agent_images', _csrf)

    _mount(app, 'tinyagentos.routes.container_requests', _csrf)

    _mount(app, 'tinyagentos.routes.notes', _csrf)

    _mount(app, 'tinyagentos.routes.todo', _csrf)

    _mount(app, 'tinyagentos.routes.coding_sessions', _csrf)
    _mount(app, 'tinyagentos.routes.coding_collectors', _csrf)
    _mount(app, 'tinyagentos.routes.coding_agent_links', _csrf)
    _mount(app, 'tinyagentos.routes.coding_collector_requests', _csrf)
    _mount(app, 'tinyagentos.routes.coding_collector_workers', _csrf)
    _mount(app, 'tinyagentos.routes.device_coding_sessions', _csrf)
    _mount(app, 'tinyagentos.routes.coding_pages', _csrf)
    _mount(app, 'tinyagentos.routes.device_tasks', _csrf)
    _mount(app, 'tinyagentos.routes.device_activity', _csrf)
    _mount(app, 'tinyagentos.routes.device_alerts', _csrf)
    _mount(app, 'tinyagentos.routes.activity_agents', _csrf)
    _mount(app, 'tinyagentos.routes.device_rights', _csrf)
    _mount(app, 'tinyagentos.routes.receipts', _csrf)

    _mount(app, 'tinyagentos.routes.library', _csrf)

    _mount(app, 'tinyagentos.routes.lora_studio', _csrf)

    _mount(app, 'tinyagentos.routes.wallhaven', _csrf)

    from tinyagentos.routes.peer import router as peer_router
    app.include_router(peer_router)  # CSRF-exempt - bearer-only auth
    from tinyagentos.routes.peer import handshake_router as peer_handshake_router
    app.include_router(peer_handshake_router)  # CSRF-exempt: signature-authenticated, no cookie

    _mount(app, 'tinyagentos.routes.council', _csrf)
