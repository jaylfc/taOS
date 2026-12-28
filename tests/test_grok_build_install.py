"""install_grok-build.sh for Grok Build agent containers (mirrors the kilo
installer tests: existence by framework id, version pin, syntax, no secrets,
bridge dependency, bridge.env token guard) plus the checksum pin: the
pinned grok binary is fetched from its versioned URL and refused unless its
sha256 matches the value recorded for that architecture."""
from __future__ import annotations

import os
import re
import stat
import subprocess
import textwrap
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPT = REPO_ROOT / "tinyagentos" / "scripts" / "install_grok-build.sh"
BRIDGE_DIR = REPO_ROOT / "tinyagentos" / "scripts" / "grok_build_bridge"
VERSION = "1.0.112"
SHA_X86 = "ceafd11e39f97a608b7ff467bc7830a4f2102ae5ca2465445f032c12e2233145"
SHA_ARM = "9c6df4f65f27989298260b52bc206404472b2b878b803cf094115fbac07b9d27"

_TOK = "".join(chr(c) for c in [116, 111, 107, 45, 97, 98, 99, 49, 50, 51])


def _text() -> str:
    assert SCRIPT.is_file(), f"{SCRIPT.relative_to(REPO_ROOT)} missing"
    return SCRIPT.read_text(encoding="utf-8")


def test_script_exists_for_framework_id():
    from tinyagentos.frameworks import FRAMEWORKS

    assert "grok-build" in FRAMEWORKS
    assert SCRIPT.is_file(), "the deployer looks up install_<framework>.sh"


def test_version_and_checksums_pinned():
    text = _text()
    assert re.search(rf'^GROK_CLI_VERSION="{re.escape(VERSION)}"$', text, re.M), (
        "the version is pinned (not overridable: the checksums belong to it)")
    assert SHA_X86 in text and SHA_ARM in text
    assert "https://x.ai/cli/grok-${GROK_CLI_VERSION}-linux-${arch}" in text
    assert "install.sh" not in text.replace("install_grok-build.sh", ""), (
        "the unpinned upstream install.sh is never piped to bash")


def test_bash_syntax():
    proc = subprocess.run(["bash", "-n", str(SCRIPT)], capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr


def test_no_secrets_echoed_or_written():
    text = _text()
    for pattern in (r"echo[^\n]*XAI_API_KEY", r"log[^\n]*XAI_API_KEY", r"XAI_API_KEY=[^\n]*"):
        assert not re.search(pattern, text), pattern


def test_auto_update_disabled_and_workspace_git():
    text = _text()
    assert "Environment=GROK_DISABLE_AUTOUPDATER=1" in text
    assert "/etc/profile.d/taos-grok.sh" in text, "the shell login session must not self-update either"
    assert "git -C /root/grok-work init" in text
    assert "auto_update = false" in text and "/root/.grok/config.toml" in text, (
        "the CLI's persistent switch also covers non-login shells")


def test_bridge_unit():
    text = _text()
    assert "taos-grok-build-bridge.service" in text
    assert "ExecStart=/usr/bin/python3 -m grok_build_bridge.main" in text
    assert "EnvironmentFile=-/root/.config/taos/bridge.env" in text
    assert "grok.env" not in re.sub(r"#[^\n]*", "", text.split("taos-grok-build-bridge.service <<UNIT")[1]
                                     .split("UNIT\n")[0]), "the unit never loads the xAI key"
    assert not re.search(r"^Environment=TAOS_LOCAL_TOKEN", text, re.M)
    assert "0.0.0.0" not in text


def test_httpx_installed_and_verified_before_enable():
    text = _text()
    assert re.search(r"apt-get[^\n]*install[^\n]*python3-httpx", text)
    assert re.search(r"pip3?[^\n]*--break-system-packages[^\n]*httpx", text)
    assert text.find("import httpx") < text.find("systemctl enable taos-grok-build-bridge.service")


def test_bridge_third_party_imports_covered():
    import ast
    import sys

    stdlib = set(sys.stdlib_module_names)
    local = {p.stem for p in BRIDGE_DIR.glob("*.py")} | {"kilo_identity", "tinyagentos"}
    third = set()
    for path in BRIDGE_DIR.glob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            names = []
            if isinstance(node, ast.Import):
                names = [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                names = [node.module]
            third |= {n.split(".")[0] for n in names} - stdlib - local
    assert third == {"httpx"}, third


# ---------------------------------------------------------------- functional: checksum
def _function(text: str, name: str) -> str:
    start = text.find(f"{name}() {{")
    assert start != -1, f"{name}() missing"
    end = text.find("\n}\n", start)
    return text[start:end + 3]


def _run_fetch(tmp_path: Path, payload: bytes, arch: str = "x86_64"):
    bindir = tmp_path / "fakebin"
    bindir.mkdir()
    (tmp_path / "payload").write_bytes(payload)
    curl = bindir / "curl"
    curl.write_text(f'#!/bin/bash\nout=""\nwhile [ $# -gt 0 ]; do [ "$1" = -o ] && out="$2"; shift; done\n'
                    f'echo "$@" >> {tmp_path}/curl.log\ncp {tmp_path}/payload "$out"\n')
    curl.chmod(0o755)
    text = _text()
    pins = "\n".join(line for line in text.splitlines()
                     if line.startswith(("GROK_CLI_VERSION=", "GROK_SHA256_")))
    script = ("#!/bin/bash\nset -euo pipefail\nlog() { echo \"$*\" >&2; }\n" + pins + "\n"
              + _function(text, "fetch_verified_grok") + f'\narch={arch}\nfetch_verified_grok "{tmp_path}/grok"\n')
    (tmp_path / "t.sh").write_text(script)
    env = {**os.environ, "PATH": f"{bindir}:{os.environ['PATH']}"}
    return subprocess.run(["bash", str(tmp_path / "t.sh")], capture_output=True, text=True, env=env, timeout=30)


def test_checksum_mismatch_is_refused(tmp_path):
    proc = _run_fetch(tmp_path, b"not the real grok binary")
    assert proc.returncode != 0
    assert not (tmp_path / "grok").exists(), "a binary that fails the checksum is never installed"


def test_unknown_arch_is_refused(tmp_path):
    proc = _run_fetch(tmp_path, b"x", arch="riscv64")
    assert proc.returncode != 0


# ---------------------------------------------------------------- functional: bridge.env
def _bridge_env_block() -> str:
    text = _text()
    start = text.find("# The bridge unit reads the bus identity")
    end_anchor = "chmod 600 /root/.config/taos/bridge.env"
    end = text.find(end_anchor, start)
    assert start != -1 and end != -1, "bridge.env write block anchors missing"
    return textwrap.dedent(text[start:end + len(end_anchor)])


def _run_bridge_env(tmp_path: Path, env: dict):
    root = tmp_path / "root" / ".config"
    root.mkdir(parents=True, exist_ok=True)
    block = _bridge_env_block().replace("/root/.config/taos", str(root / "taos"))
    (tmp_path / "b.sh").write_text("#!/bin/bash\nset -euo pipefail\nlog() { echo \"$*\" >&2; }\n" + block + "\n")
    run_env = {k: v for k, v in os.environ.items()
               if k not in ("TAOS_LOCAL_TOKEN", "TAOS_AGENT_TOKEN", "TAOS_AGENT_CANONICAL_ID")}
    run_env.update(env)
    return subprocess.run(["bash", str(tmp_path / "b.sh")], capture_output=True, text=True,
                          env=run_env, timeout=30)


@pytest.mark.parametrize("env", [{}, {"TAOS_LOCAL_TOKEN": ""}])
def test_bridge_env_write_fails_without_local_token(tmp_path, env):
    proc = _run_bridge_env(tmp_path, env)
    assert proc.returncode != 0
    assert not (tmp_path / "root" / ".config" / "taos" / "bridge.env").exists()


def test_bridge_env_write_writes_exact_token_line(tmp_path):
    proc = _run_bridge_env(tmp_path, {"TAOS_LOCAL_TOKEN": _TOK, "TAOS_AGENT_CANONICAL_ID": "agent-1"})
    assert proc.returncode == 0, proc.stderr
    f = tmp_path / "root" / ".config" / "taos" / "bridge.env"
    assert "TAOS_LOCAL_TOKEN=" + _TOK in f.read_text().splitlines()
    assert stat.S_IMODE(f.stat().st_mode) == 0o600
