"""Agent deployment — create container, install framework, start.

Snapshot model (Phase 2.A): the container rootfs holds everything.
workspace, memory, and home live inside the container image rather than
as host-side bind mounts. The only bind mount is the trace directory
so the host trace-API can read events without incus exec per request.

See ``docs/design/architecture-pivot-v2.md`` §3 and §10 for the full
rationale. The archive unit is the container snapshot; state travels
with the container, not with separately-moved host directories.

A container produced by this deployer can be snapshot-exported as a
single tarball for atomic archive and restore.
"""
from __future__ import annotations

import logging
import os
import re
import secrets
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from tinyagentos.secrets import SecretsStore

# Per-framework AGENTS.md path inside the agent's container. Frameworks read
# this file on every turn to pick up agent rules (per the taosmd contract —
# see issue #378). It is defined in ``agent_git`` because the versioned scope
# of the agent state repo derives from it; re-exported here under the name
# callers have always used.
from tinyagentos.agent_git import AGENTS_MD_PATHS
from tinyagentos.agent_image import (
    GENERIC_BASE_ALIAS,
    base_image_alias,
    is_image_present,
)
from tinyagentos.containers import (
    _resolve_container_project,
    add_proxy_device,
    create_container,
    destroy_container,
    exec_in_container,
    push_file,
)
from tinyagentos.kilo_agent.provision import provision_kilo_agent, split_kilo_secret
from tinyagentos.llm_proxy import EMBEDDING_ALIAS

logger = logging.getLogger(__name__)


def _is_unprivileged_userns(uid_map_path: str = "/proc/self/uid_map") -> bool:
    """True when this process runs in an unprivileged user namespace.

    In an unprivileged container (e.g. an unprivileged LXC) the root user is
    mapped to a non-zero host UID. The first line of ``/proc/self/uid_map`` is
    ``<ns_start> <host_start> <count>``; a privileged container or the host maps
    ``0 0 ...`` (root↦root), while an unprivileged one maps ``0 100000 ...``.
    Nested container creation can't remap a new container's rootfs in that case,
    so agent deploys fail with an "idmapped storage / change ownership" error.
    """
    try:
        with open(uid_map_path, encoding="ascii") as f:
            fields = f.readline().split()
    except OSError:
        return False  # no procfs (e.g. macOS) — not an unprivileged Linux userns
    return len(fields) == 3 and fields[1] != "0"


def _explain_container_failure(raw_error: object) -> str:
    """Turn a raw container-creation error into an actionable message.

    The kernel-level "Failed to handle idmapped storage / change ownership"
    error is opaque to users. When we see it — or we can confirm we're in an
    unprivileged user namespace — explain that taOS needs a privileged
    container and how to fix it (the common Proxmox case)."""
    text = str(raw_error).strip() if raw_error else "unknown error"
    idmap_failure = ("idmapped storage" in text.lower()
                     or "change ownership" in text.lower())
    if idmap_failure or _is_unprivileged_userns():
        return (
            "Container creation failed — taOS appears to be running in an "
            "unprivileged container, which cannot create the nested agent "
            "container (the kernel can't remap the new container's filesystem). "
            "Fix: run taOS in a privileged container with nesting enabled. On "
            "Proxmox, set the LXC to Privileged and enable Nesting (Options → "
            "Features: nesting=1, keyctl=1, fuse=1), then redeploy. "
            f"Underlying error: {text}"
        )
    return f"Container creation failed: {text}"


def _idmap_subid_range_ok(
    uid: int,
    *,
    subuid_path: str = "/etc/subuid",
    subgid_path: str = "/etc/subgid",
) -> bool:
    """True when /etc/subuid and /etc/subgid both grant root a range covering
    ``uid`` for ``raw.idmap "both <uid> 0"``.

    newuidmap refuses a mapping the subid files do not permit, which leaves
    the container stuck starting and the deploy reporting the opaque "Instance
    is not running". Parsing the files here lets us fail fast with a clear
    one-line fix instead of waiting ~34s for the timeout. Accepts the exact
    single-id line ``root:<uid>:1`` and any covering ``root:<start>:<count>``
    range. Malformed lines are ignored; missing file is not ok."""
    for path in (subuid_path, subgid_path):
        try:
            with open(path, encoding="ascii") as fh:
                if not _subid_file_covers(fh, uid):
                    return False
        except FileNotFoundError:
            return False
    return True


def _subid_file_covers(lines, uid: int) -> bool:
    """Return True when any ``root:<start>:<count>`` line covers ``uid``."""
    for line in lines:
        line = line.strip()
        if not line or not line.startswith("root:"):
            continue
        parts = line.split(":")
        if len(parts) != 3:
            continue
        try:
            start = int(parts[1])
            count = int(parts[2])
        except ValueError:
            continue
        if count < 1:
            continue
        if start <= uid < start + count:
            return True
    return False

def _secret_env_name(name: str) -> str:
    """Sanitize a secret name into a valid POSIX env identifier.

    Uppercase, replace any char outside [A-Z0-9_] with ``_``, and prefix an
    underscore when the result starts with a digit (env names can't start
    with one). A secret literally named ``OPENROUTER_API_KEY`` therefore maps
    to env ``OPENROUTER_API_KEY`` exactly, which is what external frameworks
    (e.g. Hermes) expect.
    """
    sanitized = re.sub(r"[^A-Z0-9_]", "_", name.upper())
    if sanitized and sanitized[0].isdigit():
        sanitized = "_" + sanitized
    return sanitized


_TAOSMD_BEGIN = "<!-- taosmd:rules-begin -->"
_TAOSMD_END = "<!-- taosmd:rules-end -->"

# An SSH-key secret name becomes a filename under ~/.ssh on deploy, so it must
# be a plain safe filename: no path separators, no "..", no traversal. Names
# that do not match are skipped rather than written outside ~/.ssh.
_SAFE_SSH_KEY_NAME = re.compile(r"^[A-Za-z0-9._-]+$")

# Auto-committer pushed into every agent container (deploy step 4c).
_COMMITTER_SCRIPT = Path(__file__).parent / "scripts" / "agent_committer.py"


def _splice_taosmd_block(existing: str, new_rules: str) -> str:
    """Insert or replace the taosmd-rules sentinel block in *existing*,
    preserving any user content outside the sentinels.

    Sentinels are HTML comments so they're invisible in rendered Markdown
    but trivial to find in raw text.  The pattern follows tools like
    pre-commit, direnv and nvm that manage a section inside user-editable
    files without silently blowing away the rest.

    Three cases:
      1. Sentinels present  → replace only the content between them.
      2. File empty/absent  → return only the sentinel-wrapped block.
      3. File exists, no sentinels → append block with a blank separator.
    """
    block = f"{_TAOSMD_BEGIN}\n{new_rules.rstrip()}\n{_TAOSMD_END}"
    if _TAOSMD_BEGIN in existing and _TAOSMD_END in existing:
        before, _, rest = existing.partition(_TAOSMD_BEGIN)
        _, _, after = rest.partition(_TAOSMD_END)
        return f"{before}{block}{after}"
    if not existing.strip():
        return block + "\n"
    return existing.rstrip() + "\n\n" + block + "\n"


@dataclass
class DeployRequest:
    name: str
    framework: str        # agent framework app_id
    model: str | None     # model app_id (optional)
    data_dir: Path        # host data dir — trace and shared state live here
    fallback_models: list[str] = field(default_factory=list)
    color: str = "#888888"
    # Optional unicode emoji shown next to the agent in the UI. Purely
    # presentation — never consumed by the container or worker.
    emoji: str | None = None
    memory_limit: str | None = None
    cpu_limit: int | None = None
    extra_config: dict | None = None
    can_read_user_memory: bool = False
    # Containers reach the host via incus proxy devices on the same port,
    # so 127.0.0.1 inside the container transparently forwards to
    # 127.0.0.1 on the host.
    taos_host: str = "127.0.0.1"
    taos_port: int = 6969
    # When set (e.g. "fedora-worker"), the agent container is created on that
    # enrolled incus remote's nested incus instead of locally. The caller must
    # also set taos_host to an address the worker can reach the controller on
    # (its Tailscale IP), since the localhost proxy devices are not used for a
    # remote deploy.
    remote: str | None = None
    # Per §10.10: default 40 GiB rootfs quota. Overridable per-agent at
    # deploy time. None disables quota (unlimited, e.g. for dev/test).
    root_size_gib: int = 40
    # Optional resolver for agent-granted secrets. When set, deploy_agent
    # calls ``get_agent_secrets(name)`` and injects each granted secret into
    # the container environment. Optional (None) so existing callers/tests
    # are unaffected. Typed loosely to avoid a runtime import cycle.
    secrets_store: "SecretsStore | None" = None
    # Memory mode: "both" (default), "framework" (native only), "taosmd"
    # (taOSmd only). Injected as TAOS_MEMORY_MODE so the framework runtime
    # can honour it at turn boundaries without a separate config push.
    memory_mode: str = "both"
    # Registry JWT for the deployed agent (owner user_id + memory_read only).
    # When non-empty, injected as TAOS_AGENT_TOKEN into the container env.
    # Additive: TAOS_LOCAL_TOKEN is unchanged.
    agent_token: str = ""
    # Hermes pin passthrough: when the agent config carries a framework
    # version (a Hermes profile import asking for the exact version the
    # profile came from), pass HERMES_TAG / HERMES_COMMIT into the container
    # so install_hermes.sh installs that version instead of the default pin.
    # None = use install_hermes.sh's built-in default pin.
    hermes_tag: str | None = None
    hermes_commit: str | None = None
    # Non-reusable registry identity for this agent. When set, the minted
    # per-agent local token is bound to it so a surviving token cannot fence
    # onto a later agent that reuses the same name.
    registry_canonical_id: str | None = None


# Where an agent container reaches its LLM: its OWN loopback, port 4000, the
# listen side of the ``taos-proxy-litellm`` incus proxy device (whose host
# side is the gateway's agent listener). Never the host's ``litellm_port``:
# that is a host port the container cannot see (7834 on fresh installs).
AGENT_LLM_BASE_URL = "http://127.0.0.1:4000"
AGENT_LLM_LISTEN_PORT = 4000


def _gateway_port_for(req: DeployRequest) -> int:
    """The verified LLM gateway agent-listener port for a LOCAL deploy, or 0.

    Non-zero only when the caller passed the port of a listener this start
    verified (``extra_config["llm_gateway_port"]``, set from ``app.state``).
    Remote workers have no proxy device, so always 0.
    """
    if req.remote:
        return 0
    try:
        return int((req.extra_config or {}).get("llm_gateway_port") or 0)
    except (TypeError, ValueError):
        return 0


def _agent_controller_port_for(req: DeployRequest) -> int:
    """The verified agent controller listener port for a LOCAL deploy, or 0.

    Non-zero only when the caller passed the port of a listener this start
    verified (``extra_config["agent_controller_port"]``, set from ``app.state``).
    """
    try:
        return int((req.extra_config or {}).get("agent_controller_port") or 0)
    except (TypeError, ValueError):
        return 0


def _mint_local_scoped_key(req: DeployRequest, models: list[str]) -> str | None:
    """A scoped per-agent key straight from the local key store."""
    from tinyagentos.litellm_keystore import LiteLLMKeyStore, default_keystore_path
    from tinyagentos.llm_proxy import scoped_key_models

    try:
        return LiteLLMKeyStore(default_keystore_path(req.data_dir)).mint(
            req.name, scoped_key_models(models or None)
        )
    except Exception as exc:  # noqa: BLE001 - reported by the caller
        logger.warning("deploy %s: local key store mint failed: %s", req.name, exc)
        return None


def _mint_gateway_key_for(req: DeployRequest, llm_key: str) -> bool:
    """Mint this agent's gateway key from its key-store row; True when live."""
    from tinyagentos.litellm_keystore import LiteLLMKeyStore, default_keystore_path

    try:
        store = LiteLLMKeyStore(default_keystore_path(req.data_dir))
        return store.mint_mirror(req.name, llm_key) is not None and store.live_mirror(req.name, llm_key)
    except Exception as exc:  # noqa: BLE001 - the plain key still works
        logger.warning("deploy %s: gateway key mint failed: %s", req.name, exc)
        return False


async def push_framework_bridge_dir(
    container_name: str,
    scripts_dir: Path,
    framework: str,
) -> int:
    """Push tinyagentos/scripts/<framework>_bridge/*.py into /tmp/<framework>_bridge/.

    Frameworks that ship a bridge package (one small .py module per job) get
    the files in the container BEFORE the install script runs, so the script
    can copy them to their final home (for example /opt/taos/<framework>_bridge)
    and wire a systemd unit around them. Returns the number of modules pushed;
    raises RuntimeError when a push fails or the directory holds no .py files.
    """
    src_dir = scripts_dir / f"{framework}_bridge"
    if not src_dir.is_dir():
        return 0
    modules = sorted(src_dir.glob("*.py"))
    if not modules:
        raise RuntimeError(f"bridge directory {src_dir} contains no .py modules")
    # incus file push fails on a missing target directory, and a fresh
    # container has no /tmp/<framework>_bridge/, so create it first.
    rc, out = await exec_in_container(
        container_name, ["mkdir", "-p", f"/tmp/{framework}_bridge"],
    )
    if rc != 0:
        raise RuntimeError(
            f"Failed to create bridge dir /tmp/{framework}_bridge (rc={rc}): {out[-300:]}"
        )
    pushed = 0
    for module in modules:
        rc, out = await push_file(
            container_name, str(module), f"/tmp/{framework}_bridge/{module.name}",
        )
        if rc != 0:
            raise RuntimeError(
                f"Failed to push bridge module {module.name} (rc={rc}): {out[-300:]}"
            )
        pushed += 1
    logger.info(f"Pushed {pushed} {framework}_bridge modules into {container_name}")
    return pushed


async def deploy_agent(req: DeployRequest) -> dict:
    """Full agent deployment: create container → install framework → start.

    Snapshot model: the container rootfs holds workspace, memory, and home.
    ONE bind mount for traces only — host_trace_dir → /root/.taos/trace/ —
    so the host trace-API can read without incus exec per request.

    Rolls back (destroys container) on any critical failure after creation.
    Re-running on the same name is safe if the previous container was cleaned
    up (idempotent at the deploy level).
    """
    import asyncio

    container_name = f"taos-agent-{req.name}"
    steps = []

    # Decision dec-26f4cw: the gateway's agent listener is loopback-only and a
    # remote worker has no proxy device, so a remote agent has no LLM path.
    # Refuse before anything is created rather than hand it a dead URL.
    if req.remote:
        from tinyagentos.llm_gateway.cutover import REMOTE_NO_GATEWAY_REASON

        msg = f"remote deploy of {req.name} to {req.remote} refused: {REMOTE_NO_GATEWAY_REASON}"
        logger.error("deploy %s: %s", req.name, msg)
        return {"success": False, "error": msg, "steps": steps}

    # The agent's route back to the controller is the dedicated agent
    # controller listener. Refuse before anything is created if it is not live.
    agent_controller_port = _agent_controller_port_for(req)
    if not agent_controller_port:
        msg = (
            "the agent controller listener is not verified on this controller "
            "start (still starting, its port is taken, or it is disabled), so "
            "the agent would have no route to the controller; retry once the "
            "controller has finished starting"
        )
        logger.error("deploy %s: %s", req.name, msg)
        return {"success": False, "error": msg, "steps": steps}

    # Preflight: incus maps container root -> host UID via raw.idmap, which
    # newuidmap only allows when /etc/subuid + /etc/subgid grant root that
    # range. Fail fast with a clear one-line fix instead of the opaque
    # "Instance is not running" ~34s into the deploy. A root controller maps
    # uid 0 -> 0 and needs no subid range, so skip it there.
    if not req.remote and os.getuid() != 0 and not _idmap_subid_range_ok(os.getuid()):
        uid = os.getuid()
        msg = (
            f"Agent deploy blocked: incus maps container root to host UID "
            f"{uid} (raw.idmap 'both {uid} 0') so the trace bind-mount is "
            f"writable, but /etc/subuid and /etc/subgid do not grant root the "
            f"range root:{uid}:1, so newuidmap refuses the mapping and the "
            f"container never starts. Fix: add one line to each file -- "
            f"root:{uid}:1 -- then 'sudo systemctl restart incus' and redeploy."
        )
        logger.error("deploy %s: %s", req.name, msg)
        return {"success": False, "error": msg, "steps": steps}

    # Trace directory on the host — the only host-side path this deployer
    # creates. Layout matches the target for Phase 2.C trace_store migration:
    # {data_dir}/trace/{slug}/ → /root/.taos/trace/ inside container.
    host_trace = req.data_dir / "trace" / req.name
    host_trace.mkdir(parents=True, exist_ok=True)

    # ONE bind mount: trace only.
    mounts = [
        (str(host_trace), "/root/.taos/trace"),
    ]

    # Env vars injected at container creation time.
    env: dict[str, str] = {}

    # LLM: the in-process gateway, reached through the agent's proxy device.
    # The key is minted in the local key store (no process involved); the
    # gateway authenticates it.
    llm_key = None
    gateway_port = 0
    if req.extra_config and req.extra_config.get("llm_proxy"):
        proxy = req.extra_config["llm_proxy"]
        gateway_port = _gateway_port_for(req)
        if not gateway_port:
            msg = (
                "the LLM gateway agent listener is not verified on this controller "
                "start (still starting, its port is taken, or it is disabled), so "
                "the agent would have no LLM path; retry once the controller has "
                "finished starting"
            )
            logger.error("deploy %s: %s", req.name, msg)
            return {"success": False, "error": msg, "steps": steps}
        # Scope the key to exactly the models this agent is allowed to call;
        # scoped_key_models adds the embedding alias.
        key_models = [m for m in [req.model, *(req.fallback_models or [])] if m]
        llm_key = await proxy.create_agent_key(req.name, models=key_models or None)
        if llm_key is None:
            llm_key = _mint_local_scoped_key(req, key_models)
            if llm_key is None:
                msg = (
                    "per-agent LLM key could not be minted: the local key store "
                    "refused (disk full, permission denied, or database locked), "
                    "so the deploy is refused."
                )
                logger.error("deploy %s: %s", req.name, msg)
                return {"success": False, "error": msg, "steps": steps}
            steps.append("llm-key: scoped key minted in the local key store")
        # Primary key for openclaw's litellm provider (the env name is read by
        # framework install scripts and baked into container units; kept).
        env["LITELLM_API_KEY"] = llm_key
        # Compat shim — smolagents and other frameworks still expect OPENAI_API_KEY.
        env["OPENAI_API_KEY"] = llm_key
        env["OPENAI_BASE_URL"] = f"{AGENT_LLM_BASE_URL}/v1"
        # Embeddings: the same gateway, OpenAI-compatible /v1/embeddings.
        env["TAOS_EMBEDDING_URL"] = f"{AGENT_LLM_BASE_URL}/v1/embeddings"
        # Stable alias the gateway routes to whichever concrete embedding
        # model the backends actually have loaded.
        env["TAOS_EMBEDDING_MODEL"] = EMBEDDING_ALIAS

    # User memory (optional, permission-gated)
    if req.can_read_user_memory:
        env["TAOS_USER_MEMORY_URL"] = (
            f"http://{req.taos_host}:{req.taos_port}"
            f"/api/user-memory/agent-search?agent_name={req.name}"
        )

    # Skill runtime — all skill execution happens on the host via the
    # in-process Skill MCP server. Container just needs the URL.
    skill_server_url = f"http://{req.taos_host}:{req.taos_port}/api/skill-exec"
    env["TAOS_SKILLS_URL"] = skill_server_url
    env["TAOS_SKILLS_MCP_URL"] = skill_server_url
    env["TAOS_SKILLS_TOOLS_URL"] = (
        f"{skill_server_url}/tools?agent_name={req.name}"
    )
    env["TAOS_AGENT_NAME"] = req.name
    # Home is always /root inside the container (rootfs).
    env["TAOS_AGENT_HOME"] = "/root"
    # Memory mode: "both" (default), "framework" (native only), "taosmd" (taOSmd only).
    env["TAOS_MEMORY_MODE"] = req.memory_mode

    # Selected model name (always set; empty string when not configured).
    env["TAOS_MODEL"] = req.model or ""
    # Fallback models as comma-separated list for install.sh.
    env["TAOS_FALLBACK_MODELS"] = ",".join(req.fallback_models or [])

    # Trace capture — local auth token + trace API URL.
    try:
        from tinyagentos.auth import AuthManager
        auth_mgr = AuthManager(req.data_dir)
        agent_token = auth_mgr.mint_agent_local_token(
            req.name, canonical_id=req.registry_canonical_id
        )
        env["TAOS_LOCAL_TOKEN"] = agent_token
    except Exception as exc:
        logger.error("deploy %s: failed to mint agent local token: %s", req.name, exc)
        return {
            "success": False,
            "error": f"failed to mint agent local token: {exc}",
            "steps": steps,
        }
    env["TAOS_TRACE_URL"] = f"http://{req.taos_host}:{req.taos_port}/api/trace"

    # Registry JWT for the deployed agent (additive; TAOS_LOCAL_TOKEN unchanged).
    if req.agent_token:
        env["TAOS_AGENT_TOKEN"] = req.agent_token

    # Agent-bridge shared token (issue #672 — defense-in-depth auth guard).
    # Generate a per-deployment secret so only the controller (which knows
    # the token) can call the command-executing bridge endpoints.
    env["TAOS_BRIDGE_TOKEN"] = secrets.token_hex(32)
    _kilo_key = None  # set below from the agent's KILO_API_KEY secret

    # openclaw bridge connection info — injected so install.sh can write
    # /root/.openclaw/openclaw.json and /root/.openclaw/env inside the container
    # from these env vars. Bridge URL is how the openclaw service phones home.
    env["TAOS_BRIDGE_URL"] = f"http://{req.taos_host}:{req.taos_port}"
    # OPENAI_BASE_URL is the agent's own proxy-device address even with no
    # llm_proxy in the config (remote deploys were refused above).
    if "OPENAI_BASE_URL" not in env:
        env["OPENAI_BASE_URL"] = f"{AGENT_LLM_BASE_URL}/v1"
    if "OPENAI_API_KEY" not in env:
        env["OPENAI_API_KEY"] = ""
    if "LITELLM_API_KEY" not in env:
        env["LITELLM_API_KEY"] = ""

    # Hermes pin passthrough: when the agent config carries a framework
    # version (a Hermes profile import asking for the exact version the
    # profile came from), install that exact Hermes instead of the default
    # pin. install_hermes.sh reads HERMES_TAG / HERMES_COMMIT from the
    # container env, falling back to its built-in default pin when unset.
    if req.framework == "hermes":
        if req.hermes_tag:
            env["HERMES_TAG"] = req.hermes_tag
        if req.hermes_commit:
            env["HERMES_COMMIT"] = req.hermes_commit

    # Agent-granted secrets — injected as env vars so frameworks pick them up
    # at startup (e.g. OPENROUTER_API_KEY for Hermes). Each secret name is
    # sanitized to a POSIX env identifier and injected with NO extra prefix.
    # Collision safety: never overwrite a platform var the deployer already
    # set (TAOS_*/LITELLM_*/OPENAI_*/bridge) — a user secret must not be able
    # to clobber those. Secret VALUES are never logged.
    if req.secrets_store is not None:
        agent_secrets = await req.secrets_store.get_agent_secrets(req.name)
        # A Kilo agent's API key never becomes container env (the bridge would
        # inherit it); it is written to a 0600 env file read by kilo-serve only.
        _kilo_key, agent_secrets = split_kilo_secret(req.framework, agent_secrets)
        injected: list[str] = []
        # Snapshot the platform var names set above so injecting a secret does
        # not make a later secret look like it collides with a platform var.
        platform_vars = set(env)
        # Track which env name each granted secret claimed so two distinct
        # secret names that sanitize to the same identifier (e.g. "api-key"
        # and "api_key" both map to API_KEY) do not silently overwrite each
        # other. Sort by secret name for a deterministic winner: the first
        # name keeps the env var, the colliding one is skipped with a warning.
        claimed_by: dict[str, str] = {}
        for secret in sorted(agent_secrets, key=lambda s: s["name"]):
            env_name = _secret_env_name(secret["name"])
            if env_name in platform_vars:
                logger.warning(
                    "Deploy %s: secret %r maps to env %s which is already a "
                    "platform variable — skipping to avoid clobbering it",
                    req.name, secret["name"], env_name,
                )
                continue
            if env_name in claimed_by:
                logger.warning(
                    "Deploy %s: secrets %r and %r both map to env %s; "
                    "keeping %r and skipping %r (rename one to resolve the "
                    "collision)",
                    req.name, claimed_by[env_name], secret["name"], env_name,
                    claimed_by[env_name], secret["name"],
                )
                continue
            env[env_name] = secret["value"]
            claimed_by[env_name] = secret["name"]
            injected.append(env_name)
        if injected:
            logger.info(
                "Deploy %s: injected %d agent secret(s): %s",
                req.name, len(injected), ", ".join(injected),
            )

    # SSH key secrets to materialize as files after container start.
    # Collected here (before container creation) so the post-start loop has
    # them. Secrets with category "ssh-keys" land at ~/.ssh/<name> with 0600.
    _ssh_key_secrets: list[dict] = []
    if req.secrets_store is not None:
        _ssh_key_secrets = [
            s for s in agent_secrets  # type: ignore[possibly-undefined]
            if s.get("category") == "ssh-keys"
        ]

    # Pre-built base image fast-path — see tinyagentos/agent_image.py.
    # Framework-aware selection: prefer the framework's dedicated base
    # (taos-<framework>-base), then the generic taos-base, then a cold
    # images:debian/bookworm. Any base (specific or generic) already has
    # the common deps baked in, so we skip the slow apt run below. This is
    # what lets non-openclaw agents (especially Hermes on ARM/Pi) avoid the
    # ~900s cold install. openclaw still resolves to taos-openclaw-base.
    base_image_ready = False
    launch_image = "images:debian/bookworm"
    if req.framework and req.framework != "none":
        # Build the candidate list, de-duplicating when the framework has no
        # dedicated base (base_image_alias already returns GENERIC_BASE_ALIAS).
        specific_alias = base_image_alias(req.framework)
        candidates = [specific_alias]
        if specific_alias != GENERIC_BASE_ALIAS:
            candidates.append(GENERIC_BASE_ALIAS)
        for alias in candidates:
            try:
                present = await is_image_present(alias, remote=req.remote)
            except Exception:
                present = False
            if present:
                base_image_ready = True
                launch_image = alias
                break
    if base_image_ready:
        env["TAOS_BASE_IMAGE_PRESENT"] = "1"
        logger.info(f"Deploy {req.name}: using cached base image {launch_image}")
    else:
        logger.info(f"Deploy {req.name}: cached base image not present, using {launch_image}")

    # Step 1: Create container with trace mount + env baked in at launch time.
    # root_size_gib applies the disk quota (40 GiB default per §10.10).
    logger.info(f"Creating container {container_name}")
    result = await create_container(
        container_name,
        image=launch_image,
        memory_limit=req.memory_limit,
        cpu_limit=req.cpu_limit,
        mounts=mounts,
        env=env,
        # os.getuid() is the UID of the controller process (the 'taos' system
        # user when running under systemd).  raw.idmap maps container-root to
        # this host UID so the trace bind-mount is writable by the container.
        host_uid=os.getuid(),
        root_size_gib=req.root_size_gib,
        remote=req.remote,
    )
    if not result["success"]:
        return {"success": False, "error": _explain_container_failure(result.get("error")), "steps": steps}
    steps.append("container_created")

    # Resolve the Incus project the container actually lives in so the agent
    # record can pin it. Multi-user installs place agent containers in a
    # restricted project (e.g. user-999); recording it lets
    # GET /api/agents/containers match the right row when two projects each
    # hold a taos-agent-<name>. Errors resolve to None (unknown) -- the record
    # is left without a pin and the listing falls back to name matching.
    try:
        incus_project = await _resolve_container_project(container_name)
    except (FileNotFoundError, OSError):
        incus_project = None
    if incus_project:
        steps.append(f"project:{incus_project}")

    # Keep the bare name for the agent record, then qualify container_name with
    # the remote so every downstream incus op (exec/push/destroy) targets the
    # worker's nested incus. Local deploys leave it unchanged.
    record_container = container_name
    if req.remote:
        container_name = f"{req.remote}:{container_name}"

    try:
        # Incus proxy devices: let the container reach host services via
        # its own 127.0.0.1.
        #
        # Each tuple: (device_name, container_listen_port, host_connect_port).
        # LLM: the container-side address is always tcp:127.0.0.1:4000 (baked
        # into OPENAI_BASE_URL and openclaw.json); the host side is the LLM
        # gateway's agent listener. The device keeps its historical
        # ``taos-proxy-litellm`` name (renaming would mean re-adding it on
        # every existing container). Proxy devices only work for a LOCAL
        # deploy; remote deploys were refused above.
        if not req.remote:
            from tinyagentos import llm_gateway

            # No llm_proxy in the config (embedded callers, tests): no key was
            # minted and the verified port is unknown, so the device targets
            # the configured listener port.
            llm_host_port = gateway_port or llm_gateway.agent_port()
            if llm_key:
                # The gateway must be able to serve every model this key
                # allows. With no LiteLLM to fall back to this no longer
                # changes where the agent goes; it is reported so the user
                # knows the agent will get model errors until it is fixed.
                check = (req.extra_config or {}).get("llm_gateway_models_problem")
                route_problem = None
                if check is None:
                    route_problem = "routability unknown (no check supplied)"
                else:
                    try:
                        route_problem = await check(
                            [m for m in [req.model, *(req.fallback_models or [])] if m] or ["default"]
                        )
                    except Exception as exc:  # noqa: BLE001 - reported, never fatal
                        route_problem = f"routability check failed: {type(exc).__name__}"
                if route_problem:
                    logger.warning("deploy %s: the LLM gateway cannot serve its models yet: %s",
                                   req.name, route_problem)
                    steps.append(f"llm: warning: the gateway cannot serve its models yet: {route_problem}")
                if not _mint_gateway_key_for(req, llm_key):
                    logger.warning(
                        "deploy %s: gateway key not minted from the key-store row; the "
                        "gateway still accepts the plain key", req.name,
                    )
            steps.append("llm: proxy device on the LLM gateway")
            proxy_devices = [
                ("taos-proxy-litellm", AGENT_LLM_LISTEN_PORT, llm_host_port),
                ("taos-proxy-taos", req.taos_port, agent_controller_port),
            ]
            for dev_name, listen_port, connect_port in proxy_devices:
                res = await add_proxy_device(
                    container_name,
                    dev_name,
                    listen=f"tcp:127.0.0.1:{listen_port}",
                    connect=f"tcp:127.0.0.1:{connect_port}",
                    bind_mode="instance",
                )
                if not res.get("success"):
                    raise RuntimeError(
                        f"failed to attach proxy device {dev_name}: {res.get('output', '')}"
                    )
            steps.append("proxy_devices_attached")

        # Step 2: Wait for network
        for _ in range(10):
            code, output = await exec_in_container(container_name, ["hostname", "-I"])
            if code == 0 and output.strip():
                break
            await asyncio.sleep(2)
        steps.append("network_ready")

        # Step 2b: Materialize SSH key secrets as ~/.ssh/<name> inside the container.
        # Secrets with category "ssh-keys" are written verbatim to files so tools
        # like git/ssh can use them directly. The value is written via push_file
        # (same path used for AGENTS.md and install scripts above); perms are set
        # with chmod/chown via exec_in_container. An SSH key stored as an env var
        # alone would not be usable by the ssh binary.
        if _ssh_key_secrets:
            import os as _os
            import tempfile
            # Ensure ~/.ssh exists and has the right permissions.
            code, output = await exec_in_container(
                container_name,
                ["bash", "-c", "mkdir -p /root/.ssh && chmod 700 /root/.ssh"],
            )
            if code != 0:
                logger.warning("Deploy %s: failed to create ~/.ssh: %s", req.name, output)
            for _sk in _ssh_key_secrets:
                _sk_name = _sk["name"]
                _sk_value = _sk["value"]
                # Guard against path traversal: the secret name becomes a file
                # name under ~/.ssh, so reject anything that is not a plain safe
                # filename (no slashes, no "..", no leading-dot escapes). A name
                # like "../authorized_keys" must never write outside ~/.ssh.
                if not _SAFE_SSH_KEY_NAME.match(_sk_name) or _sk_name in (".", ".."):
                    logger.warning(
                        "Deploy %s: skipping SSH key with unsafe name %r",
                        req.name, _sk_name,
                    )
                    continue
                # Ensure the value ends with a newline — SSH clients require it.
                if not _sk_value.endswith("\n"):
                    _sk_value += "\n"
                _dest = f"/root/.ssh/{_sk_name}"
                # NamedTemporaryFile creates the host-side temp file with 0600
                # (via mkstemp), so the plaintext key is never world-readable.
                with tempfile.NamedTemporaryFile("w", suffix=".key", delete=False) as _tf:
                    _tf.write(_sk_value)
                    _tmp_key_path = _tf.name
                try:
                    _push_rc, _push_out = await push_file(container_name, _tmp_key_path, _dest)
                finally:
                    _os.unlink(_tmp_key_path)
                if _push_rc != 0:
                    logger.warning(
                        "Deploy %s: failed to push SSH key %r (rc=%s): %s",
                        req.name, _sk_name, _push_rc, _push_out[-200:],
                    )
                    continue
                code, output = await exec_in_container(
                    container_name, ["chmod", "600", _dest]
                )
                if code != 0:
                    logger.warning(
                        "Deploy %s: failed to chmod 600 on %s: %s",
                        req.name, _dest, output,
                    )
                else:
                    logger.info("Deploy %s: materialized SSH key %r at %s", req.name, _sk_name, _dest)
            steps.append("ssh_keys_materialized")

        # Step 3: Install base dependencies (framework needs these).
        # Skipped entirely when the pre-built openclaw base image is in
        # use — everything this apt-get pulls is already baked in.
        if base_image_ready:
            logger.info(f"Skipping dep install in {container_name} (base image already has them)")
            steps.append("deps_skipped_base_image")
        else:
            logger.info(f"Installing dependencies in {container_name}")
            code, output = await exec_in_container(
                container_name,
                ["bash", "-c", "apt-get update -qq && DEBIAN_FRONTEND=noninteractive apt-get install -y -qq --no-install-recommends python3 python3-pip python3-venv python3-dev git curl wget ca-certificates gnupg build-essential nodejs npm"],
                timeout=900,
            )
            if code != 0:
                raise RuntimeError(f"Dependency install failed: {output}")
            steps.append("deps_installed")

        # Step 4: Install agent framework (if specified and not just "none").
        if req.framework and req.framework != "none":
            manifest = None
            if req.extra_config and req.extra_config.get("registry"):
                manifest = req.extra_config["registry"].get(req.framework)

            if manifest is None:
                method = "pip"
                package = req.framework
            else:
                method = manifest.install.get("method")
                package = manifest.install.get("package")

            logger.info(f"Installing framework {req.framework} via {method} in {container_name}")

            # Frameworks that ship a bridge package (tinyagentos/scripts/
            # <framework>_bridge/*.py) get its modules pushed to
            # /tmp/<framework>_bridge/ BEFORE the install script runs, so the
            # script can copy them to their final home and wire a systemd unit
            # around them. No directory, no push (most frameworks ship none).
            await push_framework_bridge_dir(
                container_name, Path(__file__).parent / "scripts", req.framework,
            )

            # If a framework ships an in-repo install script at
            # tinyagentos/scripts/install_<framework>.sh, prefer that over the
            # generic pip path. These scripts drop the full per-framework bridge
            # (NO_RESPONSE handling, context rendering, force_respond) and the
            # upstream framework itself; pip alone cannot wire those pieces.
            from pathlib import Path as _P
            _script = _P(__file__).parent / "scripts" / f"install_{req.framework}.sh"
            if _script.exists():
                logger.info(f"Pushing install script {_script.name} into {container_name}")
                _push_rc, _push_out = await push_file(
                    container_name, str(_script), f"/tmp/install_{req.framework}.sh",
                )
                if _push_rc != 0:
                    raise RuntimeError(
                        f"Failed to push install script (rc={_push_rc}): {_push_out[-300:]}"
                    )
                code, output = await exec_in_container(
                    container_name,
                    ["bash", f"/tmp/install_{req.framework}.sh"],
                    timeout=900,
                )
                if code != 0:
                    raise RuntimeError(
                        f"Framework install (script) failed ({code}): {output[-1500:]}"
                    )
            elif method == "pip":
                pkg = package if manifest is not None else req.framework
                # PEP 668: Debian 13+ base images refuse system-wide pip
                # installs without this flag, so container deploys otherwise
                # stall on 'externally-managed-environment'.
                code, output = await exec_in_container(
                    container_name,
                    ["pip3", "install", "--break-system-packages", pkg],
                    timeout=300,
                )
                if code != 0:
                    raise RuntimeError(f"Framework install failed ({code}): {output[-500:]}")
            elif method == "script":
                script_name = manifest.install.get("script")
                script_path = manifest.manifest_dir / script_name
                if not script_path.exists():
                    raise RuntimeError(f"Install script missing: {script_path}")
                code, output = await push_file(
                    container_name, str(script_path), "/tmp/install.sh"
                )
                code, output = await exec_in_container(
                    container_name,
                    ["bash", "/tmp/install.sh"],
                    timeout=900,
                )
                if code != 0:
                    raise RuntimeError(f"Framework install failed ({code}): {output[-500:]}")
            else:
                raise RuntimeError(f"Unsupported install method: {method!r} for framework {req.framework}")

            steps.append("framework_installed")

        # Step 4a: Kilo agents get their key file, git author guard and bus
        # identity gate (tinyagentos/kilo_agent). Any failure fails the deploy:
        # a half-provisioned Kilo agent must not come up.
        if req.framework == "kilo":
            steps.extend(await provision_kilo_agent(
                container_name, _kilo_key, push=push_file, run=exec_in_container,
            ))

        # Inject taosmd agent rules into AGENTS.md for supported frameworks so
        # the framework picks them up on every turn (per taosmd contract —
        # see issue #378).  Non-fatal: the runtime system-prompt prepend in
        # prompt_assembly.py remains as a backstop until all frameworks are wired.
        #
        # Sentinel-aware write: we wrap the taosmd block between HTML comment
        # sentinels so it never conflicts with a user-supplied template.  If
        # the file already exists (from the Store or hand-crafted), we splice
        # only our block in; everything outside the sentinels is preserved.
        #
        # Skipped entirely when memory_mode='framework' because that mode
        # explicitly opts out of taOSmd.
        if req.framework in AGENTS_MD_PATHS and req.memory_mode != "framework":
            target_path = AGENTS_MD_PATHS[req.framework]
            try:
                import taosmd as _taosmd
                _agent_rules_fn = getattr(_taosmd, "agent_rules", None)
                if callable(_agent_rules_fn):
                    _rules = _agent_rules_fn().replace("<your-agent-name>", req.name)
                    import os as _os
                    import tempfile
                    # Read existing file from the container; treat any error as absent.
                    _read_rc, _existing = await exec_in_container(
                        container_name, ["cat", target_path]
                    )
                    _existing_content = _existing if _read_rc == 0 else ""
                    _new_content = _splice_taosmd_block(_existing_content, _rules)
                    with tempfile.NamedTemporaryFile("w", suffix=".md", delete=False) as _tf:
                        _tf.write(_new_content)
                        _tmp_path = _tf.name
                    _push_rc, _push_out = await push_file(container_name, _tmp_path, target_path)
                    _os.unlink(_tmp_path)
                    if _push_rc != 0:
                        logger.warning(
                            "%s: failed to push AGENTS.md (rc=%s): %s",
                            req.framework, _push_rc, _push_out[-200:],
                        )
                    else:
                        logger.info(
                            "%s: pushed AGENTS.md (taosmd rules) to %s",
                            req.framework, target_path,
                        )
            except ImportError:
                logger.warning("%s: taosmd not installed — skipping AGENTS.md injection", req.framework)
            except Exception:
                logger.exception("%s: AGENTS.md injection failed", req.framework)

        # Step 4b: Initialise a git repo inside the container for agent state
        # versioning. The repo root is the agent home (/root), so its
        # .gitignore is an ALLOWLIST (agent_git._STATE_PATHS): workspace,
        # memory and the per-framework AGENTS.md are versioned and everything
        # else — framework config carrying api keys, caches, shell history —
        # stays out of history entirely.
        versioning = True
        versioning_error = None
        try:
            from tinyagentos.agent_git import (
                git_add_commit,
                git_config_user,
                git_init,
                write_gitignore,
            )
            await git_init(container_name)
            await write_gitignore(container_name)
            await git_config_user(container_name, req.name, f"{req.name}@taos.local")
            await git_add_commit(container_name, f"chore: initial state for {req.name}")
            steps.append("git_init")
        except Exception as exc:
            logger.warning("Deploy %s: git init failed: %s", req.name, exc)
            versioning = False
            versioning_error = str(exc)

        # Step 4c: Install the auto-committer script and start it as a
        # background loop inside the container. Prefer a systemd unit so it
        # survives reboots; fall back to nohup when systemctl is absent.
        # Every terminal failure below raises: the enclosing handler is what
        # turns versioning off. A deploy result that says versioning=True while
        # no committer ever starts is a lie no caller can detect.
        if versioning:
            try:
                if not _COMMITTER_SCRIPT.exists():
                    raise RuntimeError(
                        f"committer script missing at {_COMMITTER_SCRIPT}"
                    )
                _mkdir_rc, _mkdir_out = await exec_in_container(
                    container_name, ["mkdir", "-p", "/root/.taos"],
                )
                if _mkdir_rc != 0:
                    raise RuntimeError(
                        f"failed to create /root/.taos (rc={_mkdir_rc}): {_mkdir_out[-300:]}"
                    )
                _push_rc, _push_out = await push_file(
                    container_name,
                    str(_COMMITTER_SCRIPT),
                    "/root/.taos/agent_committer.py",
                )
                if _push_rc != 0:
                    raise RuntimeError(
                        f"failed to push committer script (rc={_push_rc}): {_push_out[-300:]}"
                    )
                await exec_in_container(
                    container_name, ["chmod", "+x", "/root/.taos/agent_committer.py"]
                )
                _has_systemd = await exec_in_container(
                    container_name, ["bash", "-c", "command -v systemctl >/dev/null 2>&1 && echo yes || echo no"]
                )
                _installed = False
                if _has_systemd[0] == 0 and _has_systemd[1].strip() == "yes":
                    _unit = """\
[Unit]
Description=taOS Agent Auto-Committer
After=network.target

[Service]
Type=simple
ExecStart=/usr/bin/env python3 /root/.taos/agent_committer.py
Restart=always
RestartSec=5
Environment=AGENT_STATE_REPO=/root
Environment=COMMIT_INTERVAL=300

[Install]
WantedBy=multi-user.target
"""
                    import tempfile as _tf
                    with _tf.NamedTemporaryFile("w", suffix=".service", delete=False) as _tfh:
                        _tfh.write(_unit)
                        _unit_path = _tfh.name
                    try:
                        _unit_rc, _unit_out = await push_file(
                            container_name,
                            _unit_path,
                            "/etc/systemd/system/taos-agent-committer.service",
                        )
                    finally:
                        os.unlink(_unit_path)
                    if _unit_rc == 0:
                        await exec_in_container(
                            container_name,
                            ["systemctl", "enable", "--now", "taos-agent-committer.service"],
                        )
                        _active = await exec_in_container(
                            container_name, ["systemctl", "is-active", "taos-agent-committer.service"]
                        )
                        if _active[0] == 0 and _active[1].strip() == "active":
                            steps.append("committer_installed")
                            _installed = True
                        else:
                            # Not terminal: the nohup fallback below still gets
                            # a turn, and only its failure disables versioning.
                            logger.warning(
                                "Deploy %s: committer systemd unit not active: %s",
                                req.name, _active[1].strip(),
                            )
                    else:
                        logger.warning(
                            "Deploy %s: failed to push committer unit: %s",
                            req.name, _unit_out[-200:],
                        )
                if not _installed:
                    _nohup_rc, _nohup_out = await exec_in_container(
                        container_name,
                        [
                            "bash", "-c",
                            "nohup python3 /root/.taos/agent_committer.py "
                            "> /root/.taos/committer.log 2>&1 &",
                        ],
                    )
                    if _nohup_rc != 0:
                        raise RuntimeError(
                            f"nohup committer failed (rc={_nohup_rc}): {_nohup_out[-300:]}"
                        )
                    steps.append("committer_installed_nohup")
            except Exception as exc:
                logger.warning("Deploy %s: committer install failed: %s", req.name, exc)
                versioning = False
                versioning_error = str(exc)
                steps.append("committer_failed")

        # Step 5: Get container IP
        code, output = await exec_in_container(container_name, ["hostname", "-I"])
        container_ip = output.strip().split()[0] if code == 0 and output.strip() else None
        steps.append("deployment_complete")

        return {
            "success": True,
            "name": req.name,
            "container": record_container,
            "ip": container_ip,
            "incus_project": incus_project,
            "llm_key": llm_key,
            "steps": steps,
            "versioning": versioning,
            "versioning_error": versioning_error,
        }

    except Exception as exc:
        logger.error(f"Deploy failed at step {steps[-1] if steps else 'init'}: {exc}")
        logger.info(f"Rolling back: destroying container {container_name}")
        await destroy_container(container_name)
        steps.append("rolled_back")
        return {"success": False, "error": str(exc), "steps": steps}


async def undeploy_agent(name: str, *, data_dir: Path | None = None, delete_state: bool = False) -> dict:
    """Stop and destroy an agent's container.

    In the snapshot model, all state lives inside the container rootfs.
    The only host-side path this deployer creates is the trace directory
    (``{data_dir}/trace/{name}``). Pass ``delete_state=True`` to also
    remove it, but note this is destructive and irreversible — only do
    so on a true delete, not a stop/rebuild flow.
    """
    container_name = f"taos-agent-{name}"
    result = await destroy_container(container_name)
    if delete_state and data_dir is not None:
        import shutil
        # Delete the trace directory that was created for this agent
        trace_dir = data_dir / "trace" / name
        if trace_dir.exists():
            shutil.rmtree(trace_dir, ignore_errors=True)
        # Also delete workspaces and memory as before
        for sub in ("agent-workspaces", "agent-memory"):
            target = data_dir / sub / name
            if target.exists():
                shutil.rmtree(target, ignore_errors=True)
    return {"success": result["success"], "name": name}
