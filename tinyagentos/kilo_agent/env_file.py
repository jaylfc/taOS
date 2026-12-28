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


async def write_env_file(
    container: str, *, path: str, var: str, key: str, push: PushFn, run: RunFn,
    error: type[Exception] = KiloCredentialError,
) -> None:
    """Install ``<var>=<key>`` at *path* with mode 0600 (shared by the Kilo and
    Grok Build agents). The directory is made 0700 first so the file is
    unreadable by anyone but root even in the instant between the push and
    the chmod. Error messages never contain the key."""
    try:
        validate_key(key)
    except KiloCredentialError as exc:
        raise error(str(exc).replace("Kilo API key", "API key")) from None
    body = f"{var}={key}\n"
    name = Path(path).name
    directory = str(Path(path).parent)
    staged = f"{directory}/.{name}.new"
    rc, out = await run(container, ["install", "-d", "-m", "700", directory])
    if rc != 0:
        raise error(f"could not create {directory}: {_scrub(out, key)}")
    # The file is staged beside the target, locked down, then renamed over it
    # in one step: a reader never sees an empty or partial file, and a failed
    # step leaves the previous file untouched. mkstemp makes the host-side
    # file 0600; it is removed right after the push.
    fd, tmp = tempfile.mkstemp(prefix=f"{name}-")
    try:
        with os.fdopen(fd, "w") as fh:
            fh.write(body)
        rc, out = await push(container, tmp, staged)
    finally:
        try:
            os.unlink(tmp)
        except FileNotFoundError:
            pass
    failure = f"could not push {name} (rc={rc}): {_scrub(out, key)}" if rc != 0 else None
    for argv in (["chmod", "600", staged], ["chown", "root:root", staged],
                 ["mv", "-f", staged, path]):
        if failure:
            break
        rc, out = await run(container, argv)
        if rc != 0:
            failure = f"{argv[0]} on {name} failed: {_scrub(out, key)}"
    if failure:
        await run(container, ["rm", "-f", staged])
        raise error(failure)
    logger.info("%s written for %s (key not logged)", name, container)


async def write_kilo_env(
    container: str, key: str, *, push: PushFn, run: RunFn
) -> None:
    """Install ``KILO_API_KEY=<key>`` at KILO_ENV_PATH with mode 0600."""
    render_env(key)  # validates; the Kilo error message is kept as is
    await write_env_file(container, path=KILO_ENV_PATH, var="KILO_API_KEY", key=key,
                         push=push, run=run)
