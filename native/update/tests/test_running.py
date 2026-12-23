"""With real processes: the real taos-shell-session supervises copies of real programs, and an update restarts
them. These end processes, so they run only in a throwaway container or CI runner (TAOS_UPDATE_PROCESS_TESTS=1)."""
import os
import shutil
import subprocess
import time
from pathlib import Path

import pytest

from taos_update import layout, restart

pytestmark = pytest.mark.skipif(os.environ.get("TAOS_UPDATE_PROCESS_TESTS") != "1",
                                reason="ends processes: container or CI only")
SESSION = Path(__file__).resolve().parents[2] / "shell/taos-shell-session"


def version(cfg, vid, bar="/usr/bin/sleep"):
    base = cfg.opt / "versions" / vid
    (base / "shell/bin").mkdir(parents=True)
    (base / "qt/plugins").mkdir(parents=True)
    shutil.copy(bar, base / "shell/bin/taos-bar")
    shutil.copy("/usr/bin/sleep", base / "shell/bin/taos-dock")


@pytest.fixture
def desktop(cfg, tmp_path):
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
    cfg.proc_dir = Path("/proc")
    with open(tmp_path / "session.log", "w") as log:      # not a pipe: the supervisors keep it open
        subprocess.run(["sh", str(SESSION), "start"], env=env, check=True, stdout=log, stderr=log, timeout=30)
    deadline = time.monotonic() + 10
    while len(restart.running(cfg, uid)) < 2 and time.monotonic() < deadline:
        time.sleep(0.2)
    yield cfg, uid
    subprocess.run(["sh", str(SESSION), "stop"], env=env, check=False, stdout=subprocess.DEVNULL,
                   stderr=subprocess.DEVNULL, timeout=30)


def plugin_path(pid):
    env = Path(f"/proc/{pid}/environ").read_bytes().split(b"\0")
    return next(v for v in env if v.startswith(b"QT_PLUGIN_PATH=")).decode().split("=", 1)[1]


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


def test_a_bar_that_does_not_start_is_named(desktop):
    cfg, uid = desktop
    version(cfg, "bad", bar="/usr/bin/false")
    layout.point_current(cfg, "bad")
    ok, why = restart.restart(cfg, uid, settle=8, stay=3)
    assert not ok and "taos-bar did not start" == why


def test_no_desktop_running_is_not_a_pass(cfg):
    assert restart.restart(cfg, os.getuid())[0] is False
