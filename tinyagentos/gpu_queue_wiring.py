"""Wiring a Store-installed GPU app into the GPU queue.

When a manifest declares a ``gpu_queue`` block, installing the app provisions
the engine-ctl sidecar headlessly: the comfy-ctl bearer token (mode 0600) plus
the sidecar's env file and a systemd unit for the app group are written, the
token is stored as a controller secret, a ``gpu_engines`` config entry
(``url``, ``ctl_url``, ``ctl_token_secret``, ``gpu``) is registered and a
placement row pins the engine to the granted card. Uninstall reverses all of
it.

The sidecar itself (``tinyagentos/engine_ctl/comfy_ctl.py``) runs inside the
app's group with ComfyUI's venv python and reads the token file here; this
module provisions the sidecar files and the controller-side state the queue
needs so a Store install needs no first-run window and no manual steps on the
live box. Starting the unit inside the app group is delegated to the group's
own init; here we write the unit/env files and attempt a best-effort
``systemctl enable --now`` which never fails the install.
"""
from __future__ import annotations

import logging
import os
import secrets as _secrets
import subprocess
from pathlib import Path
from typing import Any

from tinyagentos.config import save_config_locked

logger = logging.getLogger(__name__)

CTL_SECRET_CATEGORY = "tokens"
CTL_DIR_NAME = "comfy-ctl"
DEFAULT_ENGINE_PORT = 8188
DEFAULT_CTL_PORT = 30189

CTL_SCRIPT = Path(__file__).resolve().parent.parent / "engine_ctl" / "comfy_ctl.py"


def _ctl_secret_name(app_id: str) -> str:
    return f"comfy-ctl-{app_id}"


def _gpu_queue_block(manifest: Any) -> dict[str, Any] | None:
    """The manifest's ``gpu_queue`` block, or None when it declares no queue engine."""
    block = getattr(manifest, "gpu_queue", None)
    return block if isinstance(block, dict) else None


def _ctl_dir(app) -> Path:
    return app.state.data_dir / CTL_DIR_NAME


def _ctl_token_file(app, app_id: str) -> Path:
    """Where the sidecar's bearer token is written (mode 0600)."""
    return _ctl_dir(app) / f"{app_id}.token"


def _ctl_env_file(app, app_id: str) -> Path:
    return _ctl_dir(app) / f"{app_id}.env"


def _ctl_unit_file(app, app_id: str) -> Path:
    return _ctl_dir(app) / f"comfy-ctl@{app_id}.service"


async def wire_install(app, manifest: Any, app_id: str, card: str) -> dict[str, Any]:
    """Wire a freshly installed app into the GPU queue.

    ``card`` is the granted GPU card the engine is pinned to; there is no
    default -- an install that declares a ``gpu_queue`` block must carry the
    granted card, otherwise nothing is wired to a wrong card.

    Generates the ctl bearer token (written mode 0600), provisions the
    comfy-ctl sidecar's env file and systemd unit for the app group, stores
    the token via the controller secrets API, registers a ``gpu_engines``
    config entry and pins a placement row for the engine to *card*.
    Returns what was wired (empty when the manifest declares no queue engine).
    """
    block = _gpu_queue_block(manifest)
    if not block:
        return {"wired": False}

    kind = str(block.get("kind", "comfyui"))
    try:
        port = int(block.get("port", DEFAULT_ENGINE_PORT))
    except (TypeError, ValueError):
        port = DEFAULT_ENGINE_PORT
    ctl = block.get("ctl") or {}
    try:
        ctl_port = int(ctl.get("port", DEFAULT_CTL_PORT))
    except (TypeError, ValueError):
        ctl_port = DEFAULT_CTL_PORT

    token = _secrets.token_urlsafe(32)
    secret_name = _ctl_secret_name(app_id)

    await app.state.secrets.add(
        name=secret_name,
        value=token,
        category=CTL_SECRET_CATEGORY,
        description=f"comfy-ctl bearer token for {app_id}",
        write_once=True,
    )

    # Token file the sidecar reads; mode 0600, same contract comfy_ctl.read_token enforces.
    token_file = _ctl_token_file(app, app_id)
    ctl_dir = _ctl_dir(app)
    ctl_dir.mkdir(parents=True, exist_ok=True)
    token_file.write_text(token, encoding="utf-8")
    try:
        os.chmod(token_file, 0o600)
    except OSError:  # noqa: BLE001
        logger.warning("gpu_queue_wiring: could not chmod token file %s", token_file)

    # Sidecar provisioning for the app group: env file + systemd unit, so the
    # group can run comfy-ctl headlessly with no first-run window.
    _provision_sidecar(ctl_dir, app_id, port, ctl_port, token_file)

    config = app.state.config
    engines = [dict(e) for e in (config.server.get("gpu_engines") or [])]
    engines = [e for e in engines if e.get("name") != app_id]
    engines.append(
        {
            "name": app_id,
            "kind": kind,
            "url": f"http://127.0.0.1:{port}",
            "ctl_url": f"http://127.0.0.1:{ctl_port}",
            "ctl_token_secret": secret_name,
            "gpu": str(card),
        }
    )
    config.server["gpu_engines"] = engines
    await save_config_locked(config, app.state.config_path)

    await app.state.gpu_placement_store.set("engine", app_id, gpus=[card])

    return {
        "wired": True,
        "app_id": app_id,
        "secret_name": secret_name,
        "token": token,
        "token_file": str(token_file),
        "ctl_url": f"http://127.0.0.1:{ctl_port}",
        "engine_url": f"http://127.0.0.1:{port}",
        "card": str(card),
    }


def _provision_sidecar(ctl_dir: Path, app_id: str, port: int, ctl_port: int, token_file: Path) -> None:
    """Write the comfy-ctl env file and systemd unit for the app group."""
    env_file = ctl_dir / f"{app_id}.env"
    env_file.write_text(
        f"COMFY_CTL_TOKEN_FILE={token_file}\n"
        f"COMFY_CTL_LISTEN_PORT={ctl_port}\n"
        f"COMFY_CTL_COMFY_PORT={port}\n",
        encoding="utf-8",
    )
    try:
        os.chmod(env_file, 0o600)
    except OSError:  # noqa: BLE001
        logger.warning("gpu_queue_wiring: could not chmod env file %s", env_file)

    unit_file = ctl_dir / f"comfy-ctl@{app_id}.service"
    unit_file.write_text(
        "[Unit]\n"
        f"Description=comfy-ctl sidecar for {app_id} (GPU queue engine-ctl)\n"
        "After=network.target\n\n"
        "[Service]\n"
        "Type=simple\n"
        f"EnvironmentFile={env_file}\n"
        f"ExecStart={CTL_SCRIPT} --token-file ${{COMFY_CTL_TOKEN_FILE}} "
        f"--listen-port ${{COMFY_CTL_LISTEN_PORT}} --comfy-port ${{COMFY_CTL_COMFY_PORT}}\n"
        "Restart=on-failure\n\n"
        "[Install]\n"
        "WantedBy=multi-user.target\n",
        encoding="utf-8",
    )

    # Best effort: the group's own init owns starting the unit; never fail the
    # install because systemd isn't available or the unit can't be enabled here.
    try:
        subprocess.run(
            ["systemctl", "enable", "--now", f"comfy-ctl@{app_id}.service"],
            capture_output=True,
            timeout=5,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):  # noqa: BLE001
        logger.warning("gpu_queue_wiring: could not enable comfy-ctl unit for %s", app_id)


async def wire_uninstall(app, app_id: str) -> dict[str, Any]:
    """Reverse ``wire_install``: drop the secret, config entry, sidecar files and placement."""
    secret_name = _ctl_secret_name(app_id)
    try:
        await app.state.secrets.delete(secret_name, force=True)
    except Exception:  # noqa: BLE001
        logger.exception("gpu_queue_wiring: could not delete ctl token for %s", app_id)

    config = app.state.config
    engines = [dict(e) for e in (config.server.get("gpu_engines") or [])]
    before = len(engines)
    engines = [e for e in engines if e.get("name") != app_id]
    if len(engines) != before:
        config.server["gpu_engines"] = engines
        await save_config_locked(config, app.state.config_path)

    for path in (_ctl_token_file(app, app_id), _ctl_env_file(app, app_id), _ctl_unit_file(app, app_id)):
        try:
            path.unlink(missing_ok=True)
        except OSError:  # noqa: BLE001
            logger.warning("gpu_queue_wiring: could not remove %s", path)

    try:
        subprocess.run(
            ["systemctl", "disable", "--now", f"comfy-ctl@{app_id}.service"],
            capture_output=True,
            timeout=5,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):  # noqa: BLE001
        logger.warning("gpu_queue_wiring: could not disable comfy-ctl unit for %s", app_id)

    await app.state.gpu_placement_store.delete("engine", app_id)
    return {"unwired": True, "app_id": app_id}
