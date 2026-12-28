"""Deploy-time credential and identity provisioning for a Kilo agent container."""
from __future__ import annotations

import logging
from pathlib import Path

from tinyagentos.kilo_agent.bridge_env import is_kilo_key_name
from tinyagentos.kilo_agent.env_file import PushFn, RunFn, write_kilo_env
from tinyagentos.kilo_agent.git_guard import install_git_guard
from tinyagentos.kilo_agent.owner_identity import GitOwner
from tinyagentos.kilo_agent.rotation import KILO_SERVE_UNIT

logger = logging.getLogger(__name__)

IDENTITY_SRC = Path(__file__).resolve().parent.parent / "scripts" / "kilo_identity"
IDENTITY_DEST = "/opt/taos/kilo_identity"


def split_kilo_secret(framework: str, agent_secrets: list[dict]):
    """Return (kilo_key_or_None, remaining_secrets) for a deploy.

    For a Kilo agent the KILO_API_KEY secret is taken out of the list so the
    deployer never injects it as container env; it goes to kilo.env instead.
    Other frameworks are untouched.
    """
    if framework != "kilo":
        return None, agent_secrets
    key, rest = None, []
    for s in agent_secrets:
        if is_kilo_key_name(s["name"]):
            key = s["value"]
        else:
            rest.append(s)
    return key, rest


async def _push_identity_modules(container: str, push: PushFn, run: RunFn) -> None:
    await run(container, ["install", "-d", "-m", "755", IDENTITY_DEST])
    for src in sorted(IDENTITY_SRC.glob("*.py")):
        rc, out = await push(container, str(src), f"{IDENTITY_DEST}/{src.name}")
        if rc != 0:
            raise RuntimeError(f"could not push {src.name} (rc={rc}): {out[-200:]}")


async def provision_kilo_agent(
    container: str, key: str | None, *, push: PushFn, run: RunFn, owner: GitOwner
) -> list[str]:
    """Write the key file, install the git guard and the identity gate modules.

    Returns the step names done. With no key the agent can still be signed in
    by hand (`kilo auth login`, auth.json kept 0600 by kilo itself).
    """
    steps: list[str] = []
    if key:
        await write_kilo_env(container, key, push=push, run=run)
        steps.append("kilo_env")
    else:
        logger.info("Deploy %s: no KILO_API_KEY secret; sign in with `kilo auth login`", container)
    await install_git_guard(container, push=push, run=run,
                            name=owner.name, email=owner.email)
    steps.append("git_guard")
    await _push_identity_modules(container, push, run)
    steps.append("kilo_identity")
    if key:
        # try-restart: restart kilo-serve only if the installer already started it.
        await run(container, ["systemctl", "try-restart", KILO_SERVE_UNIT])
    return steps
