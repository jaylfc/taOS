"""Deploy-time credential and identity provisioning for a Grok Build agent.

Reuses the Kilo agent's pieces unchanged: the git author guard and the bus
identity gate modules (pushed to /opt/taos/kilo_identity, which the bridge's
vendored identity_gate imports).
"""
from __future__ import annotations

import logging

from tinyagentos.grok_build_agent.credentials import is_grok_key_name, write_grok_env
from tinyagentos.kilo_agent.env_file import PushFn, RunFn
from tinyagentos.kilo_agent.git_guard import install_git_guard
from tinyagentos.kilo_agent.owner_identity import GitOwner
from tinyagentos.kilo_agent.provision import _push_identity_modules

logger = logging.getLogger(__name__)

FRAMEWORK_ID = "grok-build"


def select_grok_secret(agent_secrets: list[dict]) -> dict | None:
    """The one key secret a Grok Build agent uses: `XAI_API_KEY` before the
    legacy alias, then by name. Deploy and rotation share this rule."""
    keys = sorted((s for s in agent_secrets if is_grok_key_name(s["name"])),
                  key=lambda s: (s["name"].upper().startswith("GROK_CODE_"), s["name"]))
    if len(keys) > 1:
        logger.warning("Several xAI key secrets granted (%s); using %s",
                       ", ".join(s["name"] for s in keys), keys[0]["name"])
    return keys[0] if keys else None


def split_grok_secret(framework: str, agent_secrets: list[dict]):
    """Return (xai_key_or_None, remaining_secrets) for a deploy. For a Grok
    Build agent the key is taken out so it never becomes container env."""
    if framework != FRAMEWORK_ID:
        return None, agent_secrets
    chosen = select_grok_secret(agent_secrets)
    rest = [s for s in agent_secrets if not is_grok_key_name(s["name"])]
    return (chosen["value"] if chosen else None), rest


async def provision_grok_build_agent(
    container: str, key: str | None, *, push: PushFn, run: RunFn, owner: GitOwner
) -> list[str]:
    """Write the key file (when a key is granted), install the git guard and
    the identity gate modules. Returns the step names done."""
    steps: list[str] = []
    if key:
        await write_grok_env(container, key, push=push, run=run)
        steps.append("grok_env")
    else:
        logger.info("Deploy %s: no XAI_API_KEY secret; sign in with `grok login --device-auth`",
                    container)
    await install_git_guard(container, push=push, run=run,
                            name=owner.name, email=owner.email)
    steps.append("git_guard")
    await _push_identity_modules(container, push, run)
    steps.append("kilo_identity")
    return steps
