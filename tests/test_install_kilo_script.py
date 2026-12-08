"""Card tsk-qf-kilo-install-httpx: install_kilo.sh must install the bridge's
Python dependency and must not leak the local token into the unit file.

Every fresh Kilo agent's taos-kilo-bridge.service crash-looped with
"ModuleNotFoundError: No module named 'httpx'" (kilo_bridge imports httpx
in kilo_client.py and taos_client.py) because the installer never installed
it, and the bridge unit embedded TAOS_LOCAL_TOKEN in an Environment= line
so `systemctl cat` printed the token. These tests pin both fixes.
"""

import re
import subprocess
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
INSTALL_KILO = REPO_ROOT / "tinyagentos" / "scripts" / "install_kilo.sh"
BRIDGE_DIR = REPO_ROOT / "tinyagentos" / "scripts" / "kilo_bridge"


def _script_text():
    assert INSTALL_KILO.is_file(), f"{INSTALL_KILO} missing"
    return INSTALL_KILO.read_text(encoding="utf-8")


def test_install_script_installs_python3_httpx_via_apt():
    """The bridge needs httpx; apt python3-httpx is the primary path."""
    text = _script_text()
    assert re.search(r"apt-get[^\n]*install[^\n]*python3-httpx", text), (
        "install_kilo.sh never installs python3-httpx; every fresh Kilo "
        "agent's bridge crash-loops with ModuleNotFoundError: httpx"
    )


def test_install_script_has_pip_httpx_fallback():
    """When apt has no candidate, pip httpx with --break-system-packages."""
    text = _script_text()
    assert re.search(r"pip3?[^\n]*--break-system-packages[^\n]*httpx", text), (
        "no pip --break-system-packages httpx fallback in install_kilo.sh"
    )


def test_import_httpx_verified_before_enabling_bridge():
    """python3 -c 'import httpx' must run before systemctl enable of the bridge."""
    text = _script_text()
    verify = text.find("import httpx")
    assert verify != -1, (
        "installer never verifies the httpx import; a failed dependency "
        "install would silently ship a crash-looping bridge"
    )
    enable = text.find("systemctl enable taos-kilo-bridge.service")
    assert enable != -1, "bridge enable line missing"
    assert verify < enable, (
        "the httpx import check must happen before enabling "
        "taos-kilo-bridge.service, not after"
    )


def test_unit_has_no_local_token_in_environment_line():
    """TAOS_LOCAL_TOKEN must come from the 600 EnvironmentFile, not Environment=."""
    text = _script_text()
    assert not re.search(r"^Environment=TAOS_LOCAL_TOKEN", text, re.M), (
        "TAOS_LOCAL_TOKEN is embedded in an Environment= line; "
        "`systemctl cat` prints the token to anyone with read access"
    )
    assert "EnvironmentFile=-/root/.config/taos/bridge.env" in text, (
        "the bridge unit must read bridge.env (the 0600 env file)"
    )
    assert re.search(r"chmod 600[^\n]*bridge\.env", text), (
        "bridge.env must be chmod 600"
    )


def test_bridge_env_file_written_with_local_token():
    """The token moves INTO the 0600 env file (still required at install)."""
    text = _script_text()
    write_block = text
    assert re.search(r"bridge\.env", write_block), "bridge.env never written"
    assert "TAOS_LOCAL_TOKEN" in text, (
        "TAOS_LOCAL_TOKEN must still be required (now via bridge.env)"
    )


def test_all_bridge_third_party_imports_covered():
    """Every non-stdlib import in kilo_bridge/*.py must be installable by the script.

    Guards against the next crash-loop: if a bridge module grows a new
    third-party import, this test fails until the installer covers it.
    """
    import ast
    import sys as _sys

    stdlib = set(getattr(_sys, "stdlib_module_names", ()))
    # Local code: module files in kilo_bridge/ plus sibling packages
    # (kilo_identity/ lives beside kilo_bridge/ on PYTHONPATH=/opt/taos).
    local = {p.stem for p in BRIDGE_DIR.glob("*.py")}
    local |= {p.name for p in BRIDGE_DIR.parent.iterdir() if p.is_dir() and not p.name.startswith((".", "__"))}
    third_party = set()
    for path in sorted(BRIDGE_DIR.glob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    top = alias.name.split(".")[0]
                    if top not in stdlib and top not in local:
                        third_party.add(top)
            elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                top = node.module.split(".")[0]
                if top not in stdlib and top not in local:
                    third_party.add(top)
    assert third_party, "no third-party imports found in kilo_bridge (test is stale?)"

    text = _script_text()
    apt_pkgs = {
        "httpx": "python3-httpx",
    }
    for mod in sorted(third_party):
        covered = re.search(rf"\b{re.escape(mod)}\b", text)
        assert covered, (
            f"kilo_bridge imports third-party module {mod!r} but "
            "install_kilo.sh never mentions it (apt package or pip name); "
            "the bridge would crash-loop on a fresh container"
        )
        pkg = apt_pkgs.get(mod)
        if pkg:
            assert re.search(rf"apt-get[^\n]*{re.escape(pkg)}", text), (
                f"{pkg} (for module {mod}) missing from the apt install line"
            )