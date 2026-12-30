"""Rename of the kiosk settings tool to taos-kiosk-settings."""

import os
import pathlib
import shutil
import subprocess

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
BIN = ROOT / "session" / "bin"
WRAPPER = BIN / "taos-kiosk-keyboard"
TOOL = BIN / "taos-kiosk-settings"
OLD = BIN / "taos-session"
INSTALL = ROOT / "session" / "install-session.sh"


def test_tool_runs_under_new_name_and_usage_names_it():
    assert TOOL.exists()
    assert not OLD.exists()
    r = subprocess.run([str(TOOL)], capture_output=True, text=True, timeout=20)
    assert r.returncode == 2
    assert "taos-kiosk-settings" in r.stderr


def _make_env(tmp):
    bindir = tmp / "bin"
    bindir.mkdir()
    sq = tmp / "sqbin"
    sq.mkdir()
    (sq / "squeekboard").write_text("#!/bin/sh\nexit 0\n")
    os.chmod(sq / "squeekboard", 0o755)
    run = tmp / "run"
    run.mkdir()
    home = tmp / "home"
    (home / ".config").mkdir(parents=True)
    state = tmp / "state"
    state.mkdir()
    vcss = tmp / "variant.css"
    mcss = tmp / "metrics.css"
    vcss.write_text("/* v */\n")
    mcss.write_text("/* m */\n")
    tool_src = (
        "#!/bin/sh\n"
        "case \"$1\" in\n"
        "  resolve-theme) printf 'taos-default dark\\n%s\\n%s\\n' '%s' '%s'; exit 0 ;;\n"
        "esac\n"
        "exit 0\n"
    ) % (vcss, mcss, vcss, mcss)
    env = dict(os.environ,
               HOME=str(home),
               XDG_RUNTIME_DIR=str(run),
               TAOS_THEME_PATH=str(tmp / "pkgs"),
               TAOS_SESSION_STATE_DIR=str(state),
               TAOS_KEYBOARD_BIN_DIRS=str(sq))
    (state / "theme").write_text("taos-default dark\n")
    return bindir, sq, env, tool_src


def test_keyboard_finds_settings_beside_itself(tmp_path):
    bindir, sq, env, tool_src = _make_env(tmp_path)
    shutil.copy(WRAPPER, bindir / "taos-kiosk-keyboard")
    (bindir / "taos-kiosk-settings").write_text(tool_src)
    os.chmod(bindir / "taos-kiosk-settings", 0o755)
    (tmp_path / "pkgs").mkdir()
    shutil.copytree(ROOT / "session" / "themes" / "taos-default", tmp_path / "pkgs" / "taos-default")
    env2 = dict(env)
    env2.pop("TAOS_KIOSK_SETTINGS", None)
    r = subprocess.run([str(bindir / "taos-kiosk-keyboard")], env=env2,
                       capture_output=True, text=True, timeout=20)
    assert r.returncode == 0, r.stderr
    assert "taos-kiosk-settings not found" not in r.stderr, r.stderr
    assert "taos-session not found" not in r.stderr, r.stderr


def test_keyboard_finds_settings_by_name(tmp_path):
    wrapdir = tmp_path / "wrap"
    tooldir = tmp_path / "tool"
    wrapdir.mkdir()
    tooldir.mkdir()
    shutil.copy(WRAPPER, wrapdir / "taos-kiosk-keyboard")
    bindir, sq, env, tool_src = _make_env(tmp_path)
    (tooldir / "taos-kiosk-settings").write_text(tool_src)
    os.chmod(tooldir / "taos-kiosk-settings", 0o755)
    (tmp_path / "pkgs").mkdir(exist_ok=True)
    shutil.copytree(ROOT / "session" / "themes" / "taos-default", tmp_path / "pkgs" / "taos-default")
    env2 = dict(env)
    env2["PATH"] = str(tooldir) + ":" + env2["PATH"]
    env2.pop("TAOS_KIOSK_SETTINGS", None)
    r = subprocess.run([str(wrapdir / "taos-kiosk-keyboard")], env=env2,
                       capture_output=True, text=True, timeout=20)
    assert r.returncode == 0, r.stderr
    assert "taos-kiosk-settings not found" not in r.stderr, r.stderr
    assert "taos-session not found" not in r.stderr, r.stderr


OURS = b"#!/bin/sh\n# taos-session -- per-device session settings: x\nexit 0\n"


def _run_removal(root):
    """The removal step of the installer itself, with *root* as the target."""
    text = INSTALL.read_text()
    start = text.index("OLD_SESSION=")
    block = text[start:text.index("\nfi\n", start) + 4]
    subprocess.run(["sh", "-eu", "-c", block], env={"PATH": os.environ["PATH"], "DESTDIR": str(root)},
                   check=True, timeout=20)


def _bin(root, *, new_tool=True):
    d = root / "usr" / "local" / "bin"
    d.mkdir(parents=True)
    if new_tool:
        shutil.copy(TOOL, d / "taos-kiosk-settings")
    return d


def test_our_old_script_goes_and_a_second_run_passes(tmp_path):
    old = _bin(tmp_path) / "taos-session"
    old.write_bytes(OURS)
    _run_removal(tmp_path)
    assert not old.exists()
    _run_removal(tmp_path)


@pytest.mark.parametrize("content", [b"\x7fELF\n\x00binary", b"#!/bin/sh\n# other\nexit 0\n"])
def test_another_program_under_the_old_name_stays(tmp_path, content):
    old = _bin(tmp_path) / "taos-session"
    old.write_bytes(content)
    _run_removal(tmp_path)
    assert old.read_bytes() == content


def test_a_link_stays_also_when_it_leads_to_our_old_script(tmp_path):
    target = tmp_path / "ours"
    target.write_bytes(OURS)
    old = _bin(tmp_path) / "taos-session"
    old.symlink_to(target)
    _run_removal(tmp_path)
    assert old.is_symlink() and target.read_bytes() == OURS


def test_without_the_new_tool_the_old_one_stays(tmp_path):
    old = _bin(tmp_path, new_tool=False) / "taos-session"
    old.write_bytes(OURS)
    _run_removal(tmp_path)
    assert old.read_bytes() == OURS
