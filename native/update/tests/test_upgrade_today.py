"""State written by the updater on the native branch before signed-out updates (6538de744), read by this one."""
import importlib
import importlib.util
import os
import subprocess
import sys
from pathlib import Path

import pytest

from outfix import A, B, C, INSTALLED, Calls, desk, hooks, kwin, opened, restarts, sign_in, update  # noqa: F401
from taos_update import apply, session, status

BEFORE = "6538de744"
REPO = Path(__file__).resolve().parents[3]


@pytest.fixture(scope="module")
def old(tmp_path_factory):
    folder = tmp_path_factory.mktemp("before")
    listed = subprocess.run(["git", "-C", str(REPO), "ls-tree", "--name-only", f"{BEFORE}:native/update/taos_update"],
                            capture_output=True, text=True)
    if listed.returncode:
        pytest.skip(f"a shallow checkout has no {BEFORE}")
    for name in listed.stdout.split():
        show = subprocess.run(["git", "-C", str(REPO), "show", f"{BEFORE}:native/update/taos_update/{name}"],
                              capture_output=True, check=True)
        (folder / name).write_bytes(show.stdout)
    spec = importlib.util.spec_from_file_location("updater_before", folder / "__init__.py",
                                                  submodule_search_locations=[str(folder)])
    sys.modules["updater_before"] = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(sys.modules["updater_before"])
    return lambda name: importlib.import_module(f"updater_before.{name}")


def installed_by(old, cfg, server, monkeypatch):
    """B, installed signed in by the old program with a session package: on trial, not yet confirmed."""
    theirs = old("apply")
    monkeypatch.setattr(old("session"), "installed_version", lambda c: None)
    server.publish(B, 11, "second")

    class Step:
        def save(self, undo):
            old("session").save_tree(cfg, undo)

        def apply(self, undo):
            (cfg.opt / "kwin/shell.env").write_text("second")
    theirs.install(cfg, B, theirs.Hooks(health=lambda c: (True, ""), prove=lambda c, f: None,
                                        session=lambda c, m, d: Step(), pace=lambda n: None, who={},
                                        greeter=lambda c, q: None, desktop=lambda c: os.getuid()))
    assert (cfg.state_dir / "unconfirmed.json").exists()


def test_its_trial_is_judged_as_before(cfg, server, desk, old, monkeypatch):  # noqa: F811
    installed_by(old, cfg, server, monkeypatch)
    assert restarts(cfg, [opened()]) == [False], "a signed-in update keeps its three starts"
    assert status.status(cfg)["installed"] == B[:7]


def test_a_signed_out_update_on_top_of_its_trial_goes_back_to_the_confirmed_one(cfg, server, desk, old,  # noqa: F811
                                                                                 monkeypatch):
    installed_by(old, cfg, server, monkeypatch)
    update(cfg, server, C, 12, "third")
    assert status.read_installed(cfg)["previous"]["commit"] == A
    assert restarts(cfg, [opened()]) == [True]
    assert status.status(cfg)["installed"] == A[:7] and kwin(cfg) == "first"


def test_go_back_reads_what_it_left(cfg, server, desk, old, monkeypatch):  # noqa: F811
    installed_by(old, cfg, server, monkeypatch)
    sign_in(cfg)
    apply.back(cfg, hooks(cfg, Calls(), out=False))
    assert status.status(cfg)["installed"] == A[:7] and kwin(cfg) == "first"
