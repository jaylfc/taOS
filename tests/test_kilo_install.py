"""Card tsk-yz4vfs: install_kilo.sh for Kilo-framework agent containers.

The deployer picks up tinyagentos/scripts/install_<framework>.sh when it
exists; framework "kilo" already exists in tinyagentos/frameworks.py but had
no installer, so a Kilo agent container got nothing. These tests pin the
script's existence, version pin, loopback-only service unit, bash syntax, and
the no-secrets rule.
"""

import re
import subprocess
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
INSTALL_KILO = REPO_ROOT / "tinyagentos" / "scripts" / "install_kilo.sh"


def test_kilo_install_script_exists_for_framework():
    """The deployer picks the script by name; framework kilo must exist."""
    assert INSTALL_KILO.is_file(), (
        f"{INSTALL_KILO.relative_to(REPO_ROOT)} missing: deployer would run "
        "the generic pip path and install nothing for framework kilo"
    )
    from tinyagentos.frameworks import FRAMEWORKS

    assert "kilo" in FRAMEWORKS, "framework id 'kilo' missing from FRAMEWORKS"


def test_kilo_install_pins_version():
    """@kilocode/cli must be pinned, default KILO_CLI_VERSION=7.8.40."""
    text = INSTALL_KILO.read_text(encoding="utf-8")
    match = re.search(r'KILO_CLI_VERSION="\$\{KILO_CLI_VERSION:-([^}]+)\}"', text)
    assert match, "KILO_CLI_VERSION default not found in install_kilo.sh"
    assert match.group(1) == "7.8.40", (
        f"KILO_CLI_VERSION default is {match.group(1)!r}, expected 7.8.40"
    )
    assert "@kilocode/cli@${KILO_CLI_VERSION}" in text, (
        "npm global install must use the pinned @kilocode/cli version"
    )


def test_kilo_serve_unit_loopback_only():
    """kilo-serve.service must bind loopback only and never a key."""
    text = INSTALL_KILO.read_text(encoding="utf-8")
    assert "kilo-serve.service" in text, "kilo-serve.service unit missing"
    assert "kilo serve --port 5899 --hostname 127.0.0.1" in text, (
        "ExecStart must be kilo serve --port 5899 --hostname 127.0.0.1"
    )
    assert "0.0.0.0" not in text, "installer must never bind 0.0.0.0"
    assert "StandardInput=null" in text, "StandardInput=null missing (kilo needs a closed stdin)"
    assert "WorkingDirectory=/root/kilo-work" in text, (
        "kilo-serve.service must run in the git-initialised workspace"
    )
    assert "Restart=on-failure" in text, "Restart=on-failure missing"
    assert "EnvironmentFile=-/root/.config/taos/kilo.env" in text, (
        "EnvironmentFile=-/root/.config/taos/kilo.env missing (file may be absent)"
    )


def test_kilo_install_bash_syntax():
    """bash -n must pass on the installer."""
    assert INSTALL_KILO.is_file(), "install_kilo.sh missing"
    proc = subprocess.run(
        ["bash", "-n", str(INSTALL_KILO)], capture_output=True, text=True
    )
    assert proc.returncode == 0, f"bash -n failed: {proc.stderr.strip()}"


def test_kilo_install_no_secrets_echoed():
    """The installer must never echo, log, or write the Kilo API key."""
    text = INSTALL_KILO.read_text(encoding="utf-8")
    for pattern in (
        r"echo[^\n]*KILO_API_KEY",
        r"log[^\n]*KILO_API_KEY",
        r"KILO_API_KEY=[^\n]*",
    ):
        assert not re.search(pattern, text), (
            f"install_kilo.sh references or prints a key: {pattern!r}"
        )
