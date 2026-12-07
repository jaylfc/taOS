"""Rotate a Kilo agent's API key: rewrite kilo.env, restart kilo-serve only."""
from __future__ import annotations

import logging

from tinyagentos.kilo_agent.env_file import (
    KiloCredentialError,
    PushFn,
    RunFn,
    write_kilo_env,
)

logger = logging.getLogger(__name__)

KILO_SERVE_UNIT = "kilo-serve.service"
KILO_SECRET_NAME = "KILO_API_KEY"


async def rotate_kilo_key(container: str, key: str, *, push: PushFn, run: RunFn) -> None:
    """Write the new key, then restart the kilo-serve unit and nothing else.

    The bridge, the bus identity and the container keep running: only the one
    process that reads the key is restarted. If the write fails kilo-serve is
    left alone so it keeps serving with the key it already has.
    """
    await write_kilo_env(container, key, push=push, run=run)
    rc, out = await run(container, ["systemctl", "restart", KILO_SERVE_UNIT])
    if rc != 0:
        raise KiloCredentialError(
            f"key written but {KILO_SERVE_UNIT} did not restart (rc={rc})"
        )
    logger.info("kilo key rotated for %s; %s restarted", container, KILO_SERVE_UNIT)
