"""``taos-network adopt``: the installer's cable and Wi-Fi move to NetworkManager, at start, files only."""

from __future__ import annotations

import stat
import subprocess
import sys
from pathlib import Path

import pytest

from tests.helpers.netroot import CLI, DUID, INSTALLER, LIB, MAC, PKG, Machine

CLIENT_ID = "ff:00:12:34:56:" + DUID


def stanza(body: str, head: str = "allow-hotplug enp0s1\n") -> str:
    return "auto lo\niface lo inet loopback\n\n" + head + body


def adopted(m: Machine) -> str:
    res = m.run("adopt")
    assert res.returncode == 0, res.stderr
    assert m.profile().is_file(), res.stderr
    assert stat.S_IMODE(m.profile().stat().st_mode) == 0o600
    return m.profile().read_text()


def test_installerDhcpCableIsAdopted(tmp_path):
    m = Machine(tmp_path)
    prof = adopted(m)
    assert "type=ethernet" in prof and "interface-name=enp0s1" in prof
    assert "autoconnect-retries=0" in prof
    assert "[ipv4]\nmethod=auto\n" in prof
    after = m.read("etc/network/interfaces")
    assert "enp0s1" not in after
    assert "iface lo inet loopback" in after and "source /etc/network/interfaces.d/*" in after
    conf = m.read("etc/NetworkManager/conf.d/50-taos.conf")
    assert "except:interface-name:enp0s1" in conf or "type:bridge" in conf
    assert m.journal()["phase"] == "switched"


def test_adoptMovesFilesOnly(tmp_path):
    m = Machine(tmp_path)
    adopted(m)
    for call in m.calls():
        word = call.split()[0]
        assert word not in ("nmcli", "ifup", "ifdown", "ping", "systemd-run", "apt-get"), call
    assert any(c.startswith("apt-mark manual") and "network-manager" in c for c in m.calls())


def test_mtuAndExtraAddressAreKept(tmp_path):
    m = Machine(tmp_path, stanza(
        "iface enp0s1 inet dhcp\n    mtu 1480\n    post-up ip addr add 203.0.113.40/24 dev enp0s1\n"))
    prof = adopted(m)
    assert "mtu=" not in prof, "ifupdown never applied it to a dhcp port"
    assert "address1=203.0.113.40/24" in prof


@pytest.mark.parametrize("address", ["    address 192.0.2.15/24\n",
                                     "    address 192.0.2.15\n    netmask 255.255.255.0\n",
                                     "    address 192.0.2.15\n    netmask 24\n"])
def test_staticWithDnsAndSearch(tmp_path, address):
    m = Machine(tmp_path, stanza(
        "iface enp0s1 inet static\n" + address +
        "    gateway 192.0.2.2\n    # dns-* options need resolvconf\n"
        "    dns-nameservers 192.0.2.3\n    dns-search home.arpa\n", "auto enp0s1\n"))
    m.write("etc/resolv.conf", "search home.arpa\nnameserver 192.0.2.3\n")
    prof = adopted(m)
    assert "method=manual" in prof and "address1=192.0.2.15/24,192.0.2.2" in prof
    assert "dns=192.0.2.3;" in prof and "dns-search=home.arpa;" in prof
    assert "enp0s1" not in m.read("etc/network/interfaces")


def test_staticWithoutDnsLinesKeepsTheResolversThatWork(tmp_path):
    m = Machine(tmp_path, stanza("iface enp0s1 inet static\n    address 192.0.2.15/24\n    gateway 192.0.2.2\n"))
    m.write("etc/resolv.conf", "nameserver 192.0.2.3\n")
    assert "dns=192.0.2.3;" in adopted(m)


@pytest.mark.parametrize("line,expected", [
    ("iface enp0s1 inet6 auto\n", "[ipv6]\nmethod=auto\n"),
    ("iface enp0s1 inet6 dhcp\n", "[ipv6]\nmethod=dhcp\n"),
    ("iface enp0s1 inet6 static\n    address 2001:db8::5/64\n    gateway 2001:db8::1\n",
     "address1=2001:db8::5/64,2001:db8::1"),
])
def test_inet6(tmp_path, line, expected):
    m = Machine(tmp_path, INSTALLER + line)
    assert expected in adopted(m)
    assert "enp0s1" not in m.read("etc/network/interfaces")


def test_wifiPasswordGoesOnlyIntoTheProfile(tmp_path):
    secret = "horse staple 42"
    m = Machine(tmp_path, stanza(f"iface wlo1 inet dhcp\n    wpa-ssid Home Net\n    wpa-psk {secret}\n",
                                 "allow-hotplug wlo1\n"), iface="wlo1")
    m.port_dir("wlo1", wireless=True)
    res = m.run("adopt")
    prof = m.profile("taos-wifi-wlo1.nmconnection")
    assert prof.is_file(), res.stderr
    text = prof.read_text()
    assert "type=wifi" in text and f"psk={secret}" in text and "key-mgmt=wpa-psk" in text
    ssid = ";".join(str(b) for b in b"Home Net") + ";"
    assert f"ssid={ssid}" in text
    assert secret not in res.stdout + res.stderr + "\n".join(m.calls())
    journal = m.root / "var/lib/taos/network/adopt/journal.json"
    assert stat.S_IMODE(journal.stat().st_mode) == 0o600
    assert stat.S_IMODE(journal.parent.stat().st_mode) == 0o700


def test_badWifiLineNeverEchoesTheSecret(tmp_path):
    m = Machine(tmp_path, stanza("iface wlo1 inet dhcp\n    wpa-ssid x\n    wpa-psk s3cretvalue\n"
                                 "    wpa-bogus s3cretother\n", "allow-hotplug wlo1\n"), iface="wlo1")
    m.port_dir("wlo1", wireless=True)
    res = m.run("adopt")
    assert not m.profile("taos-wifi-wlo1.nmconnection").exists()
    assert "s3cret" not in res.stdout + res.stderr


UNKNOWN = {
    "bridge": "auto br0\niface br0 inet dhcp\n    bridge_ports enp0s1\n" + INSTALLER,
    "bond": INSTALLER + "auto bond0\niface bond0 inet dhcp\n    bond-slaves enp0s1\n",
    "vlan": INSTALLER + "auto enp0s1.100\niface enp0s1.100 inet dhcp\n",
    "script": stanza("iface enp0s1 inet dhcp\n    post-up /usr/local/bin/x\n"),
    "wpa-conf": stanza("iface enp0s1 inet dhcp\n    wpa-conf /etc/wpa.conf\n"),
    "manual": stanza("iface enp0s1 inet manual\n"),
    "no-auto": "iface enp0s1 inet dhcp\n",
    "mapping": INSTALLER + "mapping enp0s1\n    script /usr/bin/true\n",
    "inherits": stanza("iface enp0s1 inet dhcp inherits base\n"),
}


@pytest.mark.parametrize("case", sorted(UNKNOWN))
def test_unknownStanzaChangesNoByte(tmp_path, case):
    m = Machine(tmp_path, UNKNOWN[case])
    before = m.tree()
    res = m.run("adopt")
    assert res.returncode == 0, res.stderr
    assert m.tree() == before
    assert m.journal() is None


@pytest.mark.parametrize("rel,text", [
    ("etc/netplan/01.yaml", "network: {version: 2}\n"),
    ("etc/systemd/network/10-x.network", "[Match]\nName=enp0s1\n"),
    ("etc/dhcpcd.conf", "duid\ninterface enp0s1\nstatic ip_address=10.0.0.5/24\n"),
    ("etc/NetworkManager/conf.d/50-taos.conf", "[keyfile]\n# mine\n"),
])
def test_anotherOwnerChangesNoByte(tmp_path, rel, text):
    m = Machine(tmp_path)
    m.write(rel, text)
    before = m.tree()
    assert m.run("adopt").returncode == 0
    assert m.tree() == before


@pytest.mark.parametrize("how", ["ifstate", "unit", "nm-off"])
def test_aLiveOrUnreadyPortIsNotMoved(tmp_path, how):
    m = Machine(tmp_path)
    if how == "ifstate":
        m.write("run/network/ifstate", "lo=lo\nenp0s1=enp0s1\n")
    elif how == "unit":
        m.set(active_units=["ifup@enp0s1.service"])
    else:
        m.set(nm_enabled=False)
    before = m.tree()
    assert m.run("adopt").returncode == 0
    assert m.tree() == before


def test_portWithAnAddressIsNotMoved(tmp_path):
    m = Machine(tmp_path)
    (m.bin / "ip").unlink()
    (m.bin / "ip").write_text('#!/bin/sh\ncase "$*" in *"addr show"*) echo "2: enp0s1    inet 192.0.2.15/24 scope global enp0s1";; esac\n')
    (m.bin / "ip").chmod(0o755)
    before = m.tree()
    assert m.run("adopt").returncode == 0
    assert m.tree() == before


# ------------------------------------------------------------------------ the DHCP client's identity

def test_clientIdOfDhcpcdDuidIsCarried(tmp_path):
    m = Machine(tmp_path)
    prof = adopted(m)
    assert f"dhcp-client-id={CLIENT_ID}" in prof
    assert f"dhcp-duid={DUID}" in prof and "dhcp-iaid=1193046" in prof  # 0x00123456
    assert "addr-gen-mode=stable-privacy" in prof


def test_clientIdOfDhcpcdClientidOption(tmp_path):
    m = Machine(tmp_path)
    m.write("etc/dhcpcd.conf", "clientid\nslaac hwaddr\n")
    prof = adopted(m)
    assert f"dhcp-client-id=01:{MAC}" in prof and "addr-gen-mode=eui64" in prof


def test_clientIdOfDhclientComesFromItsLeaseFile(tmp_path):
    m = Machine(tmp_path)
    m.write("usr/sbin/dhclient", "")
    m.write("var/lib/dhcp/dhclient.enp0s1.leases",
            'default-duid "\\000\\001\\000\\0012\\305,\\267RT\\000\\0224V";\nlease {\n}\n')
    prof = adopted(m)
    duid = "00:01:00:01:32:c5:2c:b7:52:54:00:12:34:56"
    assert f"dhcp-client-id=ff:00:12:34:56:{duid}" in prof and f"dhcp-duid={duid}" in prof


def test_clientIdSetInDhclientConfWins(tmp_path):
    m = Machine(tmp_path)
    m.write("usr/sbin/dhclient", "")
    m.write("etc/dhcp/dhclient.conf", 'send dhcp-client-identifier 01:aa:bb:cc:dd:ee:ff;\n')
    assert "dhcp-client-id=01:aa:bb:cc:dd:ee:ff" in adopted(m)


def test_unreadableClientIdSaysSo(tmp_path):
    m = Machine(tmp_path)
    (m.root / "var/lib/dhcpcd/duid").unlink()
    res = m.run("adopt")
    assert "dhcp-client-id" not in m.profile().read_text()
    assert "address may change" in res.stdout + res.stderr


# ------------------------------------------------------------------------ power cuts

CRASH = r"""
import os, sys
sys.path.insert(0, sys.argv[1])
import files
left = [int(sys.argv[2])]
def stop_before(fn):
    def wrapped(*a, **k):
        if left[0] == 0:
            os._exit(77)
        left[0] -= 1
        return fn(*a, **k)
    return wrapped
files.atomic_write = stop_before(files.atomic_write)
files.remove = stop_before(files.remove)
import cli
sys.exit(cli.main(sys.argv[3:]))
"""


def crash_after(m: Machine, steps: int, command: str) -> int:
    """Run ``command`` and stop dead before file step number ``steps`` (0 = before the first)."""
    env = m.env()
    env["TAOS_NETWORK_SELF"] = str(CLI)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    return subprocess.run([sys.executable, "-c", CRASH, str(LIB), str(steps), command],
                          env=env, capture_output=True, text=True, timeout=120).returncode


@pytest.mark.timeout(600)
def test_cutBetweenAnyTwoStepsOfAdoptionLeavesAWorkingMachine(tmp_path):
    original = INSTALLER + "iface enp0s1 inet6 auto\n"
    steps = 0
    while True:
        (tmp_path / str(steps)).mkdir()
        m = Machine(tmp_path / str(steps), original)
        rc = crash_after(m, steps, "adopt")
        if rc != 77:
            assert rc == 0
            break
        # whatever is on disk now, one of the two tools owns the port
        assert "iface enp0s1" in m.read("etc/network/interfaces") or m.profile().is_file()
        assert m.run("adopt").returncode == 0
        assert m.profile().is_file() and "enp0s1" not in m.read("etc/network/interfaces")
        assert m.journal()["phase"] == "switched"
        assert not list(m.root.rglob("*.taos-tmp"))
        assert m.run("undo-cable", "enp0s1").returncode == 0
        assert m.read("etc/network/interfaces") == original
        steps += 1
    assert steps >= 4


def test_oldFileComesBackWordForWord(tmp_path):
    original = INSTALLER.replace("iface enp0s1 inet dhcp\n",
                                 "iface enp0s1 inet dhcp\n    # keep me\n    mtu 1480\n") + "\n# the end"
    m = Machine(tmp_path, original)
    (m.root / "etc/network/interfaces").chmod(0o600)
    before = m.tree()
    adopted(m)
    assert m.run("undo-cable").returncode == 0
    assert m.tree() == before
    assert m.mark()
    m.run("adopt")
    assert m.tree() == before, "an undone adoption must not come back by itself"


def test_interfacesDropInFileIsRewrittenAndRestored(tmp_path):
    m = Machine(tmp_path, "source-directory interfaces.d\nauto lo\niface lo inet loopback\n")
    m.write("etc/network/interfaces.d/cable", "allow-hotplug enp0s1\niface enp0s1 inet dhcp\n")
    m.write("etc/network/interfaces.d/not.sourced", "iface enp0s1 inet manual\n")
    adopted(m)
    assert "enp0s1" not in m.read("etc/network/interfaces.d/cable")


# ------------------------------------------------------------------------ the package

def test_packageStartsAdoptionBeforeTheNetwork():
    unit_dir = PKG / "usr/lib/systemd/system"
    adopt = (unit_dir / "taos-network-adopt.service").read_text()
    for line in ("DefaultDependencies=no", "Before=network-pre.target shutdown.target",
                 "Wants=network-pre.target", "ExecStart=/usr/sbin/taos-network adopt"):
        assert line in adopt
    verify = (unit_dir / "taos-network-verify.service").read_text()
    assert "Type=exec" in verify and "ExecStart=/usr/sbin/taos-network adopt-verify" in verify
    for wants, unit in (("sysinit.target.wants", "taos-network-adopt.service"),
                        ("multi-user.target.wants", "taos-network-verify.service")):
        link = unit_dir / wants / unit
        assert link.is_symlink() and link.resolve() == (unit_dir / unit).resolve()


def test_installingSchedulesOnlyTheSafeHandover():
    pre = (PKG / "DEBIAN/preinst").read_text()
    post = (PKG / "DEBIAN/postinst").read_text()
    assert "taos-network adopt" not in pre
    assert "/usr/sbin/taos-network adopt --live" in post and "--on-active" in post
    assert "--finish-install" not in post and "adopt-verify" not in post
    assert "nmcli general reload conf" in post and "nmcli general reload >" not in post
    assert "taos-network adopt --finish-install" in (PKG.parents[1] / "setup.sh").read_text()


def test_removingThePackageKeepsAProvenTakeoverAndReleasesAnUnprovenOne(tmp_path):
    (tmp_path / "a").mkdir()
    m = Machine(tmp_path / "a")
    before = m.tree()
    adopted(m)
    assert m.run("adopt-release").returncode == 0
    assert m.tree() == before and not m.mark()
    (tmp_path / "b").mkdir()
    p = Machine(tmp_path / "b")
    adopted(p)
    assert p.run("adopt-verify").returncode == 0
    after = p.tree()
    assert p.run("adopt-release").returncode == 0
    assert p.tree() == after
    assert "adopt-release" in (PKG / "DEBIAN/prerm").read_text()


def test_mtuOfAStaticStanzaIsKept(tmp_path):
    m = Machine(tmp_path, "allow-hotplug enp0s1\niface enp0s1 inet static\n    address 192.0.2.20/24\n    mtu 1480\n")
    assert m.run("adopt").returncode == 0
    assert "mtu=1480" in m.profile().read_text()


def test_theSecondAddressLineMayEndInOrTrue(tmp_path):
    m = Machine(tmp_path, INSTALLER + "    post-up ip addr add 203.0.113.40/24 dev enp0s1 || true\n")
    assert m.run("adopt").returncode == 0
    assert "address1=203.0.113.40/24" in m.profile().read_text()


def test_anyOtherPostUpIsRefusedAndNamed(tmp_path):
    m = Machine(tmp_path, INSTALLER + "    post-up ip route add 203.0.113.0/24 via 192.0.2.2 || true\n")
    before = m.tree()
    res = m.run("adopt")
    said = res.stderr + "".join(m.calls())
    assert m.tree() == before
    assert "enp0s1" in said and "post-up" in said and "ip addr add" in said


@pytest.mark.parametrize("option", ["post-up", "up"])
def test_theValueOfARefusedLineNeverReachesALog(tmp_path, option):
    m = Machine(tmp_path, INSTALLER + f"    {option} curl -H 'Authorization: s3cret-token' http://example.invalid\n")
    res = m.run("adopt")
    assert "s3cret-token" not in res.stderr + res.stdout + "".join(m.calls())
    assert "enp0s1" in res.stderr and option in res.stderr
