"""Register a hosted MCP endpoint. Nothing is downloaded or started."""

from __future__ import annotations

from ipaddress import ip_address
from urllib.parse import urlparse

from tinyagentos.installers.base import AppInstaller

_TRANSPORTS = {"sse", "http", "streamable-http"}
_BLOCKED_HOSTS = {"localhost", "metadata.google.internal"}


def _blocked_ip(ip) -> bool:
    mapped = getattr(ip, "ipv4_mapped", None)
    if mapped is not None:
        ip = mapped
    return bool(
        ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_reserved
        or ip.is_unspecified
        or ip.is_multicast
        or not ip.is_global
    )


def validate_remote_url(url: str) -> str | None:
    """Return an error string when url is not a public https endpoint."""
    if not isinstance(url, str) or not url.strip():
        return "remote install requires an https url"
    try:
        parsed = urlparse(url.strip())
    except ValueError:
        return "remote url is not valid"
    if parsed.scheme != "https":
        return "remote install requires an https url"
    if parsed.username or parsed.password:
        return "remote url must not include credentials"
    host = parsed.hostname
    if not host:
        return "remote url requires a hostname"
    lowered = host.lower().rstrip(".")
    if lowered in _BLOCKED_HOSTS:
        return "remote url must be a public https endpoint"
    try:
        ip = ip_address(lowered)
    except ValueError:
        return None
    if _blocked_ip(ip):
        return "remote url must be a public https endpoint"
    return None


class RemoteInstaller(AppInstaller):
    def __init__(self, **kwargs):
        # A hosted endpoint has no app directory. Extra kwargs are ignored so
        # the Store can pass the same apps_dir it uses for local installers.
        return None

    async def install(self, app_id: str, install_config: dict, **kwargs) -> dict:
        if not isinstance(install_config, dict):
            return {"success": False, "error": "remote install config must be a mapping", "status_code": 400}
        url = install_config.get("url")
        error = validate_remote_url(url if isinstance(url, str) else "")
        if error:
            return {"success": False, "error": error, "status_code": 400}
        transport = install_config.get("transport") or "streamable-http"
        if transport not in _TRANSPORTS:
            return {
                "success": False,
                "error": f"unsupported remote transport {transport!r}",
                "status_code": 400,
            }
        cleaned = url.strip()
        return {
            "success": True,
            "method": "remote",
            "transport": transport,
            "mcp_config": {"source": "store", "url": cleaned, "transport": transport},
        }

    async def uninstall(self, app_id: str) -> dict:
        return {"success": True}
