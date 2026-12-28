"""Per-framework deploy hooks for CLI agents that run in their own container
(Kilo, Grok Build): which granted secret is the framework's key (kept out of
container env) and the provisioning steps after the framework installs."""
from __future__ import annotations

from tinyagentos.grok_build_agent.provision import provision_grok_build_agent, split_grok_secret
from tinyagentos.kilo_agent.env_file import PushFn, RunFn
from tinyagentos.kilo_agent.owner_identity import GitOwner
from tinyagentos.kilo_agent.provision import provision_kilo_agent, split_kilo_secret


def split_cli_agent_secret(framework: str, agent_secrets: list[dict]):
    """(framework key or None, secrets left to inject as container env)."""
    if framework == "kilo":
        return split_kilo_secret(framework, agent_secrets)
    return split_grok_secret(framework, agent_secrets)


async def provision_cli_agent(
    framework: str, container: str, key: str | None, *, push: PushFn, run: RunFn,
    owner: GitOwner,
) -> list[str]:
    """Run the framework's provisioning; [] for frameworks without one. Any
    failure raises: a half-provisioned agent must not come up."""
    if framework == "kilo":
        return await provision_kilo_agent(container, key, push=push, run=run, owner=owner)
    if framework == "grok-build":
        return await provision_grok_build_agent(container, key, push=push, run=run, owner=owner)
    return []
