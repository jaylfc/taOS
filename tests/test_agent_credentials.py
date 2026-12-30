"""The new token and key of a restored agent reach the files its services read."""
from __future__ import annotations

import asyncio
import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from tinyagentos.agent_credentials import REFRESH

REPO = Path(__file__).resolve().parents[1]
NAMES = ("TAOS_LOCAL_TOKEN", "LITELLM_API_KEY", "OPENAI_API_KEY")
OLD_TOKEN, OLD_KEY = "old-token_1", "sk-taos-old_key-1"
NEW = {"TAOS_LOCAL_TOKEN": "new-token_2", "LITELLM_API_KEY": "sk-taos-new_2", "OPENAI_API_KEY": "sk-taos-new_2"}
FILES = re.compile(r"cat > (/\S+) <<-?(['\"]?)(\w+)['\"]?[^\n]*\n(.*?)\n\s*\3\b", re.S)
PRINTED = re.compile(r"printf '([^']*TAOS_LOCAL_TOKEN=[^']*)'")

INSTALLERS = [
    p for p in sorted([*REPO.glob("tinyagentos/scripts/install_*.sh"), *REPO.glob("app-catalog/agents/*/scripts/install*.sh")])
    if any(f"{name}=" in line and not line.lstrip().startswith("#")
           for name in NAMES for line in p.read_text().splitlines())
]


def _values(text: str) -> str:
    """What the installer's shell makes of its variables."""
    for var in ("LOCAL_TOKEN", "TAOS_LOCAL_TOKEN"):
        text = re.sub(r"(?<!\\)(\$\{%s(:-[^}]*)?\}|\$%s\b)" % (var, var), OLD_TOKEN, text)
    for var in ("LLM_KEY", "LITELLM_API_KEY", "OPENAI_API_KEY"):
        text = re.sub(r"(?<!\\)(\$\{%s(:-[^}]*)?\}|\$%s\b)" % (var, var), OLD_KEY, text)
    return text


def _run(root: Path, tmp_path: Path, *, reload_fails: bool = False, restart_fails: bool = False, **env) -> tuple[int, str]:
    tools = tmp_path / "bin"
    tools.mkdir(exist_ok=True)
    log = tmp_path / "systemctl.log"
    log.write_text("")
    tool = tools / "systemctl"
    tool.write_text(
        f'#!/bin/sh\necho "$@" >> {log}\n'
        + ('[ "$1" = daemon-reload ] && exit 1\n' if reload_fails else "")
        + ('[ "$1" = restart ] && exit 1\n' if restart_fails else "")
        + "exit 0\n"
    )
    tool.chmod(0o755)
    if reload_fails:
        (tools / "sleep").write_text("#!/bin/sh\n")
        (tools / "sleep").chmod(0o755)
    elif (tools / "sleep").exists():
        (tools / "sleep").unlink()
    done = subprocess.run(
        ["sh", "-c", REFRESH], capture_output=True, text=True, timeout=60,
        env={"PATH": f"{tools}:{os.environ['PATH']}", "TAOS_TEST_ROOT": str(root), **(env or NEW)},
    )
    return done.returncode, log.read_text()


def _unit(root: Path, name: str, text: str) -> Path:
    path = root / "etc/systemd/system" / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    return path


@pytest.mark.parametrize("script", INSTALLERS, ids=lambda p: f"{p.parent.parent.name}-{p.stem}")
def test_every_installer_is_covered(script, tmp_path):
    """A new installer that keeps its credentials elsewhere fails here."""
    text = script.read_text()
    root = tmp_path / "root"
    for path, quoted, _tag, body in FILES.findall(text):
        target = root / path.lstrip("/")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text((body if quoted else _values(body)) + "\n")
    if PRINTED.search(text):
        target = root / "root/.config/taos/bridge.env"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(f"TAOS_LOCAL_TOKEN={OLD_TOKEN}\n")
    # Two installers write the framework's own settings from Python.
    settings = re.findall(r'^(?:p = |with open\()"(/[^"]+)"', text, re.M) if "TAOS_LLM_KEY_ENV" in text else []
    assert bool(settings) == ("TAOS_LLM_KEY_ENV" in text)
    for path in settings:
        target = root / path.lstrip("/")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(f'{{"api_key": "{OLD_KEY}", "headers": {{"Authorization": "Bearer {OLD_KEY}"}}}}\n')
    holders = [p for p in root.rglob("*") if p.is_file()
               and re.search(r"(%s|%s)" % (OLD_TOKEN, OLD_KEY), p.read_text())]
    assert holders, "the installer writes no credentials: is it read right?"
    code, log = _run(root, tmp_path)
    assert code == 0
    for path in holders:
        assert not re.search(r"(%s|%s)" % (OLD_TOKEN, OLD_KEY), path.read_text()), path
    assert "daemon-reload" in log and "restart" in log


def test_only_the_values_of_taos_are_replaced(tmp_path):
    root = tmp_path / "root"
    env = root / "root/.agent/env"
    env.parent.mkdir(parents=True)
    env.write_text("OPENAI_API_KEY=sk-my-own-key\nLITELLM_API_KEY=sk-taos-secret-1\nTAOS_LOCAL_TOKEN=old\nOTHER=1\n")
    env.chmod(0o600)
    unit = _unit(root, "agent.service", "[Service]\nEnvironmentFile=-/root/.agent/env\nEnvironment=LITELLM_API_KEY=sk-taosgw-a\n")
    other = _unit(root, "other.service", "[Service]\nExecStart=/bin/true\n")
    code, log = _run(root, tmp_path)
    assert code == 0
    assert env.read_text() == "OPENAI_API_KEY=sk-my-own-key\nLITELLM_API_KEY=sk-taos-secret-1\nTAOS_LOCAL_TOKEN=new-token_2\nOTHER=1\n"
    assert env.stat().st_mode & 0o777 == 0o600
    assert "LITELLM_API_KEY=sk-taos-new_2" in unit.read_text()
    assert other.read_text() == "[Service]\nExecStart=/bin/true\n"
    assert "restart agent.service" in log and "other.service" not in log
    # Nothing is left to do, so nothing restarts.
    assert _run(root, tmp_path) == (0, "")
    assert not list(root.rglob("*.taos-new"))


def test_two_services_on_one_file_are_both_restarted(tmp_path):
    root = tmp_path / "root"
    env = root / "root/.nanobot/taos.env"
    env.parent.mkdir(parents=True)
    env.write_text("TAOS_LOCAL_TOKEN=old\n")
    for name in ("a.service", "b.service"):
        _unit(root, name, "EnvironmentFile=/root/.nanobot/taos.env\n")
    code, log = _run(root, tmp_path)
    assert code == 0 and "restart a.service" in log and "restart b.service" in log


@pytest.mark.parametrize("fault", ["reload_fails", "restart_fails"])
def test_services_are_restarted_by_the_next_try(tmp_path, fault):
    root = tmp_path / "root"
    _unit(root, "agent.service", "Environment=TAOS_LOCAL_TOKEN=old\n")
    assert _run(root, tmp_path, **{fault: True}, **NEW)[0] != 0
    code, log = _run(root, tmp_path)
    assert code == 0 and "restart agent.service" in log


def test_without_a_new_value_nothing_is_wiped(tmp_path):
    root = tmp_path / "root"
    unit = _unit(root, "agent.service", "Environment=TAOS_LOCAL_TOKEN=old\nEnvironment=LITELLM_API_KEY=sk-taos-a\n")
    before = unit.read_text()
    assert _run(root, tmp_path, TAOS_LOCAL_TOKEN="", LITELLM_API_KEY="a/b;c") == (0, "")
    assert unit.read_text() == before


@pytest.mark.parametrize("tool", ["cp", "sed", "mv"])
def test_a_file_that_cannot_be_written_is_a_failure(tmp_path, tool):
    """Otherwise the agent is listed as running with its old credentials."""
    root = tmp_path / "root"
    unit = _unit(root, "agent.service", "Environment=TAOS_LOCAL_TOKEN=old\n")
    broken = tmp_path / "bin" / tool
    broken.parent.mkdir()
    real = shutil.which(tool)
    # Only the call that writes: "sed -n" reads the units.
    broken.write_text(f'#!/bin/sh\n[ "$1" = -nE ] && exec {real} "$@"\nexit 1\n')
    broken.chmod(0o755)
    assert _run(root, tmp_path)[0] != 0
    assert "old" in unit.read_text()
    broken.unlink()
    code, log = _run(root, tmp_path)
    assert code == 0 and "new-token_2" in unit.read_text() and "restart agent.service" in log


def test_a_shared_file_is_noted_before_it_is_replaced(tmp_path):
    """Cut off right after the replacement: both services restart all the same."""
    root = tmp_path / "root"
    env = root / "root/.nanobot/taos.env"
    env.parent.mkdir(parents=True)
    env.write_text("TAOS_LOCAL_TOKEN=old\n")
    for name in ("a.service", "b.service"):
        _unit(root, name, "EnvironmentFile=/root/.nanobot/taos.env\n")
    cut = tmp_path / "bin" / "mv"
    cut.parent.mkdir()
    cut.write_text(f'#!/bin/sh\n{shutil.which("mv")} "$@"\nkill -9 $PPID\n')
    cut.chmod(0o755)
    assert _run(root, tmp_path)[0] != 0
    assert "new-token_2" in env.read_text()
    cut.unlink()
    code, log = _run(root, tmp_path)
    assert code == 0 and "restart a.service" in log and "restart b.service" in log


@pytest.mark.asyncio
async def test_two_refreshes_of_one_container_take_turns(monkeypatch):
    from tinyagentos import agent_credentials

    inside, calls = 0, 0

    async def refresh(container):
        nonlocal inside, calls
        inside, calls = inside + 1, calls + 1
        assert inside == 1
        await asyncio.sleep(0.01)
        inside -= 1

    monkeypatch.setattr(agent_credentials, "refresh_credentials", refresh)
    agent = {"name": "a", "status": "stopped"}
    assert await asyncio.gather(*[agent_credentials.bring_up(agent, "taos-agent-a") for _ in range(2)]) == [None, None]
    assert calls == 1 and agent["status"] == "running"
