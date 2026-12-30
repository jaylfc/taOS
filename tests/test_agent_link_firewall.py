"""The installer's firewall step: two ports on the agents' card, or nothing."""
from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
SCRIPT = REPO / "scripts" / "agent-link-firewall.sh"

pytestmark = pytest.mark.skipif(sys.platform != "linux" or not shutil.which("bash"),
                                reason="installer step is Linux bash")


def _run(tmp_path, *, ufw="inactive", firewalld="not-running", bridges="incusbr-999 7838 6972", zone="",
         real_bridge="incusbr-999", me="root", owner="taos"):
    """Run the script with fake tools; returns ``(process, recorded calls)``.
    Both firewall tools are always fake: the real ones must never be reached."""
    bin_dir, log = tmp_path / "bin", tmp_path / "calls"
    bin_dir.mkdir()
    log.touch()

    def tool(name, body):
        path = bin_dir / name
        path.write_text(f'#!/bin/bash\necho "{name} $*" >> "{log}"\n{body}\n')
        path.chmod(0o755)

    tool("id", f'case "$*" in -u) echo {0 if me == "root" else 1000} ;; *) echo {me} ;; esac')
    tool("stat", f"echo {owner}")
    tool("sudo", 'while [[ "$1" == -* ]]; do [[ "$1" == -u ]] && shift; shift; done; "$@"')
    tool("ip", 'echo "7: incusbr-999    inet 10.7.7.1/24 scope global incusbr-999"')
    tool("ufw", f'[[ "$1" == status ]] && echo "Status: {ufw}"; exit 0')
    tool("firewall-cmd", f'''case "$*" in
  --state) echo {firewalld}; [[ {firewalld} == running ]] ;;
  --get-zone-of-interface=*) [[ -n "{zone}" ]] && echo "{zone}" || exit 2 ;;
  --get-default-zone) echo public ;;
esac''')
    install = tmp_path / "install"
    (install / ".venv" / "bin").mkdir(parents=True)
    python = install / ".venv" / "bin" / "python"
    python.write_text(f'#!/bin/bash\necho "python $*" >> "{log}"\n'
                      + (f"printf '%s\\n' '{bridges}'\n" if bridges else "exit 1\n"))
    python.chmod(0o755)
    net = tmp_path / "net"
    (net / real_bridge / "bridge").mkdir(parents=True)
    env = {"PATH": f"{bin_dir}:/usr/bin:/bin", "TAOS_SYS_CLASS_NET": str(net)}
    done = subprocess.run(["bash", str(SCRIPT), str(install)], env=env, capture_output=True, text=True,
                          timeout=30)
    return done, log.read_text().splitlines()


def _changes(calls):
    return [c for c in calls if c.startswith("ufw allow") or "--add-" in c or "enable" in c]


def test_active_ufw_opens_the_two_ports_on_the_bridge_only(tmp_path):
    done, calls = _run(tmp_path, ufw="active")
    assert done.returncode == 0, done.stderr
    assert _changes(calls) == [
        f"ufw allow in on incusbr-999 to any port {port} proto tcp comment taOS agent link"
        for port in (7838, 6972)]


def test_active_firewalld_allows_the_two_ports_to_the_bridge_address_only(tmp_path):
    done, calls = _run(tmp_path, firewalld="running", zone="trusted-ish")
    assert done.returncode == 0, done.stderr
    changes = _changes(calls)
    assert len(changes) == 4  # permanent and running, two ports
    for call in changes:
        assert "--zone=trusted-ish" in call
        assert 'destination address="10.7.7.1"' in call
        assert "--add-port" not in call


def test_firewalld_card_without_a_zone_uses_the_default_zone(tmp_path):
    _, calls = _run(tmp_path, firewalld="running")
    assert len(_changes(calls)) == 4
    assert all("--zone=public" in c for c in _changes(calls))


@pytest.mark.parametrize("state", [{"ufw": "inactive"}, {"firewalld": "not-running"}, {}])
def test_no_active_firewall_changes_nothing_and_asks_incus_nothing(tmp_path, state):
    done, calls = _run(tmp_path, **state)
    assert done.returncode == 0, done.stderr
    assert _changes(calls) == []
    assert not [c for c in calls if c.startswith("python")]


@pytest.mark.parametrize("me,owner,asked_as", [
    ("root", "taos", "taos"),
    ("jo", "taos", "taos"),  # an installer with sudo; the service still runs as taos
    ("jo", "jo", None),
    ("root", "root", None),
])
def test_the_bridge_is_asked_for_as_the_service_user(tmp_path, me, owner, asked_as):
    done, calls = _run(tmp_path, ufw="active", me=me, owner=owner)
    assert done.returncode == 0, done.stderr
    asked = [c for c in calls if c.startswith("sudo") and "agent_link.bridge" in c]
    assert [c.split(" -u ")[1].split()[0] for c in asked] == ([asked_as] if asked_as else [])
    assert len(_changes([c for c in calls if not c.startswith("sudo")])) == 2


def test_unknown_bridge_warns_and_opens_nothing(tmp_path):
    done, calls = _run(tmp_path, ufw="active", bridges="")
    assert done.returncode == 0
    assert _changes(calls) == []
    assert "bridge" in done.stdout + done.stderr


def test_a_port_that_is_off_is_not_opened(tmp_path):
    _, calls = _run(tmp_path, ufw="active", bridges="incusbr-999 0 6972")
    assert len(_changes(calls)) == 1


def test_a_card_that_is_not_a_bridge_gets_no_rule(tmp_path):
    done, calls = _run(tmp_path, ufw="active", bridges="eth0 7838 6972")
    assert done.returncode == 0
    assert _changes(calls) == []
    assert "not a bridge" in done.stderr


@pytest.mark.parametrize("port", ["22", "1023", "65536"])
def test_a_port_outside_the_unprivileged_range_gets_no_rule(tmp_path, port):
    done, calls = _run(tmp_path, ufw="active", bridges=f"incusbr-999 {port} 6972")
    assert done.returncode == 0
    assert _changes(calls) == [
        "ufw allow in on incusbr-999 to any port 6972 proto tcp comment taOS agent link"]
    assert f"port {port}" in done.stderr


def test_the_installer_runs_the_step_after_the_service():
    text = (REPO / "scripts" / "install-server.sh").read_text()
    call = text.index('agent-link-firewall.sh"')
    assert 0 <= text.rfind("Linux)  install_linux_systemd ;;", 0, call)


def test_bridge_command_prints_card_and_ports(monkeypatch, capsys):
    from tinyagentos import containers
    from tinyagentos.agent_link import bridge

    async def run(cmd, timeout=120):
        return 0, "devices:\n  eth0: {type: nic, network: incusbr-999}\n"

    monkeypatch.setattr(containers, "_run", run)
    for name in ("TAOS_AGENT_CONTROLLER_PORT", "TAOS_LLM_GATEWAY_PORT"):
        monkeypatch.delenv(name, raising=False)
    assert bridge._main() == 0
    assert capsys.readouterr().out.split() == ["incusbr-999", "7838", "6972"]
