"""Write an agent's ``ssh-keys`` secrets into its container as ``~/.ssh`` files."""
from __future__ import annotations

import logging
import os
import re
import tempfile

logger = logging.getLogger("tinyagentos.deployer")

# An SSH-key secret name becomes a filename under ~/.ssh on deploy, so it must
# be a plain safe filename: no path separators, no "..", no traversal. Names
# that do not match are skipped rather than written outside ~/.ssh.
_SAFE_SSH_KEY_NAME = re.compile(r"^[A-Za-z0-9._-]+$")


async def materialize_ssh_keys(agent_name: str, container_name: str, secrets: list[dict], *, push, run) -> None:
    """``push`` / ``run`` are the deployer's ``push_file`` / ``exec_in_container``."""
    # Ensure ~/.ssh exists and has the right permissions.
    code, output = await run(
        container_name,
        ["bash", "-c", "mkdir -p /root/.ssh && chmod 700 /root/.ssh"],
    )
    if code != 0:
        logger.warning("Deploy %s: failed to create ~/.ssh: %s", agent_name, output)
    for _sk in secrets:
        _sk_name = _sk["name"]
        _sk_value = _sk["value"]
        # Guard against path traversal: the secret name becomes a file
        # name under ~/.ssh, so reject anything that is not a plain safe
        # filename (no slashes, no "..", no leading-dot escapes). A name
        # like "../authorized_keys" must never write outside ~/.ssh.
        if not _SAFE_SSH_KEY_NAME.match(_sk_name) or _sk_name in (".", ".."):
            logger.warning(
                "Deploy %s: skipping SSH key with unsafe name %r",
                agent_name, _sk_name,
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
            _push_rc, _push_out = await push(container_name, _tmp_key_path, _dest)
        finally:
            os.unlink(_tmp_key_path)
        if _push_rc != 0:
            logger.warning(
                "Deploy %s: failed to push SSH key %r (rc=%s): %s",
                agent_name, _sk_name, _push_rc, _push_out[-200:],
            )
            continue
        code, output = await run(
            container_name, ["chmod", "600", _dest]
        )
        if code != 0:
            logger.warning(
                "Deploy %s: failed to chmod 600 on %s: %s",
                agent_name, _dest, output,
            )
        else:
            logger.info("Deploy %s: materialized SSH key %r at %s", agent_name, _sk_name, _dest)
