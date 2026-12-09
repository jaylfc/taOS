"""Cluster-SSO wiring helpers (tsk-fmz7xa).

Small helpers so ``app.py`` does not carry the cluster-SSO wiring inline (the
file-size ratchet): the remote-session issuer factory used by the desktop SSO
socket. The store itself (``ClusterSsoStore``) is opened and registered by
``app.py`` through the store registry; this module only holds the piece of
wiring that is pure logic and does not touch ``app.state`` ordering.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any, Callable

from tinyagentos.sso_store import ClusterSsoStore

#: Re-exported so app.py can name ClusterSsoStore for the store-wiring gate's
#: name check without a second import (the device_stores.py pattern).
__all__ = ["ClusterSsoStore", "make_remote_issuer", "open_sso_store"]


def open_sso_store(data_dir: Path) -> Any:
    """Open the cluster-SSO issue store (tsk-fmz7xa).

    Schema init runs under the store registry in the app lifespan, not here;
    this only constructs the store so app.py does not carry the import and
    construction inline (the file-size ratchet).
    """
    return ClusterSsoStore(data_dir / "cluster_sso.db")


def make_remote_issuer(device_link_store: Any) -> Callable[[str, str], Any]:
    """Build the ``remote=`` issuer for the desktop SSO socket (tsk-fmz7xa).

    The issuer asks a PAIRED remote controller for a session (cluster SSO): it
    validates the url against the active peers, signs the vouch envelope and
    calls the remote's ``/api/cluster/sso/issue``. An unpaired url or a refusal
    is an error dict, never a session, so the socket can answer with a code
    instead of raising.
    """
    async def _remote_issuer(username: str, remote_url: str) -> dict:
        try:
            return await device_link_store.vouch_remote_session(username, remote_url)
        except Exception as exc:  # noqa: BLE001 - the socket answers with an error dict
            from tinyagentos.device_link import DeviceLinkAuthError
            if isinstance(exc, DeviceLinkAuthError):
                return {"error": exc.code}
            return {"error": "remote_unavailable"}

    return _remote_issuer