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
        document = yaml.safe_load(path.read_text())
        server = document.get("server", {}) if isinstance(document, dict) else None
        if not isinstance(server, dict):  # emptied or damaged: the port in use is unknown
            raise ConfigUnreadable(f"{path} does not say where the controller listens")
        host, port = bind_address(server)
        return str(host), port
    except FileNotFoundError:
        return bind_address({})
    except (OSError, ValueError, TypeError, AttributeError, yaml.YAMLError) as exc:
        raise ConfigUnreadable(f"cannot read the controller's address from {path}: {exc}") from exc


def reachable_host(host: str) -> str:
    """Where this machine reaches a controller bound to *host*. A wildcard answers on the
    loopback of its own family (``::`` may be IPv6 only), any other host only at itself."""
    return "::1" if host == "::" else "127.0.0.1" if host in WILDCARD_HOSTS else host


def _url(host: str, port: int) -> str:
    return f"http://{f'[{host}]' if ':' in host else host}:{port}"


def local_base_url(server: dict) -> str:
    """The controller's own address for its requests to itself. They carry the admin token,
    so never an address it does not listen on: another program could be there."""
    host, port = bind_address(server)
    return _url(reachable_host(str(host)), port)


def own_base_url(app_state) -> str:
    """:func:`local_base_url` as it was at the start of this app: a host or port saved in the
    settings meanwhile is not listened on before the restart."""
    started = getattr(app_state, "own_base_url", None)
    if isinstance(started, str):
        return started
    config = getattr(app_state, "config", None)
    return local_base_url(getattr(config, "server", None) or {})


def controller_url(data_dir: Path) -> str:
    """The URL a browser on this machine opens. A specific bind answers only at that address."""
    host, port = controller_endpoint(data_dir)
    return _url("localhost" if host in WILDCARD_HOSTS or host in _LOOPBACK_HOSTS else host, port)
