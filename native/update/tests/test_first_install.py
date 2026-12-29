"""first-install.sh with its tools stood in for: it installs the commit it was told to, or nothing."""
import json
import os
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "first-install.sh"
A, B = "a" * 40, "b" * 40


def run(tmp_path, args, offer=A, state="available", installed=None, unit=True):
    log = tmp_path / "log"
    stubs = tmp_path / "stubs"
    stubs.mkdir(exist_ok=True)
    check = {"state": state, "message": "", "offer": {"commit": offer} if state == "available" else None}
    tools = {
        "id": "echo 0",
        "apt-get": f'echo "apt-get $*" >>{log}\ncase " $* " in *" -s "*) echo "Inst pulled-in-too (1 Debian)";; esac',
        "dpkg-query": "exit 1",
        "systemd-run": f'echo "systemd-run $*" >>{log}',
        "program": f'echo "program $*" >>{log}\ncase $1 in\ncheck) echo \'{json.dumps(check)}\';;\n'
                   f'status) echo \'{json.dumps({"installed": installed})}\';;\nesac',
    }
    for name, body in tools.items():
        (stubs / name).write_text(f"#!/bin/sh\n{body}\n")
        (stubs / name).chmod(0o755)
    cgroup = tmp_path / "cgroup"
    cgroup.write_text("0::/system.slice/taos-update-first.service\n" if unit else "0::/user.slice\n")
    copy = tmp_path / "first-install.sh"
    copy.write_text(SCRIPT.read_text().replace("/usr/lib/taos/update/taos-desktop-update", str(stubs / "program"))
                    .replace("/proc/self/cgroup", str(cgroup))
                    .replace("/opt/taos/", f"{tmp_path}/opt/").replace("/var/lib/taos-update/", f"{tmp_path}/state/"))
    (tmp_path / "u.deb").write_bytes(b"deb")
    done = subprocess.run(["sh", str(copy), str(tmp_path / "u.deb"), *args], capture_output=True, text=True,
                          env={"PATH": f"{stubs}:/usr/bin:/bin"}, timeout=30)
    return done, log.read_text() if log.exists() else ""


@pytest.mark.parametrize("args", [[], ["abc123"], ["G" * 40], [A, "extra"]])
def test_without_the_expected_commit_nothing_is_touched(tmp_path, args):
    done, log = run(tmp_path, args)
    assert done.returncode != 0 and "commit" in done.stdout and log == ""


def test_another_commit_than_the_expected_one_is_refused(tmp_path):
    done, log = run(tmp_path, [A], offer=B)
    assert done.returncode != 0 and "program install" not in log
    assert done.stdout.strip().splitlines()[-1].startswith("RESULT: failed")
    assert any(x.startswith("apt-get remove ") and x.endswith(" taos-update") for x in log.splitlines())


def test_the_expected_commit_is_installed(tmp_path):
    done, log = run(tmp_path, [A])
    assert done.returncode == 0, done.stdout
    assert f"program install {A}" in log


@pytest.mark.parametrize("installed,ok", [(A[:7], True), (B[:7], False)])
def test_already_up_to_date_only_counts_for_the_expected_commit(tmp_path, installed, ok):
    done, _ = run(tmp_path, [A], state="up-to-date", installed=installed)
    assert (done.returncode == 0) is ok, done.stdout


def test_the_commit_goes_with_it_into_its_own_unit(tmp_path):
    done, log = run(tmp_path, [A], unit=False)
    assert done.returncode == 0 and log.startswith("systemd-run ") and log.strip().endswith(A)


def test_apt_shows_its_plan_and_adds_only_what_is_needed(tmp_path):
    done, log = run(tmp_path, [A])
    installs = [line for line in log.splitlines() if line.startswith("apt-get ") and " install " in line]
    assert len(installs) == 2 and " -s " in installs[0] and " -s " not in installs[1]
    for line in installs:
        assert "--no-remove" in line and "--no-install-recommends" in line and "DPkg::Lock::Timeout=" in line
    assert "pulled-in-too" in done.stdout and done.stdout.index("pulled-in-too") < done.stdout.index("installing ")


def test_a_failure_says_what_stays_behind(tmp_path):
    done, _ = run(tmp_path, [A], offer=B)
    assert "stay installed" in done.stdout


def test_the_updater_is_kept_while_an_update_is_half_way(tmp_path):
    (tmp_path / "state").mkdir()
    (tmp_path / "state/journal.json").write_text("{}")
    done, log = run(tmp_path, [A], offer=B)
    assert done.returncode != 0 and "apt-get remove" not in log and "is kept" in done.stdout
