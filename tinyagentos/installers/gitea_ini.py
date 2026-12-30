"""Gitea app.ini rendering for the LXC installer.

Extracted from ``tinyagentos/installers/lxc_installer.py`` to keep the
installer under the file-size ratchet.  Self-contained: only renders the
Gitea configuration file with a proxy-aware ROOT_URL.
"""
from __future__ import annotations

import secrets

_APP_INI_TEMPLATE = """\
[server]
HTTP_PORT = 3000
ROOT_URL = {root_url}
SSH_PORT = 2222

[database]
DB_TYPE = sqlite3
PATH = /home/git/gitea.db

[security]
INSTALL_LOCK = true
SECRET_KEY = {secret_key}
INTERNAL_TOKEN = {internal_token}

[service]
DISABLE_REGISTRATION = true
"""


def _render_app_ini(app_id: str = "gitea-lxc") -> str:
    """Render app.ini with proxy-aware ROOT_URL.

    Gitea uses ROOT_URL to build absolute URLs for avatars, clone URLs, and
    redirect targets. Hardcoding http://localhost:3000/ breaks any request
    routed through the controller proxy at /apps/{app_id}/ — the browser
    would be sent back to localhost:3000 which isn't reachable.

    Setting ROOT_URL to /apps/{app_id}/ makes Gitea emit relative-to-root
    URLs that the controller proxy will correctly re-route to the container.
    """
    return _APP_INI_TEMPLATE.format(
        secret_key=secrets.token_hex(32),
        internal_token=secrets.token_hex(32),
        root_url=f"/apps/{app_id}/",
    )
