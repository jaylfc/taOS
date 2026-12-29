"""Caller rule, component lists, temperature, session package guard, the verb list."""
import json
import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from taos_update import caller, cli, components, prove, session, temperature
from taos_update.config import UpdateError

HERE = Path(__file__).parent
PKG = HERE.parent
RB_ALL = (HERE / "fixtures/kwin-shell.env.rb-all").read_text()
NATIVE = (PKG.parent / "kwin/profiles/desktop/shell.env").read_text()


# ---- who may call
def fake_loginctl(tmp_path, active, sessions):
    table = tmp_path / "sessions.json"
    table.write_text(json.dumps(sessions))
    tool = tmp_path / "loginctl"
    tool.write_text(f"""#!/usr/bin/env python3
import json, sys
s = json.load(open({str(table)!r}))
a = sys.argv[1:]
if a[0] == "show-seat":
    print({active!r})
elif a[0] == "list-sessions":
    print("\\n".join(f"{{k}} x" for k in s))
else:
    print("\\n".join(f"{{k}}={{v}}" for k, v in s[a[1]].items()))
""")
    tool.chmod(0o755)
    return str(tool)


def sess(user, seat="seat0", state="active", cls="user"):
    return {"User": str(user), "Class": cls, "State": state, "Seat": seat}


@pytest.mark.parametrize("active,sessions,want", [
    ("5", {"5": sess(1000), "9070": sess(1000, seat="")}, 1000),     # his desktop: seatless shells beside seat0
    ("5", {"5": sess(1000), "7": sess(1001, seat="")}, 1000),        # another person over ssh changes nothing
    ("5", {"5": sess(1000), "7": sess(1001, seat="seat1")}, None),   # two people active: cannot tell
    ("", {"5": sess(1000)}, None),
    ("5", {"5": sess(988, cls="greeter")}, None),
    ("5", {"5": sess(1000, state="closing")}, None),
])
def test_seat_owner_refuses_when_it_cannot_tell(tmp_path, active, sessions, want):
    assert caller.seat_owner(fake_loginctl(tmp_path, active, sessions)) == want


def test_no_logind_is_a_refusal(tmp_path):
    assert caller.seat_owner(str(tmp_path / "missing")) is None


def test_the_verbs_and_what_may_run_without_a_password_are_pinned():
    assert cli.VERBS == ("status", "check", "install", "back", "recover", "watch")      # watch: root only, no polkit
    policy = (PKG / "polkit/org.taos.update.policy").read_text()
    assert re.findall(r'argv1">(\w+)<', policy) == ["install", "back"]
    assert re.findall(r'<action id="([^"]+)"', policy) == ["org.taos.update.install", "org.taos.update.back"]
    assert re.findall(r"<allow_\w+>(\w+)<", policy) == ["auth_admin"] * 6
    rules = (PKG / "polkit/49-taos-update.rules").read_text()
    assert re.findall(r'"(org\.[\w.]+)"', rules) == ["org.taos.update.install", "org.taos.update.back"]
    assert rules.count("polkit.Result.YES") == 1


@pytest.mark.parametrize("argv", [[], ["recover", "x"], ["install"], ["install", "../x"], ["install", "a" * 40, "-x"],
                                  ["install-unsigned", "a" * 40], ["check", "--url", "http://x"]])
def test_cli_takes_nothing_else(argv, cfg):
    assert cli.main(argv, cfg) == 2


# ---- the component list
def test_his_list_is_one_we_shipped_so_he_gets_the_versions_list():
    got = components.merge(RB_ALL, NATIVE, None, set())
    assert components.listed(got) == components.listed(NATIVE)
    assert {"taos-notifyd", "taos-toasts"} <= set(components.listed(got))
    for line in RB_ALL.splitlines():
        if line.startswith("TAOS_SHELL_ARGS_"):
            assert line in got


def test_a_list_of_the_persons_own_keeps_it_and_adds_what_is_new_unless_turned_off():
    mine = 'TAOS_SHELL_COMPONENTS="taos-bar my-widget"\n'
    new = 'TAOS_SHELL_COMPONENTS="taos-bar taos-dock taos-toasts taos-notifyd"\n'
    got = components.merge(mine, new, ["taos-bar", "taos-dock"], {"taos-notifyd"})
    assert components.listed(got) == ["taos-bar", "my-widget", "taos-toasts"]   # dock: they removed it


def test_first_install_stops_and_names_a_running_piece_the_new_list_lacks(cfg):
    state = cfg.root / "run/user/1000/taos-shell"
    state.mkdir(parents=True)
    for name in ("taos-bar", "taos-overview-desktop", "taos-session"):
        (state / f"supervisor-{name}.pid").write_text("1")
    env = cfg.opt / "kwin/shell.env"
    env.parent.mkdir(parents=True)
    env.write_text(RB_ALL)

    class Step(session.Install):
        def __init__(self, text):
            self.text = text

        def new_shell_env(self):
            return self.text

    with_it = 'TAOS_SHELL_COMPONENTS="taos-bar taos-overview-desktop"\n'
    assert session.lost_components(cfg, Step(with_it), 1000) == []
    without = 'TAOS_SHELL_COMPONENTS="taos-bar taos-notifyd"\n'
    assert session.lost_components(cfg, Step(without), 1000) == ["taos-overview-desktop"]
    assert session.lost_components(cfg, Step('TAOS_SHELL_COMPONENTS="taos-dock"\n'), 1000) == [
        "taos-bar", "taos-overview-desktop"]


# ---- temperature
@pytest.mark.parametrize("temp,speed", [(None, 20e6), (70, 20e6), (70.9, 4e6), (72, 4e6), (73.84, 4e6),
                                        (73.85, 0), (80, 0)])
def test_the_gate_on_his_drive(temp, speed):
    assert temperature.rate(temp, 74.85) == speed


def test_a_hot_disk_waits_and_then_gives_up(cfg):
    waited = []
    pacer = temperature.Pacer(cfg, reader=lambda: (76.0, 74.85, True), sleep=waited.append)
    with pytest.raises(UpdateError, match="too warm"):
        pacer(1)
    assert sum(waited) >= 600


def test_an_nvme_disk_without_a_reading_is_refused(cfg):
    with pytest.raises(UpdateError, match="cannot be read"):
        temperature.Pacer(cfg, reader=lambda: (None, 75, True))(1)


# ---- the session package
@pytest.mark.parametrize("plan,ok", [
    ("Inst taos-desktop-session [0.2.0] (0.2.1 local)\nInst cosign (2.5 Debian)\n", True),
    ("Remv greetd [1]\n", False), ("Inst kwin-wayland [6.3.6] (6.4 Debian)\n", False)])
def test_a_session_package_may_not_change_other_installed_packages(cfg, monkeypatch, plan, ok):
    monkeypatch.setattr(session, "_run", lambda command, what: plan)
    if ok:
        session.Install(cfg, Path("x.deb"), None)
    else:
        with pytest.raises(UpdateError, match="nothing was installed"):
            session.Install(cfg, Path("x.deb"), None)


def test_an_unconfirmed_session_package_is_put_back_after_two_boots(cfg):
    env = cfg.opt / "kwin/shell.env"
    env.parent.mkdir(parents=True)
    env.write_text("old")
    session.save_tree(cfg, cfg.state_dir / "undo/7")
    env.write_text("new")
    session.installed_boot_guard(cfg, "7")
    assert [session.boot_check(cfg) for _ in range(2)] == [False, False] and env.read_text() == "new"
    assert session.boot_check(cfg) is True and env.read_text() == "old"


def test_one_sign_in_confirms_it(cfg):
    session.installed_boot_guard(cfg, "7", os.getuid())
    (cfg.state_dir / f"confirm/{os.getuid()}").write_text("")
    assert session.boot_check(cfg) is False and not (cfg.state_dir / "unconfirmed.json").exists()


def test_the_session_files_outside_kwin_are_put_back_too(cfg):
    entry = cfg.root / "usr/share/wayland-sessions/taos-kwin.desktop"
    entry.parent.mkdir(parents=True)
    entry.write_text("old")
    info = cfg.root / "var/lib/dpkg/info/taos-desktop-session.list"
    info.parent.mkdir(parents=True, exist_ok=True)
    info.write_text("/.\n/usr/share\n/usr/share/wayland-sessions/taos-kwin.desktop\n/opt/taos/kwin/added\n")
    session.save_tree(cfg, cfg.state_dir / "undo/8")
    entry.write_text("new")
    added = cfg.opt / "kwin/added"
    added.parent.mkdir(parents=True)
    added.write_text("new file")
    session.restore_tree(cfg, cfg.state_dir / "undo/8")
    assert entry.read_text() == "old" and not added.exists()


def test_a_saved_copy_beside_a_program_is_not_tried_but_a_local_program_is(cfg):
    folder = cfg.root / "v/shell/bin"
    folder.mkdir(parents=True)
    for name in ("taos-bar", "taos-bar.before-pairing", "taos-mine"):
        (folder / name).write_bytes(b"\x7fELF")
    broken = ["sh", "-c", "echo 'error while loading shared libraries' >&2; exit 127", "--"]
    prove.prove(cfg, [folder / "taos-bar.before-pairing"], as_nobody=broken)
    with pytest.raises(UpdateError, match="taos-mine"):
        prove.prove(cfg, [folder / "taos-mine"], as_nobody=broken)


def test_after_a_restore_the_same_package_version_is_installed_again(cfg, monkeypatch):
    """dpkg still says the new version after the files were put back: found in the container run."""
    from taos_update import fetch
    monkeypatch.setattr(session, "installed_version", lambda c: "0.2.1+r9")
    monkeypatch.setattr(session, "_member", lambda deb, path: session.SAYS_SO)
    monkeypatch.setattr(fetch, "large", lambda url, path, sha, pace: None)
    monkeypatch.setattr(session, "_run", lambda command, what:
                        "Package: taos-desktop-session\nVersion: 0.2.1+r9\n" if "-f" in command else "")
    manifest = {"release": "native-x", "session_deb": {"name": "s.deb", "sha256": "0", "version": "0.2.1+r9"}}
    assert session.step(cfg, manifest, cfg.root, None) is None
    session.save_tree(cfg, cfg.state_dir / "undo/9")
    session.restore_tree(cfg, cfg.state_dir / "undo/9")
    assert isinstance(session.step(cfg, manifest, cfg.root, None), session.Install)


def test_the_lost_component_check_refuses_when_it_cannot_tell(cfg, tmp_path):
    with pytest.raises(UpdateError, match="cannot be found"):
        session.lost_components(cfg, None, None)
    empty = tmp_path / "empty"
    (empty / "DEBIAN").mkdir(parents=True)
    (empty / "DEBIAN/control").write_text("Package: x\nVersion: 1\nArchitecture: all\nMaintainer: x\nDescription: x\n")
    subprocess.run(["dpkg-deb", "-b", str(empty), str(tmp_path / "x.deb")], check=True, capture_output=True)
    step = session.Install.__new__(session.Install)
    step.deb = tmp_path / "x.deb"
    with pytest.raises(UpdateError, match="cannot be read"):
        step.new_shell_env()
