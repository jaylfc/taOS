"""Framework manifest registry with update-metadata and validation."""
from __future__ import annotations

from tinyagentos.hardware import _snap_ram_to_canonical_gb
from tinyagentos.shortcuts.validation import validate_shortcuts

DEFAULT_FRAMEWORK = "hermes"


def recommended_framework(ram_mb: int, device_class: str | None = None) -> str:
    """Return the recommended agent framework for the given RAM and device class.

    Returns "picoclaw" for:
    - Hosts with <=8 GB RAM (after canonical snapping to the closest bucket,
      so a board reporting ~7.6 GiB counts as 8 GB), OR
    - Mobile device class (taOSmobile handsets), regardless of RAM.
    Otherwise returns the current default framework.
    """
    if device_class == "mobile":
        return "picoclaw"
    if _snap_ram_to_canonical_gb(ram_mb) <= 8:
        return "picoclaw"
    return DEFAULT_FRAMEWORK


class FrameworkManifestError(ValueError):
    """Raised when a framework manifest entry is invalid or incomplete."""


FRAMEWORKS: dict[str, dict] = {
    "openclaw": {
        "id": "openclaw",
        "name": "OpenClaw",
        "description": "Upstream OpenClaw, driven over ACP (no fork)",
        "verification_status": "beta",
        # Installed from npm (openclaw@latest) — see install.sh — and driven
        # over ACP (openclaw_acp_runtime), so there is no fork release to track.
        # The GitHub-asset version-check doesn't fit an npm-distributed package;
        # npm-based version tracking lands with #570. (Dropping release_source
        # makes auto_update.poll_frameworks skip the version probe for openclaw.)
        "install_script": "/usr/local/bin/taos-framework-update",
        "service_name": "openclaw",
        "slash_commands": [
            {"name": "help", "description": "List OpenClaw commands"},
            {"name": "clear", "description": "Clear conversation history"},
            {"name": "compact", "description": "Summarise and compact context"},
            {"name": "cost", "description": "Show token spend for this session"},
        ],
        "shortcuts": [
            {"kind": "container-terminal", "label": "Container shell",
             "icon": "terminal", "requires_capability": "agent.shell"},
            {"kind": "tui", "label": "OpenClaw TUI",
             "command": "openclaw tui",
             "icon": "tui", "requires_capability": "agent.terminal"},
            {"kind": "tui", "label": "OpenClaw doctor",
             "command": "openclaw doctor",
             "icon": "diagnostic", "requires_capability": "agent.terminal"},
            {"kind": "dashboard", "label": "Gateway dashboard",
             "port": 18789, "path": "/",
             "auth": {
                 "type": "bearer",
                 "token_source": {"kind": "container_file",
                                  "path": "/root/.openclaw/openclaw.json",
                                  "json_pointer": "/gateway/auth/token"},
             },
             "icon": "dashboard", "requires_capability": "agent.dashboard"},
        ],
    },
    "smolagents": {
        "id": "smolagents",
        "name": "SmolAgents",
        "description": "Lightweight code-first agent framework by Hugging Face — taOS SSE bridge verified in group chat",
        "verification_status": "beta",
        "slash_commands": [
            {"name": "help", "description": "Show SmolAgents help"},
        ],
        "shortcuts": [
            {"kind": "container-terminal", "label": "Container shell",
             "icon": "terminal", "requires_capability": "agent.shell"},
            {"kind": "tui", "label": "SmolAgents interactive",
             "command": "smolagent",
             "icon": "tui", "requires_capability": "agent.terminal"},
        ],
    },
    "generic": {
        "id": "generic",
        "name": "Generic",
        "description": "Fallback adapter — echos messages; use as a starting point",
        "verification_status": "experimental",
        "slash_commands": [
            {"name": "help", "description": "Show Generic adapter help"},
        ],
    },
    "pocketflow": {
        "id": "pocketflow",
        "name": "PocketFlow",
        "description": "Graph-based flow execution with OpenAI-compatible backend — taOS SSE bridge verified in group chat",
        "verification_status": "beta",
        "slash_commands": [
            {"name": "help", "description": "Show PocketFlow help"},
        ],
        "shortcuts": [
            {"kind": "container-terminal", "label": "Container shell",
             "icon": "terminal", "requires_capability": "agent.shell"},
        ],
    },
    "langroid": {
        "id": "langroid",
        "name": "Langroid",
        "description": "Task-based multi-agent framework using Langroid ChatAgent — taOS SSE bridge verified in group chat",
        "verification_status": "beta",
        "slash_commands": [
            {"name": "help", "description": "Show Langroid help"},
        ],
        "shortcuts": [
            {"kind": "container-terminal", "label": "Container shell",
             "icon": "terminal", "requires_capability": "agent.shell"},
        ],
    },
    "openai-agents-sdk": {
        "id": "openai-agents-sdk",
        "name": "OpenAI Agents SDK",
        "description": "OpenAI Agents SDK with OpenAIChatCompletionsModel — taOS SSE bridge verified in group chat",
        "verification_status": "beta",
        "slash_commands": [
            {"name": "help", "description": "Show Agents SDK help"},
        ],
        "shortcuts": [
            {"kind": "container-terminal", "label": "Container shell",
             "icon": "terminal", "requires_capability": "agent.shell"},
        ],
    },
    "hermes": {
        "id": "hermes",
        "name": "Hermes",
        "description": "Hermes Agent Gateway (NousResearch) — taOS bridge to api_server on :8642",
        "verification_status": "beta",
        "slash_commands": [
            {"name": "help", "description": "List available commands"},
            {"name": "clear", "description": "Clear the session context"},
            {"name": "model", "description": "Show or change active model"},
        ],
        "shortcuts": [
            {"kind": "container-terminal", "label": "Container shell",
             "icon": "terminal", "requires_capability": "agent.shell"},
            {"kind": "tui", "label": "Hermes TUI",
             "command": "hermes --tui",
             "icon": "tui", "requires_capability": "agent.terminal"},
            {"kind": "tui", "label": "Hermes doctor",
             "command": "hermes doctor",
             "icon": "diagnostic", "requires_capability": "agent.terminal"},
        ],
    },
    "nanobot": {
        "id": "nanobot",
        "name": "nanobot",
        "description": "Lightweight personal AI agent (HKUDS/nanobot) -- taOS bridge to /v1/chat/completions on :8900",
        "verification_status": "experimental",
        "slash_commands": [
            {"name": "help", "description": "List available commands"},
            {"name": "clear", "description": "Clear the session context"},
        ],
        "shortcuts": [
            {"kind": "container-terminal", "label": "Container shell",
             "icon": "terminal", "requires_capability": "agent.shell"},
        ],
    },
    "opencrabs": {
        "id": "opencrabs",
        "name": "OpenCrabs",
        "description": "Autonomous single-binary Rust agent inspired by OpenClaw, driven non-interactively via `opencrabs run` (adolfousier/opencrabs)",
        "verification_status": "beta",
        # Distributed as a per-arch GitHub release binary and self-updates via
        # `opencrabs evolve`, so there is no taos-framework-update release probe
        # to track here (mirrors openclaw omitting release_source).
        "service_name": "opencrabs",
        "slash_commands": [
            {"name": "help", "description": "List OpenCrabs commands"},
        ],
        "shortcuts": [
            {"kind": "container-terminal", "label": "Container shell",
             "icon": "terminal", "requires_capability": "agent.shell"},
            {"kind": "tui", "label": "OpenCrabs TUI",
             "command": "opencrabs chat",
             "icon": "tui", "requires_capability": "agent.terminal"},
            {"kind": "tui", "label": "OpenCrabs doctor",
             "command": "opencrabs doctor",
             "icon": "diagnostic", "requires_capability": "agent.terminal"},
        ],
    },
    "agent-zero": {
        "id": "agent-zero",
        "name": "Agent Zero",
        "description": "Proxies messages to the Agent Zero HTTP API (agent0ai/agent-zero)",
        "verification_status": "experimental",
        "slash_commands": [
            {"name": "help", "description": "Show Agent Zero help"},
        ],
    },
    "ironclaw": {
        "id": "ironclaw",
        "name": "IronClaw",
        "description": "OpenClaw-inspired Rust agent focused on privacy and security (nearai/ironclaw)",
        "verification_status": "experimental",
        "slash_commands": [
            {"name": "help", "description": "Show IronClaw help"},
        ],
    },
    "microclaw": {
        "id": "microclaw",
        "name": "MicroClaw",
        "description": "Agentic AI assistant in Rust, inspired by NanoClaw (microclaw/microclaw)",
        "verification_status": "experimental",
        "slash_commands": [
            {"name": "help", "description": "Show MicroClaw help"},
        ],
    },
    "moltis": {
        "id": "moltis",
        "name": "Moltis",
        "description": "Secure persistent personal agent server in Rust (moltis-org/moltis)",
        "verification_status": "experimental",
        "slash_commands": [
            {"name": "help", "description": "Show Moltis help"},
        ],
    },
    "nanoclaw": {
        "id": "nanoclaw",
        "name": "NanoClaw",
        "description": "Lightweight container-based OpenClaw alternative on Anthropic Agents SDK (qwibitai/nanoclaw)",
        "verification_status": "experimental",
        "slash_commands": [
            {"name": "help", "description": "Show NanoClaw help"},
        ],
    },
    "nullclaw": {
        "id": "nullclaw",
        "name": "NullClaw",
        "description": "Fully autonomous AI assistant infrastructure in Zig (nullclaw/nullclaw)",
        "verification_status": "experimental",
        "slash_commands": [
            {"name": "help", "description": "Show NullClaw help"},
        ],
    },
    "picoclaw": {
        "id": "picoclaw",
        "name": "PicoClaw",
        "description": "Tiny, fast, and deployable anywhere — automate the mundane, unleash creativity (sipeed/picoclaw)",
        "verification_status": "experimental",
        "slash_commands": [
            {"name": "help", "description": "Show PicoClaw help"},
        ],
    },
    "claude_code": {
        "id": "claude_code",
        "name": "Claude Code",
        "description": "Claude Code CLI as the taOS Agent harness (anthropics/claude-code), signed in with a `claude setup-token` token stored in Secrets",
        "verification_status": "experimental",
        "slash_commands": [
            {"name": "help", "description": "Show Claude Code help"},
        ],
    },
    "kilo": {
        "id": "kilo",
        "name": "Kilo",
        "description": "Kilo CLI agent (kilo/kilo): a per-agent container running the Kilo CLI with its own Kilo account, or the taOS Agent harness signed in with a `kilo_api_key` secret stored in Secrets",
        "own_model_sign_in": True,  # no gateway key; may run on a worker
        "verification_status": "experimental",
        "slash_commands": [
            {"name": "help", "description": "Show Kilo help"},
        ],
        "shortcuts": [
            {"kind": "container-terminal", "label": "Container shell",
             "icon": "terminal", "requires_capability": "agent.shell"},
        ],
    },
    "grok-build": {
        "id": "grok-build",
        "name": "Grok Build",
        "description": "Grok Build CLI agent (the `grok` command): a per-agent container signed in with the person's own Grok / SuperGrok login (`grok login`) or an optional XAI_API_KEY secret, or the taOS Agent harness signed in with an `xai_api_key` secret stored in Secrets",
        "own_model_sign_in": True,  # no gateway key; may run on a worker
        "verification_status": "experimental",
        "slash_commands": [
            {"name": "help", "description": "Show Grok Build help"},
        ],
        "shortcuts": [
            {"kind": "container-terminal", "label": "Container shell",
             "icon": "terminal", "requires_capability": "agent.shell"},
        ],
    },
    "shibaclaw": {
        "id": "shibaclaw",
        "name": "ShibaClaw",
        "description": "Self-hosted AI agent with 5-layer prompt injection protection (RikyZ90/ShibaClaw)",
        "verification_status": "experimental",
        "slash_commands": [
            {"name": "help", "description": "Show ShibaClaw help"},
        ],
    },
    "zeroclaw": {
        "id": "zeroclaw",
        "name": "ZeroClaw",
        "description": "Fast, small, fully autonomous AI personal assistant in Rust (zeroclaw-labs/zeroclaw)",
        "verification_status": "experimental",
        "slash_commands": [
            {"name": "help", "description": "Show ZeroClaw help"},
        ],
    },
    "deer-flow": {
        "id": "deer-flow",
        "name": "DeerFlow",
        "description": "DeerFlow LangGraph SuperAgent (bytedance/deer-flow) -- taOS bridge to /api/runs/wait on :8001",
        "verification_status": "experimental",
        "slash_commands": [
            {"name": "help", "description": "Show DeerFlow help"},
        ],
        "shortcuts": [
            {"kind": "container-terminal", "label": "Container shell",
             "icon": "terminal", "requires_capability": "agent.shell"},
        ],
    },
    "thclaws": {
        "id": "thclaws",
        "name": "thClaws",
        "description": "thClaws agent framework (thClaws/thClaws) -- taOS bridge to /v1/chat/completions on :8443",
        "verification_status": "experimental",
        "slash_commands": [
            {"name": "help", "description": "List available commands"},
        ],
        "shortcuts": [
            {"kind": "container-terminal", "label": "Container shell",
             "icon": "terminal", "requires_capability": "agent.shell"},
        ],
    },
}

_REQUIRED_UPDATE_FIELDS = (
    "release_source",
    "release_asset_pattern",
    "install_script",
    "service_name",
)


def validate_framework_manifest(
    fw_id: str,
    entry: dict,
    *,
    require_update_fields: bool = False,
) -> None:
    """Validate a framework manifest entry.

    Raises FrameworkManifestError if required fields are absent.
    """
    for base_field in ("id", "name"):
        if base_field not in entry:
            raise FrameworkManifestError(
                f"Framework {fw_id!r}: missing required field {base_field!r}"
            )

    if require_update_fields:
        missing = [f for f in _REQUIRED_UPDATE_FIELDS if f not in entry]
        if missing:
            raise FrameworkManifestError(
                f"Framework {fw_id!r}: missing update fields: {missing}"
            )

    shortcuts = entry.get("shortcuts")
    if shortcuts is not None:
        try:
            validate_shortcuts(shortcuts)
        except ValueError as exc:
            raise FrameworkManifestError(f"framework '{fw_id}': {exc}") from exc
