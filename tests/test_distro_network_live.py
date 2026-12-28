"""The handover while the computer runs, and the switch of a port NetworkManager does not run."""

from __future__ import annotations

import subprocess

import pytest

from tests.helpers.netroot import CLI, INSTALLER, PKG, Machine

WIFI = "default via 198.51.100.2 dev wlo9 proto dhcp metric 600"
CABLE = "default via 192.0.2.2 dev enp0s1 proto dhcp metric 1002"
HIS = INSTALLER + "    mtu 1480\n    post-up ip addr add 203.0.113.40/24 dev enp0s1\n"


def his_machine(tmp_path, *routes) -> Machine:
    """One cable port in use by the installer's stanza, one empty and not in the file."""
    m = Machine(tmp_path, HIS)
    m.port_dir("eno2", carrier="0", mac="52:54:00:00:00:02")
    m.set(addresses=["192.0.2.15/24", "203.0.113.40/24"], mtu=1480)
    m.running(*routes)
    return m


def conf(m: Machine) -> str:
    return m.read("etc/NetworkManager/conf.d/50-taos.conf")


def test_portInUseMovesLiveWhenAnotherConnectionCarriesTheRoute(tmp_path):
    m = his_machine(tmp_path, WIFI, CABLE)
    res = m.run("adopt", "--live")
    assert res.returncode == 0, res.stderr
    assert m.done() and m.journal() is None
    prof = m.profile().read_text()
    assert "route-metric=1002" in prof, "Wi-Fi stays the first choice"
    assert "mtu=" not in prof and "203.0.113.40/24" in prof
    assert (m.tmp / "ifdown-saw").read_text() == "stanza", "the old tool lets go before its settings do"
    assert any(c.startswith("nmcli") and "connection up taos-cable-enp0s1" in c for c in m.calls())
    assert "except:interface-name:eno2" in conf(m) and "except:interface-name:enp0s1" in conf(m)


@pytest.mark.parametrize("routes,other_ok", [((CABLE,), True), ((CABLE, WIFI.replace("600", "2000")), True),
                                             ((WIFI, CABLE), False), ((), True)])
def test_theOnlyWorkingConnectionWaitsForTheNextStart(tmp_path, routes, other_ok):
    m = his_machine(tmp_path, *routes)
    m.set(other_ok=other_ok)
    before = m.tree()
    assert m.run("adopt", "--live").returncode == 0
    assert m.tree() == before and m.journal() is None
    assert not any(c.startswith("ifdown") for c in m.calls())


def test_finishInstallMovesTheOnlyConnectionWithItsProof(tmp_path):
    m = his_machine(tmp_path, CABLE)
    assert m.run("adopt", "--finish-install").returncode == 0
    assert m.done() and "enp0s1" not in m.read("etc/network/interfaces")


def test_finishInstallGoesBackWhenTheNewWayFails(tmp_path):
    m = his_machine(tmp_path, CABLE)
    m.set(new_ok=False)
    before = m.read("etc/network/interfaces")
    assert m.run("adopt", "--finish-install").returncode == 0
    assert m.read("etc/network/interfaces") == before and m.mark() and not m.done()
    assert not m.profile().exists()


def test_portWithNoCableMovesAtOnce(tmp_path):
    m = Machine(tmp_path)
    m.port_dir("enp0s1", carrier="0")
    m.running()
    assert m.run("adopt", "--live").returncode == 0
    assert m.done() and m.journal() is None and m.profile().is_file()


def test_aLaterTakeoverKeepsTheEarlierWayBack(tmp_path):
    original = INSTALLER + "\nallow-hotplug eno2\niface eno2 inet dhcp\n"
    m = Machine(tmp_path, original)
    m.port_dir("eno2", carrier="0", mac="52:54:00:00:00:02")
    m.running(CABLE)
    assert m.run("adopt", "--live").returncode == 0
    assert m.done() == ["done-eno2.json"]
    assert m.run("adopt", "--finish-install").returncode == 0
    assert m.done() == ["done-eno2.json", "done-enp0s1.json"]
    assert m.run("undo-cable").returncode == 0
    for line in ("iface enp0s1 inet dhcp", "iface eno2 inet dhcp", "allow-hotplug eno2"):
        assert line in m.read("etc/network/interfaces")
    assert not m.done()


def test_aDebianRunByNetworkManagerKeepsItsPorts(tmp_path):
    m = Machine(tmp_path, "source /etc/network/interfaces.d/*\nauto lo\niface lo inet loopback\n")
    m.running(CABLE)
    assert m.run("setup").returncode == 0
    assert "type:bridge" in conf(m) and "*" not in conf(m).split("unmanaged-devices=")[1].split(";")[0]
    before = m.tree()
    assert m.run("adopt", "--finish-install").returncode == 0
    assert m.tree() == before


def test_aPortInABridgeIsNotHandedToNetworkManager(tmp_path):
    m = Machine(tmp_path, "auto br0\niface br0 inet dhcp\n    bridge_ports enp0s1\n")
    assert m.run("setup").returncode == 0
    assert "except:interface-name:enp0s1" not in conf(m)


# ------------------------------------------------------------------------ port-off / port-on

def test_portOffStaysOffAndComesBack(tmp_path):
    m = Machine(tmp_path)
    before = m.read("etc/network/interfaces")
    assert m.run("port-off", "enp0s1").returncode == 0
    assert (m.root / "var/lib/taos/network/off/enp0s1").exists()
    hook = m.root / "etc/network/if-pre-up.d/taos-port-off"
    assert hook.stat().st_mode & 0o111
    assert m.read("etc/network/interfaces") == before, "the old configuration is not rewritten"
    assert "ip link set dev enp0s1 down" in m.calls() and "ifdown enp0s1" in m.calls()
    assert m.run("ports-apply").returncode == 0
    assert m.run("port-on", "enp0s1").returncode == 0
    assert not (m.root / "var/lib/taos/network/off/enp0s1").exists()
    assert "ip link set dev enp0s1 up" in m.calls()


@pytest.mark.parametrize("args", [("br0",), ("veth12",), ("tailscale0",), ("wlo1",), ("../x",),
                                  ("-a",), ("nothere",), (), ("enp0s1", "eno2")])
def test_portOffRefusesEverythingThatIsNotOneRealCablePort(tmp_path, args):
    m = Machine(tmp_path)
    m.port_dir("wlo1", wireless=True)
    for virtual in ("br0", "veth12", "tailscale0"):
        (m.root / "sys/class/net" / virtual).mkdir()
        (m.root / "sys/class/net" / virtual / "type").write_text("1\n")
    before = m.tree()
    assert m.run("port-off", *args).returncode != 0
    assert m.tree() == before and not any("link set" in c for c in m.calls())


def test_thePersonAtTheDesktopNeedsNoPassword():
    share = PKG / "usr/share/polkit-1"
    rules = (share / "rules.d/49-taos-network.rules").read_text()
    for word in ("subject.local && subject.active", "network-control", "settings.modify.system"):
        assert word in rules
    actions = (share / "actions/my.taos.network.port.policy").read_text()
    assert actions.count("<allow_active>yes</allow_active>") == 2 and "take-cable" not in actions
    assert (PKG / "usr/lib/systemd/system/multi-user.target.wants/taos-network-ports.service").is_symlink()


def test_switchedOffStaysOffWhenTheStartMovesTheRest(tmp_path):
    m = Machine(tmp_path)
    assert m.run("port-off", "enp0s1").returncode == 0
    (m.tmp / "ifup-done").unlink(missing_ok=True)
    assert m.run("adopt").returncode == 0
    assert not m.done() and m.journal() is None and "enp0s1" in m.read("etc/network/interfaces")


def test_aHandoverThatCannotBeWrittenTakesThePortUpAgain(tmp_path):
    m = his_machine(tmp_path, WIFI, CABLE)
    (m.root / "etc/NetworkManager").mkdir(parents=True, exist_ok=True)
    (m.root / "etc/NetworkManager/system-connections").rmdir()
    (m.root / "etc/NetworkManager/system-connections").write_text("")  # no profile can be written
    before = m.read("etc/network/interfaces")
    assert m.run("adopt", "--live").returncode == 0
    assert m.read("etc/network/interfaces") == before and m.journal() is None
    assert "ifup enp0s1" in " ".join(m.calls())


def test_aCutWhilePuttingTheRecordAsideDoesNotStopLaterTakeovers(tmp_path):
    m = Machine(tmp_path, INSTALLER + "\nallow-hotplug eno2\niface eno2 inet dhcp\n")
    m.port_dir("eno2", carrier="0", mac="52:54:00:00:00:02")
    m.running(CABLE)
    assert m.run("adopt", "--live").returncode == 0
    adopt_dir = m.root / "var/lib/taos/network/adopt"
    record = (adopt_dir / "done-eno2.json").read_text()
    (adopt_dir / "journal.json").write_text(record)  # the cut: both files exist
    assert m.run("adopt", "--finish-install").returncode == 0
    assert m.done() == ["done-eno2.json", "done-enp0s1.json"] and m.journal() is None


def test_removingThePackageSwitchesEveryPortBackOn(tmp_path):
    m = Machine(tmp_path)
    assert m.run("port-off", "enp0s1").returncode == 0
    assert m.run("adopt-release").returncode == 0
    assert not (m.root / "var/lib/taos/network/off/enp0s1").exists()
    assert not (m.root / "etc/network/if-pre-up.d/taos-port-off").exists()


def unreadable_carrier(m: Machine, iface: str = "enp0s1") -> None:
    """As sysfs does for a port that is down: reading fails, and not because the file is missing."""
    carrier = m.root / "sys/class/net" / iface / "carrier"
    carrier.unlink()
    carrier.mkdir()


def test_anUnreadableCarrierIsNotAnEmptyPort(tmp_path):
    m = Machine(tmp_path)
    unreadable_carrier(m)
    m.running(CABLE)
    before = m.read("etc/network/interfaces")
    res = m.run("adopt", "--live")
    assert res.returncode == 0, res.stderr
    assert m.read("etc/network/interfaces") == before and not m.done() and m.journal() is None


def test_anUnreadableCarrierLeavesTheCheckForLater(tmp_path):
    m = Machine(tmp_path)
    assert m.run("adopt").returncode == 0
    unreadable_carrier(m)
    res = m.run("adopt-verify")
    assert res.returncode == 0, res.stderr
    assert m.journal()["phase"] == "switched" and not m.mark()


def test_aCallerThatWentAwayDoesNotStopTheHandover(tmp_path):
    """--finish-install pipes stderr to its caller; a dropped shell must not end the handover half way."""
    m = his_machine(tmp_path, CABLE)
    with open("/dev/full", "w") as gone:
        res = subprocess.run(["sh", str(CLI), "adopt", "--finish-install"], env=m.env(), stderr=gone,
                             stdout=subprocess.DEVNULL, timeout=60)
    assert res.returncode == 0
    assert m.done() and m.journal() is None
