"""taos-network and taos-desktop-session network packaging tests (all host commands stubbed)."""

from __future__ import annotations

import os
import stat
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
PKG = REPO / "distro" / "packages" / "taos-desktop-session"
CLI = PKG / "usr" / "sbin" / "taos-network"
POLICY = PKG / "usr" / "share" / "polkit-1" / "actions" / "my.taos.network.policy"
SHIPPED_CONF = PKG / "usr" / "lib" / "NetworkManager" / "conf.d" / "50-taos.conf"
CONTROL = PKG / "DEBIAN" / "control"
CONFFILES = PKG / "DEBIAN" / "conffiles"


def w(path: Path, text: str, mode: int | None = None) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    if mode is not None:
        path.chmod(mode)
    return path


def stub(bindir: Path, name: str, body: str) -> Path:
    bindir.mkdir(parents=True, exist_ok=True)
    p = bindir / name
    p.write_text("#!/bin/sh\n" + body, encoding="utf-8")
    p.chmod(0o755)
    return p


@pytest.fixture
def env(tmp_path: Path):
    root = tmp_path / "root"
    bindir = tmp_path / "bin"
    log = tmp_path / "calls.log"
    root.mkdir()
    bindir.mkdir()
    (root / "etc" / "network").mkdir(parents=True)
    (root / "etc" / "NetworkManager" / "conf.d").mkdir(parents=True)
    (root / "etc" / "NetworkManager" / "system-connections").mkdir(parents=True)
    (root / "var" / "lib" / "taos" / "network").mkdir(parents=True)
    (root / "sys" / "class" / "net").mkdir(parents=True)

    # Default benign stubs
    stub(bindir, "dpkg-query", 'echo "install ok installed"\nexit 0\n')
    stub(bindir, "apt-get", f'echo "apt-get $*" >> "{log}"\nexit 0\n')
    stub(bindir, "systemctl", f'echo "systemctl $*" >> "{log}"\nexit 0\n')
    stub(bindir, "systemd-run", f'echo "systemd-run $*" >> "{log}"\nexit 0\n')
    stub(bindir, "nmcli", f'echo "nmcli $*" >> "{log}"\nexit 0\n')
    stub(bindir, "ip", f'echo "ip $*" >> "{log}"\nexit 0\n')
    stub(bindir, "ping", f'echo "ping $*" >> "{log}"\nexit 0\n')
    stub(bindir, "networkctl", 'exit 1\n')
    stub(bindir, "ifup", f'echo "ifup $*" >> "{log}"\nexit 0\n')

    return {"tmp": tmp_path, "root": root, "bin": bindir, "log": log}


def run(env, *args, extra=None):
    e = {
        "PATH": f"{env['bin']}:/usr/bin:/bin",
        "TAOS_ROOT": str(env["root"]),
    }
    e.update(extra or {})
    return subprocess.run(
        ["sh", str(CLI), *args],
        env=e,
        capture_output=True,
        text=True,
    )


def nm_conf(env) -> Path:
    return env["root"] / "etc" / "NetworkManager" / "conf.d" / "50-taos.conf"


def calls(env) -> list[str]:
    if not env["log"].exists():
        return []
    return env["log"].read_text(encoding="utf-8").splitlines()


# --------------------------------------------------------- NET-03 core tests

def test_ifupdownCableStaysUnmanaged(env):
    w(
        env["root"] / "etc/network/interfaces",
        "auto lo\niface lo inet loopback\nallow-hotplug enp6s0\niface enp6s0 inet dhcp\n",
    )
    res = run(env, "setup")
    assert res.returncode == 0, res.stderr
    text = nm_conf(env).read_text(encoding="utf-8")
    assert "[keyfile]" in text
    assert "unmanaged-devices=*,except:type:wifi" in text
    assert (nm_conf(env).stat().st_mode & 0o777) == 0o644


def test_confIsWrittenBeforeInstall(env):
    w(
        env["root"] / "etc/network/interfaces",
        "allow-hotplug enp6s0\niface enp6s0 inet dhcp\n",
    )
    stub(env["bin"], "dpkg-query", "exit 1\n")
    marker = env["tmp"] / "conf-present-during-apt"
    stub(
        env["bin"],
        "apt-get",
        f'if [ -f "{nm_conf(env)}" ]; then echo yes > "{marker}"; else echo no > "{marker}"; fi\n'
        f'echo "apt-get $*" >> "{env["log"]}"\nexit 0\n',
    )
    res = run(env, "setup")
    assert res.returncode == 0, res.stderr
    assert marker.read_text(encoding="utf-8").strip() == "yes"
    assert any("apt-get install -y network-manager wpasupplicant" in c for c in calls(env))
    assert any("systemctl enable --now NetworkManager" in c for c in calls(env))


def test_wifiDefaultRouteIsLeftAlone(env):
    w(
        env["root"] / "etc/network/interfaces",
        "allow-hotplug wlo1\niface wlo1 inet dhcp\n",
    )
    (env["root"] / "sys/class/net/wlo1/wireless").mkdir(parents=True)
    stub(
        env["bin"],
        "ip",
        'if [ "$1" = "route" ]; then echo "default via 192.168.1.1 dev wlo1"; fi\nexit 0\n',
    )
    res = run(env, "setup")
    assert res.returncode == 0, res.stderr
    text = nm_conf(env).read_text(encoding="utf-8")
    assert "unmanaged-devices=*\n" in text
    assert "except:type:wifi" not in text
    assert "except:interface-name:wlo1" not in text
    assert "wlo1" in (res.stdout + res.stderr)


def test_secondRunIsNoop(env):
    w(
        env["root"] / "etc/network/interfaces",
        "allow-hotplug enp6s0\niface enp6s0 inet dhcp\n",
    )
    stub(env["bin"], "systemctl", f'if [ "$1" = "is-active" ]; then exit 0; fi\necho "systemctl $*" >> "{env["log"]}"\nexit 0\n')
    r1 = run(env, "setup")
    assert r1.returncode == 0, r1.stderr
    before = nm_conf(env).read_bytes()
    mtime_before = nm_conf(env).stat().st_mtime_ns
    env["log"].unlink(missing_ok=True)
    r2 = run(env, "setup")
    assert r2.returncode == 0, r2.stderr
    assert nm_conf(env).read_bytes() == before
    assert nm_conf(env).stat().st_mtime_ns == mtime_before
    assert not any(c.startswith("apt-get") for c in calls(env))


def test_checkChangesNothing(env):
    w(
        env["root"] / "etc/network/interfaces",
        "allow-hotplug enp6s0\niface enp6s0 inet dhcp\n",
    )
    stub(env["bin"], "dpkg-query", "exit 1\n")
    res = run(env, "check")
    assert res.returncode == 0, res.stderr
    assert not nm_conf(env).exists()
    assert not any(c.startswith(("apt-get", "systemctl", "nmcli", "systemd-run")) for c in calls(env))
    assert "50-taos.conf" in res.stdout


def test_undoRemovesOnlyOurs(env):
    user_conf = w(env["root"] / "etc/NetworkManager/conf.d/99-user.conf", "[main]\ndns=none\n")
    w(
        env["root"] / "etc/network/interfaces",
        "allow-hotplug enp6s0\niface enp6s0 inet dhcp\n",
    )
    assert run(env, "setup").returncode == 0
    assert nm_conf(env).exists()
    res = run(env, "undo")
    assert res.returncode == 0, res.stderr
    assert not nm_conf(env).exists()
    assert user_conf.exists() and user_conf.read_text(encoding="utf-8") == "[main]\ndns=none\n"


def test_neverStopsAnotherNetworkService(env):
    w(
        env["root"] / "etc/network/interfaces",
        "allow-hotplug enp6s0\niface enp6s0 inet dhcp\n",
    )
    assert run(env, "setup").returncode == 0
    assert run(env, "undo").returncode == 0
    for line in calls(env):
        assert not any(
            bad in line
            for bad in (
                "stop networking",
                "disable networking",
                "restart networking",
                "stop systemd-networkd",
                "disable systemd-networkd",
                "restart systemd-networkd",
            )
        ), line


# --------------------------------------------------------- PLAN Part 1 tests

def _setup_two_links(env):
    """Stub ip and ping so wlo1 is an active second link and enp6s0 comes up with proof."""
    stub(
        env["bin"],
        "ip",
        'case "$*" in\n'
        '  *"addr show"*)\n'
        '    case "$*" in\n'
        '      *"dev enp6s0"*) echo "2: enp6s0    inet 192.168.1.50/24 brd 192.168.1.255 scope global enp6s0" ;;\n'
        '      *) echo "2: enp6s0    inet 192.168.1.50/24 scope global enp6s0"\n'
        '         echo "3: wlo1      inet 192.168.1.60/24 scope global wlo1" ;;\n'
        '    esac ;;\n'
        '  *"route show default"*)\n'
        '    echo "default via 192.168.1.1 dev enp6s0" ;;\n'
        'esac\n'
        f'echo "ip $*" >> "{env["log"]}"\n'
        'exit 0\n',
    )


def test_takeCableKeepsMtuAndExtraAddress(env):
    ifaces = w(
        env["root"] / "etc/network/interfaces",
        "auto lo\n"
        "iface lo inet loopback\n\n"
        "allow-hotplug enp6s0\n"
        "iface enp6s0 inet dhcp\n"
        "    mtu 1480\n"
        "    post-up ip addr add 10.20.30.40/24 dev enp6s0\n",
    )
    _setup_two_links(env)
    assert run(env, "setup").returncode == 0
    res = run(env, "take-cable", "enp6s0")
    assert res.returncode == 0, res.stderr

    profile = env["root"] / "etc/NetworkManager/system-connections/taos-cable-enp6s0.nmconnection"
    assert profile.is_file()
    assert (profile.stat().st_mode & 0o777) == 0o600
    ptxt = profile.read_text(encoding="utf-8")
    assert "interface-name=enp6s0" in ptxt
    assert "mtu=1480" in ptxt
    assert "10.20.30.40/24" in ptxt
    assert "method=auto" in ptxt

    # Only enp6s0 stanza removed; lo stays
    new_ifaces = ifaces.read_text(encoding="utf-8")
    assert "iface lo inet loopback" in new_ifaces
    assert "enp6s0" not in new_ifaces

    # 50-taos.conf now allows NM to manage enp6s0 while keeping bridges/tunnels/containers unmanaged
    conf_text = nm_conf(env).read_text(encoding="utf-8")
    assert "unmanaged-devices=*,except:type:wifi\n" not in conf_text
    assert "type:bridge" in conf_text and "interface-name:tailscale*" in conf_text

    # When another ifupdown interface remains, enp6s0 is explicitly exempted while the other stays unmanaged
    w(
        env["root"] / "etc/network/interfaces",
        "auto lo\niface lo inet loopback\nallow-hotplug eno2\niface eno2 inet dhcp\n",
    )
    assert run(env, "setup").returncode == 0
    assert "unmanaged-devices=*,except:type:wifi,except:interface-name:enp6s0" in nm_conf(env).read_text(encoding="utf-8")


def test_takeCableArmsWayBackFirst(env):
    w(
        env["root"] / "etc/network/interfaces",
        "allow-hotplug enp6s0\niface enp6s0 inet dhcp\n",
    )
    _setup_two_links(env)
    assert run(env, "setup").returncode == 0
    env["log"].unlink(missing_ok=True)
    # Fail systemd-run: nothing on disk may be modified
    stub(env["bin"], "systemd-run", f'echo "systemd-run $*" >> "{env["log"]}"\nexit 1\n')
    res = run(env, "take-cable", "enp6s0")
    assert res.returncode != 0
    assert "enp6s0" in (env["root"] / "etc/network/interfaces").read_text(encoding="utf-8")
    assert not (env["root"] / "etc/NetworkManager/system-connections/taos-cable-enp6s0.nmconnection").exists()

    # Now succeed: systemd-run must appear BEFORE nmcli connection up
    env["log"].unlink(missing_ok=True)
    stub(env["bin"], "systemd-run", f'echo "systemd-run $*" >> "{env["log"]}"\nexit 0\n')
    res2 = run(env, "take-cable", "enp6s0")
    assert res2.returncode == 0, res2.stderr
    log_lines = calls(env)
    idx_arm = next(i for i, l in enumerate(log_lines) if l.startswith("systemd-run") and "undo-cable" in l)
    idx_up = next(i for i, l in enumerate(log_lines) if l.startswith("nmcli") and "up" in l)
    assert idx_arm < idx_up


def test_wayBackIsCancelledOnlyAfterProof(env):
    w(
        env["root"] / "etc/network/interfaces",
        "allow-hotplug enp6s0\niface enp6s0 inet dhcp\n",
    )
    _setup_two_links(env)
    assert run(env, "setup").returncode == 0
    env["log"].unlink(missing_ok=True)
    # Gateway does NOT answer ping -> timer must NOT be cancelled
    stub(env["bin"], "ping", f'echo "ping $*" >> "{env["log"]}"\nexit 1\n')
    res = run(env, "take-cable", "enp6s0")
    assert res.returncode != 0
    log_lines = calls(env)
    assert any(l.startswith("systemd-run") and "undo-cable" in l for l in log_lines)
    assert not any("systemctl stop taos-network-undo-cable" in l for l in log_lines)

    # undo-cable restores interfaces and removes profile
    u = run(env, "undo-cable")
    assert u.returncode == 0, u.stderr
    assert "iface enp6s0 inet dhcp" in (env["root"] / "etc/network/interfaces").read_text(encoding="utf-8")
    assert not (env["root"] / "etc/NetworkManager/system-connections/taos-cable-enp6s0.nmconnection").exists()

    # Now gateway answers -> timer IS cancelled after ping
    env["log"].unlink(missing_ok=True)
    stub(env["bin"], "ping", f'echo "ping $*" >> "{env["log"]}"\nexit 0\n')
    res2 = run(env, "take-cable", "enp6s0")
    assert res2.returncode == 0, res2.stderr
    log_lines2 = calls(env)
    idx_ping = next(i for i, l in enumerate(log_lines2) if l.startswith("ping"))
    idx_cancel = next(i for i, l in enumerate(log_lines2) if "systemctl stop taos-network-undo-cable" in l)
    assert idx_ping < idx_cancel


def test_unknownStanzaIsRefused(env):
    orig = (
        "allow-hotplug enp6s0\n"
        "iface enp6s0 inet dhcp\n"
        "    bridge_ports eth0\n"
    )
    ifaces = w(env["root"] / "etc/network/interfaces", orig)
    _setup_two_links(env)
    res = run(env, "take-cable", "enp6s0")
    assert res.returncode != 0
    assert "bridge_ports" in (res.stdout + res.stderr)
    assert ifaces.read_text(encoding="utf-8") == orig
    assert not (env["root"] / "etc/NetworkManager/system-connections/taos-cable-enp6s0.nmconnection").exists()


def test_onlyLinkIsRefused(env):
    orig = "allow-hotplug enp6s0\niface enp6s0 inet dhcp\n"
    ifaces = w(env["root"] / "etc/network/interfaces", orig)
    # Only enp6s0 has an address (no Wi-Fi or second link)
    stub(
        env["bin"],
        "ip",
        'case "$*" in\n'
        '  *"addr show"*) echo "2: enp6s0    inet 192.168.1.50/24 scope global enp6s0" ;;\n'
        '  *"route show default"*) echo "default via 192.168.1.1 dev enp6s0" ;;\n'
        'esac\nexit 0\n',
    )
    res = run(env, "take-cable", "enp6s0")
    assert res.returncode != 0
    assert "only" in (res.stdout + res.stderr).lower()
    assert ifaces.read_text(encoding="utf-8") == orig

    # With --only-link it proceeds
    res2 = run(env, "take-cable", "enp6s0", "--only-link")
    assert res2.returncode == 0, res2.stderr


def test_sessionPackageDependsOnNetworkManager():
    ctl = CONTROL.read_text(encoding="utf-8")
    deps = [
        d.strip()
        for d in next(l for l in ctl.splitlines() if l.startswith("Depends:"))[8:].split(",")
    ]
    assert "network-manager" in deps
    assert "wpasupplicant" in deps
    assert CLI.is_file() and os.access(CLI, os.X_OK)
    assert SHIPPED_CONF.is_file()
    assert POLICY.is_file()
    assert "my.taos.network.take-cable" in POLICY.read_text(encoding="utf-8")
    # 50-taos.conf must NOT be a conffile (otherwise dpkg holds it as .dpkg-new during NM configure)
    assert "50-taos.conf" not in CONFFILES.read_text(encoding="utf-8")


def test_updaterAcceptsTheNewDependencies(tmp_path: Path, monkeypatch):
    sys.path.insert(0, str(REPO / "native" / "update"))
    from taos_update import config, session

    cfg = config.Config(root=tmp_path)
    (tmp_path / "var/lib/dpkg").mkdir(parents=True)
    plan = (
        "Inst libndp0 (1.9-1 Debian)\n"
        "Inst libnm0 (1.52.1-1 Debian)\n"
        "Inst libteamdctl0 (1.31-1 Debian)\n"
        "Inst wpasupplicant (2:2.10-24 Debian)\n"
        "Inst network-manager (1.52.1-1 Debian)\n"
        "Inst taos-desktop-session [0.2.1] (0.2.2 local)\n"
    )
    monkeypatch.setattr(session, "_run", lambda command, what: plan)
    step = session.Install(cfg, Path("taos-desktop-session_0.2.2_all.deb"), None)
    assert step is not None


def test_undoAfterTakeCableRestoresCable(env):
    ifaces = w(
        env["root"] / "etc/network/interfaces",
        "auto lo\niface lo inet loopback\nallow-hotplug enp6s0\niface enp6s0 inet dhcp\n",
    )
    _setup_two_links(env)
    assert run(env, "setup").returncode == 0
    assert run(env, "take-cable", "enp6s0").returncode == 0
    assert "enp6s0" not in ifaces.read_text(encoding="utf-8")
    assert run(env, "undo").returncode == 0
    assert "iface enp6s0 inet dhcp" in ifaces.read_text(encoding="utf-8")
    assert not (env["root"] / "etc/NetworkManager/system-connections/taos-cable-enp6s0.nmconnection").exists()
    assert not nm_conf(env).exists()
    assert not (env["root"] / "var/lib/taos/network/take-cable-enp6s0").exists()


def test_undoCableStopsTimerAndClearsState(env):
    w(
        env["root"] / "etc/network/interfaces",
        "allow-hotplug enp6s0\niface enp6s0 inet dhcp\n",
    )
    _setup_two_links(env)
    assert run(env, "setup").returncode == 0
    stub(env["bin"], "ping", "exit 1\n")
    assert run(env, "take-cable", "enp6s0").returncode != 0
    assert any("taos-network-undo-cable-enp6s0" in l and "undo-cable enp6s0" in l for l in calls(env))
    env["log"].unlink(missing_ok=True)
    assert run(env, "undo-cable").returncode == 0
    assert any("systemctl stop taos-network-undo-cable-enp6s0.timer" in l for l in calls(env))
    assert not (env["root"] / "var/lib/taos/network/last-take-cable").exists()
    assert not (env["root"] / "var/lib/taos/network/take-cable-enp6s0").exists()


def test_undoCableWithoutArgRestoresAllTakenCables(env):
    ifaces = w(
        env["root"] / "etc/network/interfaces",
        "auto lo\niface lo inet loopback\n"
        "allow-hotplug enp6s0\niface enp6s0 inet dhcp\n"
        "allow-hotplug eno2\niface eno2 inet dhcp\n",
    )
    stub(
        env["bin"],
        "ip",
        'case "$*" in\n'
        '  *"addr show"*)\n'
        '    echo "2: enp6s0    inet 192.168.1.50/24 scope global enp6s0"\n'
        '    echo "3: eno2      inet 192.168.1.51/24 scope global eno2"\n'
        '    echo "4: wlo1      inet 192.168.1.60/24 scope global wlo1" ;;\n'
        '  *"route show default"*) echo "default via 192.168.1.1 dev enp6s0" ;;\n'
        'esac\nexit 0\n',
    )
    assert run(env, "setup").returncode == 0
    assert run(env, "take-cable", "enp6s0").returncode == 0
    assert run(env, "take-cable", "eno2").returncode == 0
    assert "enp6s0" not in ifaces.read_text(encoding="utf-8")
    assert "eno2" not in ifaces.read_text(encoding="utf-8")
    assert run(env, "undo-cable").returncode == 0
    restored = ifaces.read_text(encoding="utf-8")
    assert "iface enp6s0 inet dhcp" in restored
    assert "iface eno2 inet dhcp" in restored
    assert not (env["root"] / "etc/NetworkManager/system-connections/taos-cable-enp6s0.nmconnection").exists()
    assert not (env["root"] / "etc/NetworkManager/system-connections/taos-cable-eno2.nmconnection").exists()


def test_stockUsrLibNetworkdFilesDoNotCountAsOtherOwner(env):
    w(env["root"] / "usr/lib/systemd/network/80-container-ve.network", "[Match]\nDriver=veth\n[Network]\nDHCPServer=yes\n")
    w(env["root"] / "usr/lib/systemd/network/80-container-vz.network", "[Match]\nDriver=vz\n")
    res = run(env, "setup")
    assert res.returncode == 0, res.stderr
    text = nm_conf(env).read_text(encoding="utf-8")
    assert "unmanaged-devices=*,except:type:wifi" not in text
    assert "type:bridge" in text


def test_wifiDefaultRouteOtherOwnerUsesPerInterfaceExceptNotTypeWifi(env):
    w(
        env["root"] / "etc/network/interfaces",
        "allow-hotplug wlo1\niface wlo1 inet dhcp\n",
    )
    (env["root"] / "sys/class/net/wlo1/wireless").mkdir(parents=True)
    (env["root"] / "sys/class/net/wlo2/wireless").mkdir(parents=True)
    stub(
        env["bin"],
        "ip",
        'if [ "$1" = "route" ]; then echo "default via 192.168.1.1 dev wlo1"; fi\nexit 0\n',
    )
    res = run(env, "setup")
    assert res.returncode == 0, res.stderr
    text = nm_conf(env).read_text(encoding="utf-8")
    assert "except:type:wifi" not in text
    assert "except:interface-name:wlo2" in text
    assert "except:interface-name:wlo1" not in text


def test_networkdOwnsOnlyMatchingPortNotWifi(env):
    w(
        env["root"] / "etc/systemd/network/10-enp6s0.network",
        "[Match]\nName=enp6s0\n[Network]\nDHCP=yes\n",
    )
    (env["root"] / "sys/class/net/wlo1/wireless").mkdir(parents=True)
    stub(
        env["bin"],
        "ip",
        'if [ "$1" = "route" ]; then echo "default via 192.168.1.1 dev wlo1"; fi\nexit 0\n',
    )
    res = run(env, "setup")
    assert res.returncode == 0, res.stderr
    text = nm_conf(env).read_text(encoding="utf-8")
    # wlo1 is NOT owned by networkd, so NM must still manage Wi-Fi!
    assert "unmanaged-devices=*,except:type:wifi" in text
    assert "interface-name:wlo1" not in text


def test_undoOneCablePreservesUserEditsAndOtherTakenCable(env):
    ifaces = w(
        env["root"] / "etc/network/interfaces",
        "auto lo\niface lo inet loopback\n"
        "allow-hotplug enp6s0\niface enp6s0 inet dhcp\n"
        "allow-hotplug eno2\niface eno2 inet dhcp\n",
    )
    stub(
        env["bin"],
        "ip",
        'case "$*" in\n'
        '  *"addr show"*)\n'
        '    echo "2: enp6s0    inet 192.168.1.50/24 scope global enp6s0"\n'
        '    echo "3: eno2      inet 192.168.1.51/24 scope global eno2"\n'
        '    echo "4: wlo1      inet 192.168.1.60/24 scope global wlo1" ;;\n'
        '  *"route show default"*)\n'
        '    case "$*" in\n'
        '      *"dev eno2"*) echo "default via 192.168.1.1 dev eno2" ;;\n'
        '      *) echo "default via 192.168.1.1 dev enp6s0" ;;\n'
        '    esac ;;\n'
        'esac\nexit 0\n',
    )
    assert run(env, "setup").returncode == 0
    assert run(env, "take-cable", "enp6s0").returncode == 0
    assert run(env, "take-cable", "eno2").returncode == 0
    # User adds a comment after both take-cables
    ifaces.write_text(ifaces.read_text(encoding="utf-8") + "# kept user comment\n", encoding="utf-8")
    # Undo ONLY enp6s0: enp6s0 comes back, user comment stays, eno2 stays removed!
    assert run(env, "undo-cable", "enp6s0").returncode == 0
    txt = ifaces.read_text(encoding="utf-8")
    assert "iface enp6s0 inet dhcp" in txt
    assert "# kept user comment" in txt
    assert "iface eno2 inet dhcp" not in txt


def test_unindentedOptionsInStanzaAndInvalidExtraAddress(env):
    ifaces = w(
        env["root"] / "etc/network/interfaces",
        "auto lo\niface lo inet loopback\n"
        "allow-hotplug enp6s0\n"
        "iface enp6s0 inet dhcp\n"
        "mtu 1480\n"
        "post-up ip addr add 10.20.30.40/24 dev enp6s0\n",
    )
    _setup_two_links(env)
    assert run(env, "setup").returncode == 0
    res = run(env, "take-cable", "enp6s0")
    assert res.returncode == 0, res.stderr
    ptxt = (env["root"] / "etc/NetworkManager/system-connections/taos-cable-enp6s0.nmconnection").read_text(encoding="utf-8")
    assert "mtu=1480" in ptxt
    assert "10.20.30.40/24" in ptxt
    assert "mtu 1480" not in ifaces.read_text(encoding="utf-8")

    # Invalid extra IP address must be refused
    bad = w(
        env["root"] / "etc/network/interfaces",
        "allow-hotplug eno2\niface eno2 inet dhcp\n    post-up ip addr add 999.999.1.1/24 dev eno2\n",
    )
    res2 = run(env, "take-cable", "eno2")
    assert res2.returncode != 0
    assert "999.999.1.1/24" in bad.read_text(encoding="utf-8")


def test_takeCableReloadOrderAndIfdownBeforeRemove(env):
    ifaces = w(
        env["root"] / "etc/network/interfaces",
        "auto lo\niface lo inet loopback\nallow-hotplug enp6s0\niface enp6s0 inet dhcp\n",
    )
    _setup_two_links(env)
    # Record whether enp6s0 is still in /etc/network/interfaces when ifdown runs.
    stub(
        env["bin"],
        "ifdown",
        f'if grep -q "iface enp6s0" "{ifaces}"; then echo "ifdown-with-stanza $*" >> "{env["log"]}"; else echo "ifdown-without-stanza $*" >> "{env["log"]}"; fi\nexit 0\n',
    )
    assert run(env, "setup").returncode == 0
    env["log"].unlink(missing_ok=True)
    res = run(env, "take-cable", "enp6s0")
    assert res.returncode == 0, res.stderr
    log = calls(env)
    assert any("ifdown-with-stanza enp6s0" in c for c in log), log
    idx_conn = next(i for i, c in enumerate(log) if "nmcli connection reload" in c)
    idx_gen = next(i for i, c in enumerate(log) if "nmcli general reload" in c)
    assert idx_conn < idx_gen, log


def test_takeCableFailureMessageWhenNmcliUpFails(env):
    w(
        env["root"] / "etc/network/interfaces",
        "auto lo\niface lo inet loopback\nallow-hotplug enp6s0\niface enp6s0 inet dhcp\n",
    )
    _setup_two_links(env)
    stub(
        env["bin"],
        "nmcli",
        f'echo "nmcli $*" >> "{env["log"]}"\nif [ "$1" = "connection" ] && [ "$2" = "up" ]; then exit 4; fi\nexit 0\n',
    )
    assert run(env, "setup").returncode == 0
    res = run(env, "take-cable", "enp6s0")
    assert res.returncode != 0
    assert "The cable did not come up through taOS. The old setting comes back within 3 minutes." in (res.stdout + res.stderr)


def test_lockRefusesConcurrentTakeCable(env):
    import fcntl
    w(
        env["root"] / "etc/network/interfaces",
        "auto lo\niface lo inet loopback\nallow-hotplug enp6s0\niface enp6s0 inet dhcp\n",
    )
    _setup_two_links(env)
    lock_path = env["root"] / "var/lib/taos/network/lock"
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    with open(lock_path, "w") as lf:
        fcntl.flock(lf.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        res = run(env, "take-cable", "enp6s0")
    assert res.returncode != 0
    assert "already in progress" in (res.stdout + res.stderr).lower()


def test_duplicateAddressReasonAndTimerAccuracyAndIfupUnitStop(env):
    w(
        env["root"] / "etc/network/interfaces",
        "auto lo\niface lo inet loopback\nallow-hotplug enp6s0\niface enp6s0 inet dhcp\n",
    )
    _setup_two_links(env)
    stub(
        env["bin"],
        "nmcli",
        f'echo "nmcli $*" >> "{env["log"]}"\nif [ "$1" = "connection" ] && [ "$2" = "up" ]; then echo "Error: IP address 10.20.30.40 is already in use" >&2; exit 4; fi\nexit 0\n',
    )
    assert run(env, "setup").returncode == 0
    env["log"].unlink(missing_ok=True)
    res = run(env, "take-cable", "enp6s0")
    assert res.returncode != 0
    assert "another device uses the address 10.20.30.40" in (res.stdout + res.stderr)
    log = calls(env)
    assert any("--timer-property=AccuracySec=1s" in c for c in log), log
    assert any("systemctl stop taos-ifup-enp6s0.service" in c for c in log), log
    # Guard against systemd-run --wait + RemainAfterExit=yes deadlock.
    script_text = (Path(__file__).resolve().parents[1] / "distro/packages/taos-desktop-session/usr/sbin/taos-network").read_text(encoding="utf-8")
    assert "RemainAfterExit=yes" in script_text
    assert "--wait" not in script_text
