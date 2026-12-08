"""Write a Kilo agent's API key into its container as a 0600 env file.

The key reaches the container only through this file, which the kilo-serve
unit reads with ``EnvironmentFile=``. It is never passed in argv, never put in
the container's creation env (the bridge would inherit it) and never logged.
"""
from __future__ import annotations

import logging
import os
import re
import tempfile
from pathlib import Path
from typing import Awaitable, Callable

logger = logging.getLogger(__name__)

KILO_ENV_PATH = "/root/.config/taos/kilo.env"
KILO_ENV_DIR = str(Path(KILO_ENV_PATH).parent)

# Printable ASCII with no whitespace, quotes, backslash or shell expansion
# characters: an env file value must never be able to start a second line or
# be re-interpreted.
_SAFE_KEY = re.compile(r"^[A-Za-z0-9._~+/=:@-]{1,512}$")

PushFn = Callable[[str, str, str], Awaitable[tuple[int, str]]]
RunFn = Callable[..., Awaitable[tuple[int, str]]]


class KiloCredentialError(RuntimeError):
    """A credential step failed. The message never contains the key."""


def validate_key(key: str) -> str:
    if not isinstance(key, str) or not _SAFE_KEY.match(key):
        raise KiloCredentialError(
            "Kilo API key is empty or has characters not allowed in an env file"
        )
    return key


def render_env(key: str) -> str:
    return f"KILO_API_KEY={validate_key(key)}\n"


def _scrub(text: str, key: str) -> str:
    return (text or "").replace(key, "***")[-300:]


async def write_kilo_env(
    container: str, key: str, *, push: PushFn, run: RunFn
) -> None:
    """Install ``KILO_API_KEY=<key>`` at KILO_ENV_PATH with mode 0600.

    The directory is made 0700 first so the file is unreadable by anyone but
    root even in the instant between the push and the chmod.
    """
    body = render_env(key)
    rc, out = await run(container, ["install", "-d", "-m", "700", KILO_ENV_DIR])
    if rc != 0:
        raise KiloCredentialError(f"could not create {KILO_ENV_DIR}: {_scrub(out, key)}")
    # mkstemp creates the host-side file 0600; it is removed right after push.
    fd, tmp = tempfile.mkstemp(prefix="kilo-env-")
    try:
        with os.fdopen(fd, "w") as fh:
            fh.write(body)
        rc, out = await push(container, tmp, KILO_ENV_PATH)
    finally:
        try:
            os.unlink(tmp)
        except FileNotFoundError:
            pass
    if rc != 0:
        raise KiloCredentialError(f"could not push kilo.env (rc={rc}): {_scrub(out, key)}")
    for argv in (["chmod", "600", KILO_ENV_PATH], ["chown", "root:root", KILO_ENV_PATH]):
        rc, out = await run(container, argv)
        if rc != 0:
            raise KiloCredentialError(f"{argv[0]} on kilo.env failed: {_scrub(out, key)}")
    logger.info("kilo.env written for %s (key not logged)", container)
