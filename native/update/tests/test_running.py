"""Restarting the shell pieces. The first tests use a made-up /proc and signal nothing, so they run everywhere.
The rest use real processes: the real taos-shell-session supervises copies of real programs, and an update restarts
them. Those end processes, so they run only in a throwaway container or CI runner (TAOS_UPDATE_PROCESS_TESTS=1)."""
import os
import re
import shutil
import subprocess
import time
from pathlib import Path

import pytest

from taos_update import layout, restart, session

process = pytest.mark.skipif(os.environ.get("TAOS_UPDATE_PROCESS_TESTS") != "1",
                             reason="ends processes: container or CI only")
SESSION = Path(__file__).resolve().parents[2] / "shell/taos-shell-session"


# ---- with a made-up /proc: nothing is signalled
def pretend(cfg, uid, name, pid, exe=None):
    """A supervised piece: its pid file, and the /proc entry of the program it runs."""
    state = cfg.root / f"run/user/{uid}/taos-shell"
    state.mkdir(parents=True, exist_ok=True)
    (state / f"{name}.pid").write_text(f"{pid}\n")
    program = cfg.opt / "shell/bin" / name
    if exe is None and not program.exists():                 # a piece with no program in the version is not waited for
        program.parent.mkdir(parents=True, exist_ok=True)
        program.write_text("")
        program.chmod(0o755)
    proc = cfg.proc_dir / str(pid)
    proc.mkdir(parents=True, exist_ok=True)
    (proc / "status").write_text(f"Uid:\t{uid}\t{uid}\n")
    (proc / "exe").unlink(missing_ok=True)
    os.symlink(exe or f"{cfg.opt}/versions/one/shell/bin/{name}", proc / "exe")


def test_only_the_persons_own_programs_from_opt_taos_count(cfg):
    pretend(cfg, 1000, "taos-bar", 11)
    pretend(cfg, 1000, "taos-dock", 12, exe="/usr/bin/sleep")
    assert restart.running(cfg, 1000) == {"taos-bar": 11}
    link = cfg.root / "run/user/1000/taos-shell/taos-bar.pid"
    link.unlink()
    os.symlink("/proc/self/stat", link)
    assert restart.running(cfg, 1000) == {}, "a link in the person's folder is not followed"


def test_one_shot_pieces_are_neither_restarted_nor_waited_for(cfg, monkeypatch):
    """A piece whose clean exit is final (taos-session, ...) may never come back; it must not fail an update."""
    pretend(cfg, 1000, "taos-bar", 11)
    for number, name in enumerate(sorted(session.AUTOMATIC), 20):
        pretend(cfg, 1000, name, number)
    signalled = []

    def term(c, pid, uid):
        signalled.append(pid)
        if pid == 11:
            pretend(c, uid, "taos-bar", 111)                 # its supervisor starts the new one
        else:
            (c.proc_dir / str(pid) / "status").unlink()      # exits and stays away

    monkeypatch.setattr(restart, "_term", term)
    monkeypatch.setattr(restart, "STEP", 0.01)
    assert restart.restart(cfg, 1000, settle=1, stay=0.05) == (True, "")
    assert signalled == [11]


def test_the_one_shot_list_is_the_session_scripts():
    text = SESSION.read_text()
    listed = set(re.search(r"^ONESHOT=\$\{TAOS_SHELL_ONESHOT:-([^}]*)\}", text, re.M).group(1).split())
    listed |= set(re.findall(r'ONESHOT="\$ONESHOT ([\w-]+)"', text))
    assert listed == session.AUTOMATIC


# ---- with real processes


def version(cfg, vid, bar="/usr/bin/sleep"):
    base = cfg.opt / "versions" / vid
    (base / "shell/bin").mkdir(parents=True)
    (base / "qt/plugins").mkdir(parents=True)
    shutil.copy(bar, base / "shell/bin/taos-bar")
    shutil.copy("/usr/bin/sleep", base / "shell/bin/taos-dock")


@pytest.fixture
def desktop(cfg, tmp_path, request):
    with_sso = getattr(request, "param", False)
    version(cfg, "one")
    layout.point_current(cfg, "one")
    for name in ("shell", "qt"):
        os.symlink(f"current/{name}", cfg.opt / name)
    uid = os.getuid()
    runtime = cfg.root / f"run/user/{uid}"
    runtime.mkdir(parents=True)
    env_file = tmp_path / "shell.env"
    env_file.write_text(f"QT_PLUGIN_PATH={cfg.opt}/qt/plugins\n")
    env = {"PATH": "/usr/bin:/bin", "XDG_RUNTIME_DIR": str(runtime), "TAOS_SHELL_ENV_FILE": str(env_file),
           "TAOS_SHELL_BIN_DIR": str(cfg.opt / "shell/bin"), "TAOS_SHELL_COMPONENTS": "taos-bar taos-dock",
           "TAOS_SHELL_ARGS_TAOS_BAR": "600", "TAOS_SHELL_ARGS_TAOS_DOCK": "600", "TAOS_SHELL_NO_SSO": "1",
           "TAOS_SHELL_NO_PLUGINS": "1", "TAOS_SHELL_NO_AGENT": "1", "TAOS_QT_LINK": str(cfg.opt / "qt")}
    if with_sso:   # a stand-in taos-session, under /opt/taos like the real one, that exits 0 on SIGTERM as it did
        script = tmp_path / "sso.sh"
        script.write_text("trap 'exit 0' TERM\nwhile :; do sleep 0.2; done\n")
        shutil.copy("/bin/sh", cfg.opt / "versions/one/shell/bin/taos-session")
        del env["TAOS_SHELL_NO_SSO"]
        env.update(PATH=f"{cfg.opt}/shell/bin:/usr/bin:/bin", TAOS_SHELL_ARGS_TAOS_SESSION=str(script),
                   TAOS_SHELL_SYSTEMCTL="false")
    cfg.proc_dir = Path("/proc")
    with open(tmp_path / "session.log", "w") as log:      # not a pipe: the supervisors keep it open
        subprocess.run(["sh", str(SESSION), "start"], env=env, check=True, stdout=log, stderr=log, timeout=30)
    deadline = time.monotonic() + 10
    while len(restart.running(cfg, uid)) < 2 + with_sso and time.monotonic() < deadline:
        time.sleep(0.2)
    yield cfg, uid
    subprocess.run(["sh", str(SESSION), "stop"], env=env, check=False, stdout=subprocess.DEVNULL,
                   stderr=subprocess.DEVNULL, timeout=30)


def plugin_path(pid):
    env = Path(f"/proc/{pid}/environ").read_bytes().split(b"\0")
    return next(v for v in env if v.startswith(b"QT_PLUGIN_PATH=")).decode().split("=", 1)[1]


@process
def test_pieces_come_back_from_the_new_version_and_stay_pinned_to_it(desktop):
    cfg, uid = desktop
    before = restart.running(cfg, uid)
    assert set(before) == {"taos-bar", "taos-dock"}
    assert plugin_path(before["taos-bar"]) == f"{cfg.opt}/versions/one/qt/plugins"
    version(cfg, "two")
    layout.point_current(cfg, "two")
    assert plugin_path(before["taos-bar"]).endswith("versions/one/qt/plugins"), "a running program is not moved"
    assert restart.restart(cfg, uid, settle=20, stay=3) == (True, "")
    after = restart.running(cfg, uid)
    assert all(after[n] != before[n] for n in before)
    assert os.readlink(f"/proc/{after['taos-bar']}/exe") == f"{cfg.opt}/versions/two/shell/bin/taos-bar"
    assert plugin_path(after["taos-bar"]) == f"{cfg.opt}/versions/two/qt/plugins"


@process
@pytest.mark.parametrize("desktop", [True], indirect=True)
def test_an_update_passes_while_the_sign_in_service_runs(desktop):
    cfg, uid = desktop
    before = restart.running(cfg, uid)
    assert set(before) == {"taos-bar", "taos-dock", "taos-session"}
    version(cfg, "two")
    layout.point_current(cfg, "two")
    assert restart.restart(cfg, uid, settle=10, stay=3) == (True, "")
    after = restart.running(cfg, uid)
    assert after["taos-session"] == before["taos-session"] and after["taos-bar"] != before["taos-bar"]


@process
def test_a_bar_that_does_not_start_is_named(desktop):
    cfg, uid = desktop
    version(cfg, "bad", bar="/usr/bin/false")
    layout.point_current(cfg, "bad")
    ok, why = restart.restart(cfg, uid, settle=8, stay=3)
    assert not ok and "taos-bar did not start" == why


@process
def test_a_piece_only_the_other_version_has_is_left_running(desktop):
    cfg, uid = desktop
    before = restart.running(cfg, uid)
    version(cfg, "two")
    (cfg.opt / "versions/two/shell/bin/taos-dock").unlink()
    layout.point_current(cfg, "two")
    assert restart.restart(cfg, uid, settle=10, stay=3) == (True, "")
    after = restart.running(cfg, uid)
    assert after["taos-dock"] == before["taos-dock"] and after["taos-bar"] != before["taos-bar"]


@process
def test_no_desktop_running_is_not_a_pass(cfg):
    assert restart.restart(cfg, os.getuid())[0] is False
