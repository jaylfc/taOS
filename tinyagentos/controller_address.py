"""The address the controller binds: one rule for every entry point.

``python -m tinyagentos``, ``taos`` and ``create_app()`` bind it, ``taos-gui``
opens it and ``taos reset`` probes it before it deletes account files, so all
of them must agree.
"""
from __future__ import annotations

import os
from pathlib import Path

DEFAULT_HOST, DEFAULT_PORT = "0.0.0.0", 6969
WILDCARD_HOSTS = ("", "0.0.0.0", "::")
_LOOPBACK_HOSTS = ("localhost", "127.0.0.1", "::1")


class ConfigUnreadable(Exception):
    """config.yaml exists but does not say where the controller listens."""


def bind_address(server: dict) -> tuple[str, int]:
    """``TAOS_HOST`` / ``TAOS_PORT`` win, else the config's ``server`` section. With
    only ``TAOS_PORT`` set the host is 127.0.0.1. An empty variable counts as unset."""
    env_host, env_port = os.environ.get("TAOS_HOST"), os.environ.get("TAOS_PORT")
    host = env_host or ("127.0.0.1" if env_port else server.get("host", DEFAULT_HOST))
    return host, int(env_port or server.get("port", DEFAULT_PORT))


def controller_endpoint(data_dir: Path) -> tuple[str, int]:
    """The bind address read from the data dir's config.yaml. A missing file means the
    defaults; one that cannot be read or parsed raises ``ConfigUnreadable``. Read-only:
    ``load_config`` may rewrite config.yaml, which a safety probe must never do."""
    if os.environ.get("TAOS_PORT"):  # host and port are both known without the file
        return bind_address({})
    import yaml

    path = data_dir / "config.yaml"
    try:
        host, port = bind_address((yaml.safe_load(path.read_text()) or {}).get("server") or {})
        return str(host), port
    except FileNotFoundError:
        return bind_address({})
    except (OSError, ValueError, TypeError, AttributeError, yaml.YAMLError) as exc:
        raise ConfigUnreadable(f"cannot read the controller's address from {path}: {exc}") from exc


def controller_url(data_dir: Path) -> str:
    """The URL a browser on this machine opens. A specific bind answers only at that address."""
    host, port = controller_endpoint(data_dir)
    if host in WILDCARD_HOSTS or host in _LOOPBACK_HOSTS:
        host = "localhost"
    return f"http://{f'[{host}]' if ':' in host else host}:{port}"
