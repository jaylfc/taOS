"""The optional xAI API key of a Grok Build agent.

The key reaches the container only as /root/.config/taos/grok.env (0600,
``XAI_API_KEY=<key>``). The bridge reads that file per turn and hands the
value to the grok child process only; it is never container creation env,
argv or a log line. Without the file grok uses the person's own
``grok login`` session (their Grok / SuperGrok subscription), which wins over
the key anyway. Rotating is a file rewrite: every turn is a new grok process,
so nothing is restarted.
"""
from __future__ import annotations

import logging

from tinyagentos.kilo_agent.env_file import PushFn, RunFn, write_env_file

logger = logging.getLogger(__name__)

GROK_ENV_PATH = "/root/.config/taos/grok.env"
GROK_KEY_ENV = "XAI_API_KEY"
#: Secret names (case-insensitive prefixes) treated as a Grok Build agent's key:
#: grok's own env var and its legacy alias.
_KEY_PREFIXES = ("XAI_API_KEY", "GROK_CODE_XAI_API_KEY")


class GrokCredentialError(RuntimeError):
    """A credential step failed. The message never contains the key."""


def is_grok_key_name(name: str) -> bool:
    return name.upper().startswith(_KEY_PREFIXES)


def scrub_bridge_env(env: dict[str, str]) -> dict[str, str]:
    """Return *env* without any xAI key variable."""
    return {k: v for k, v in env.items() if not is_grok_key_name(k)}


async def write_grok_env(container: str, key: str, *, push: PushFn, run: RunFn) -> None:
    await write_env_file(container, path=GROK_ENV_PATH, var=GROK_KEY_ENV, key=key,
                         push=push, run=run, error=GrokCredentialError)


async def clear_grok_env(container: str, *, run: RunFn) -> None:
    """Remove grok.env (an emptied key secret): keyless operation applies."""
    rc, _ = await run(container, ["rm", "-f", GROK_ENV_PATH])
    if rc != 0:
        raise GrokCredentialError("could not remove grok.env")


async def rotate_grok_key(container: str, key: str, *, push: PushFn, run: RunFn) -> None:
    """Rewrite grok.env; the next turn uses the new key. Nothing restarts."""
    await write_grok_env(container, key, push=push, run=run)
    logger.info("xAI key rotated for %s (next turn picks it up)", container)
