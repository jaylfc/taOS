"""``taos-network adopt-verify``: after the start, the new way proves itself or the old way comes back."""

from __future__ import annotations

import pytest

from tests.helpers.netroot import INSTALLER, Machine
from tests.test_distro_network_adopt import crash_after


def booted(tmp_path, **facts) -> tuple[Machine, dict]:
    m = Machine(tmp_path)
    before = m.tree()
    m.set(**facts)
    assert m.run("adopt").returncode == 0
    res = m.run("adopt-verify")
    assert res.returncode == 0, res.stderr
    return m, before


def assert_kept(m: Machine):
    assert m.journal() is None and m.done()
    assert "enp0s1" not in m.read("etc/network/interfaces")
    assert not m.mark()


def assert_old_way(m: Machine, before: dict, marked: bool):
    assert m.tree() == before
    assert m.journal() is None
    assert any("ifup enp0s1" in c for c in m.calls()), m.calls()
    assert m.mark() is marked


def test_newWayProvenIsKept(tmp_path):
    m, _ = booted(tmp_path)
    assert_kept(m)
    m.set(new_ok=False)
    assert m.run("adopt-verify").returncode == 0
    assert_kept(m)  # judged once


def test_brokenNewWayBringsTheOldBackAndSetsTheMark(tmp_path):
    m, before = booted(tmp_path, new_ok=False)
    assert_old_way(m, before, marked=True)
    m.set(new_ok=True)
    assert m.run("adopt").returncode == 0
    assert m.tree() == before


def test_aChangedConfigurationIsTriedAgain(tmp_path):
    m, _ = booted(tmp_path, new_ok=False)
    m.set(new_ok=True)
    m.write("etc/network/interfaces", INSTALLER + "    mtu 1480\n")
    assert m.run("adopt").returncode == 0
    assert m.profile().is_file()


def test_bothWaysBrokenSetsNoMark(tmp_path):
    m, before = booted(tmp_path, new_ok=False, old_ok=False)
    assert_old_way(m, before, marked=False)
    m.set(new_ok=True, old_ok=True)
    assert m.run("adopt").returncode == 0
    assert m.run("adopt-verify").returncode == 0
    assert_kept(m)


def test_noLinkIsNotJudged(tmp_path):
    m = Machine(tmp_path)
    m.port_dir("enp0s1", carrier="0")
    m.set(new_ok=False)
    m.run("adopt")
    assert m.run("adopt-verify").returncode == 0
    assert m.journal()["phase"] == "switched" and m.profile().is_file()
    m.port_dir("enp0s1", carrier="1")
    m.run("adopt-verify")
    assert m.journal() is None and m.mark()


def test_gatewayThatIgnoresPingCountsWhenItAnswersArp(tmp_path):
    m, _ = booted(tmp_path, ping=False, neigh="REACHABLE")
    assert_kept(m)
    assert any(c.startswith("ip neigh") and ("flush" in c or "del" in c) for c in m.calls())


def test_anOldNeighbourEntryDoesNotCount(tmp_path):
    m, before = booted(tmp_path, ping=False, neigh="STALE")
    assert m.tree() == before


def test_nameServerThatAnsweredOnlyTheOldWayBringsItBack(tmp_path):
    m, before = booted(tmp_path, dns="old")
    assert_old_way(m, before, marked=True)


def test_nameServerSilentBothWaysIsNoJudgement(tmp_path):
    m, before = booted(tmp_path, dns="none")
    assert_old_way(m, before, marked=False)


def test_missingExtraAddressFailsTheProof(tmp_path):
    m = Machine(tmp_path, INSTALLER + "    post-up ip addr add 203.0.113.40/24 dev enp0s1\n")
    before = m.tree()
    m.run("adopt")
    m.run("adopt-verify")
    assert m.tree() == before


def test_wayBackRunsIfupInItsOwnUnitAfterRestoringTheFile(tmp_path):
    m = Machine(tmp_path)
    m.set(new_ok=False)
    m.run("adopt")
    (m.root / "run/systemd/system").mkdir(parents=True)
    m.run("adopt-verify")
    run = [c for c in m.calls() if c.startswith("systemd-run") and "ifup enp0s1" in c]
    assert run and "--unit=taos-ifup-enp0s1" in run[0]


@pytest.mark.timeout(600)
def test_cutDuringTheWayBackIsFinishedAtTheNextStart(tmp_path):
    steps = 0
    while True:
        (tmp_path / str(steps)).mkdir()
        m = Machine(tmp_path / str(steps))
        before = m.tree()
        m.set(new_ok=False)
        assert m.run("adopt").returncode == 0
        rc = crash_after(m, steps, "adopt-verify")
        if rc != 77:
            break
        putting_back = m.journal() is not None and m.journal()["phase"] in ("reverting", "reverted")
        seen = len(m.calls())
        assert m.run("adopt").returncode == 0
        if putting_back:
            # udev ran before the stanza was back: an allow-hotplug port has to be raised by us
            assert any("start --no-block ifup@enp0s1.service" in c for c in m.calls()[seen:]), steps
        # either the old way is back, or the new one is adopted again and will be judged
        if m.profile().is_file():
            assert m.journal()["phase"] == "switched"
        else:
            assert m.tree() == before
        steps += 1
    assert steps >= 4
