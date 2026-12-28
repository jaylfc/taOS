"""The installer's success summary must print a LAN-reachable URL.

`hostname -I` lists every up interface in kernel order, so on a host with
Docker or Incus it can print a bridge address (docker0 / incusbr0) that no
other machine can reach. `_detect_primary_ip` prefers the source address of
the default route, then the first non-bridge address, then the hostname.
"""

from __future__ import annotations

import os
import re
import subprocess
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPT = REPO_ROOT / "scripts" / "install-server.sh"


def _extract_function() -> str:
    text = SCRIPT.read_text()
    m = re.search(r"^_detect_primary_ip\(\)\s*\{", text, re.MULTILINE)
    assert m, "_detect_primary_ip() not found in install-server.sh"
    start = m.start()
    depth = 0
    i = m.end() - 1
    while i < len(text):
        c = text[i]
        if c == "{":
            depth += 1
        elif c == "}":
            depth -= 1
            if depth == 0:
                return text[start : i + 1]
        i += 1
    raise AssertionError("could not find matching closing brace of _detect_primary_ip()")


def _run(tmp_path: Path, ip_script: str, hostname_script: str) -> str:
    bindir = tmp_path / "bin"
    bindir.mkdir()
    ip = bindir / "ip"
    ip.write_text("#!/usr/bin/env bash\n" + ip_script)
    ip.chmod(0o755)
    hostname = bindir / "hostname"
    hostname.write_text("#!/usr/bin/env bash\n" + hostname_script)
    hostname.chmod(0o755)
    wrapper = tmp_path / "wrapper.sh"
    wrapper.write_text(
        "#!/usr/bin/env bash\n"
        "set -u\n"
        + _extract_function()
        + "\n_detect_primary_ip\n"
    )
    wrapper.chmod(0o755)
    env = dict(os.environ)
    env["PATH"] = f"{bindir}:{env['PATH']}"
    out = subprocess.run(
        [str(wrapper)], capture_output=True, text=True, timeout=15, env=env, check=True
    )
    return out.stdout.strip()


@pytest.mark.skipif(os.name != "posix", reason="bash-only test")
def test_prefers_default_route_source_address(tmp_path: Path) -> None:
    ip = (
        'if [[ "$*" == *"route get"* ]]; then\n'
        '  echo "1.1.1.1 via 10.0.0.1 dev eth0 src 192.168.1.50 uid 0"\n'
        "  echo '    cache'\n"
        "  exit 0\n"
        "fi\n"
        "exit 1\n"
    )
    hostname = (
        'if [[ "$*" == *"-I"* ]]; then echo "10.111.223.1 192.168.1.50"; else echo router; fi\n'
    )
    assert _run(tmp_path, ip, hostname) == "192.168.1.50"


@pytest.mark.skipif(os.name != "posix", reason="bash-only test")
def test_skips_bridge_interfaces_when_no_default_route(tmp_path: Path) -> None:
    ip = (
        "if [[ \"$*\" == *\"route get\"* ]]; then exit 1; fi\n"
        "if [[ \"$*\" == *\"-o -4 addr show\"* || \"$*\" == *\"-o -4\"* ]]; then\n"
        '  echo "2: incusbr0    inet 10.111.223.1/24 scope global incusbr0"\n'
        '  echo "3: docker0     inet 172.17.0.1/16 scope global docker0"\n'
        '  echo "4: eth0        inet 192.168.1.50/24 scope global eth0"\n'
        "  exit 0\n"
        "fi\n"
        "exit 1\n"
    )
    hostname = (
        'if [[ "$*" == *"-I"* ]]; then echo "10.111.223.1 172.17.0.1 192.168.1.50"; else echo router; fi\n'
    )
    assert _run(tmp_path, ip, hostname) == "192.168.1.50"


@pytest.mark.skipif(os.name != "posix", reason="bash-only test")
def test_falls_back_to_hostname_when_no_address_is_found(tmp_path: Path) -> None:
    ip = "exit 1\n"
    hostname = (
        'if [[ "$*" == *"-I"* ]]; then exit 1; else echo router; fi\n'
    )
    assert _run(tmp_path, ip, hostname) == "router"
