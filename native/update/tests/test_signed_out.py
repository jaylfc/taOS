"""An update with nobody signed in (tsk-g7sctb): put in place, on trial at the next sign-in."""
import json
import os
import stat

import pytest

from conftest import hand_install
from outfix import (A, B, C, INSTALLED, STARTED, Calls, Step, closed, desk, greeter_up, hooks,  # noqa: F401
                    kwin, opened, restarts, results, sign_in, update, version)
from taos_update import apply, fetch, layout, session, status
from taos_update.config import UpdateError


def guard(cfg):
    return json.loads((cfg.state_dir / "unconfirmed.json").read_text())


def test_signed_out_and_good(cfg, server, desk):  # noqa: F811
    calls = update(cfg, server, B, 11, "second")
    assert version(cfg) == B[:7] and kwin(cfg) == "second"
    assert status.status(cfg)["progress"]["message"] == INSTALLED and results(cfg)[0] == INSTALLED
    assert guard(cfg)["signed_out"] and guard(cfg)["uid"] is None
    names = [c[0] for c in calls]
    assert "health" not in names, "there is no desktop to restart"
    assert names == ["greeter", "programs", "greeter", "watch"]
    assert calls[2][1] == cfg.opt / "qt", "the login screen is tried again on the files now in place"
    sign_in(cfg)
    assert restarts(cfg, [opened()]) == [False]
    assert version(cfg) == B[:7] and results(cfg)[0] == STARTED
    assert status.status(cfg)["progress"]["message"] == STARTED


def test_an_update_without_a_new_session_package_is_on_trial_too(cfg, server, desk):  # noqa: F811
    update(cfg, server, B, 11, "second", kwin=False)
    assert guard(cfg)["signed_out"]


def test_another_person_than_the_one_who_updated_can_confirm(cfg, server, desk):  # noqa: F811
    update(cfg, server, B, 11, "second")
    assert stat.S_IMODE(os.stat(cfg.state_dir / "confirm").st_mode) == 0o1777
    sign_in(cfg)
    assert restarts(cfg, [opened()]) == [False] and not (cfg.state_dir / "unconfirmed.json").exists()


def test_signed_in_works_as_before(cfg, server, desk):  # noqa: F811
    calls = update(cfg, server, B, 11, "second", out=False, kwin=False)
    assert [c[0] for c in calls] == ["greeter", "health"]
    assert results(cfg)[0] == "installed" and status.status(cfg)["progress"]["message"] == "Update installed."
    assert not (cfg.state_dir / "unconfirmed.json").exists()


def test_the_login_screen_failing_after_the_switch_goes_back_at_once(cfg, server, desk):  # noqa: F811
    def greeter(c, qt):
        if qt == c.opt / "qt":
            raise UpdateError("The login screen does not run with the new version, so nothing was changed.")
    with pytest.raises(UpdateError, match="login screen.*went back"):
        update(cfg, server, B, 11, "second", greeter=greeter)
    assert version(cfg) == A[:7] and kwin(cfg) == "first" and not (cfg.state_dir / "unconfirmed.json").exists()


@pytest.mark.parametrize("which", ["greeter", "programs"])
def test_a_proof_that_fails_switches_nothing(cfg, server, desk, which):  # noqa: F811
    def broken(*args):
        raise UpdateError("It does not start, so nothing was changed.")
    with pytest.raises(UpdateError, match="nothing was changed"):
        update(cfg, server, B, 11, "second", **{which: broken})
    assert version(cfg) == A[:7] and layout.current_id(cfg).startswith("aaaaaaa") and kwin(cfg) == "first"


# ---- refused before the download and before any change


@pytest.fixture
def no_download(monkeypatch):
    def large(*args):
        raise AssertionError("downloaded before refusing")
    monkeypatch.setattr(fetch, "large", large)


def refused(cfg, server, match, **over):
    server.publish(B, 11, "second")
    with pytest.raises(UpdateError, match=match):
        apply.install(cfg, B, hooks(cfg, Calls(), **over))
    assert not (cfg.state_dir / "journal.json").exists()


def test_asked_through_an_app_while_signed_out_says_what_to_do(cfg, server, desk, no_download):  # noqa: F811
    refused(cfg, server, "sudo /usr/lib/taos/update/taos-desktop-update install " + B, by_app=True)


def test_a_first_install_while_signed_out(cfg, server, no_download):
    hand_install(cfg.root)
    refused(cfg, server, "first update")
    assert not (cfg.opt / "current").is_symlink()


def test_a_sign_in_that_could_not_be_seen_to_work(cfg, server, desk, no_download):  # noqa: F811
    (cfg.root / session.SIGN_IN).write_bytes(b"# from before the updater")
    refused(cfg, server, "Sign in")


def test_two_people_and_no_telling_whose_desktop(cfg, server, desk, no_download):  # noqa: F811
    refused(cfg, server, "More than one person", out=False, unknown=lambda c: True)


# ---- cuts between the switch and the sign-in


class Cut(BaseException):
    pass


@pytest.mark.parametrize("step", ["journal", "session", "files", "current", "armed", "commit", "installed"])
@pytest.mark.parametrize("kwin_too", [True, False])
def test_a_power_cut_before_any_sign_in(cfg, server, desk, monkeypatch, step, kwin_too):  # noqa: F811
    if step == "session" and not kwin_too:
        pytest.skip("no session step")

    def cut(name):
        if name == step:
            raise Cut()
    with monkeypatch.context() as patch:
        patch.setattr(apply, "at", cut)
        with pytest.raises(Cut):
            update(cfg, server, B, 11, "second", kwin=kwin_too)
    apply.at = apply._at
    apply.recover(cfg, hooks(cfg, Calls()))
    assert not (cfg.state_dir / "journal.json").exists()
    if step in ("commit", "installed"):
        assert version(cfg) == B[:7] and guard(cfg)["signed_out"]
        assert results(cfg)[0] == INSTALLED
    else:
        assert version(cfg) == A[:7] and kwin(cfg) == "first" and not (cfg.state_dir / "unconfirmed.json").exists()


# ---- two updates in a row, both with nobody signed in


@pytest.mark.parametrize("first_kwin,second_kwin", [(True, True), (False, True), (True, False)])
def test_two_in_a_row_go_back_to_the_last_confirmed_one(cfg, server, desk, first_kwin, second_kwin):  # noqa: F811
    update(cfg, server, B, 11, "second", kwin=first_kwin)
    update(cfg, server, C, 12, "third", kwin=second_kwin)
    assert restarts(cfg, [opened()]) == [True]
    assert version(cfg) == A[:7] and kwin(cfg) == "first"
    assert layout.current_id(cfg).startswith("aaaaaaa")
    assert (cfg.root / "usr/local/bin/taos-settings").read_bytes() == b"#!/bin/sh\n# wrapper first\n"


@pytest.mark.parametrize("out", [True, False])
@pytest.mark.parametrize("first_kwin,second_kwin", [(True, True), (False, True), (True, False), (False, False)])
def test_go_back_after_two_lands_on_the_confirmed_one(cfg, server, desk, out, first_kwin, second_kwin):  # noqa: F811
    update(cfg, server, B, 11, "second", kwin=first_kwin)
    update(cfg, server, C, 12, "third", kwin=second_kwin)
    apply.back(cfg, hooks(cfg, Calls(), out=out, idle=lambda c, v: out))
    assert version(cfg) == A[:7] and kwin(cfg) == "first"
    if out or not (first_kwin or second_kwin):      # nothing left that a sign-in has to prove
        assert not (cfg.state_dir / "unconfirmed.json").exists()
    assert (cfg.root / "usr/local/bin/taos-settings").read_bytes() == b"#!/bin/sh\n# wrapper first\n"


@pytest.mark.parametrize("out", [True, False])
def test_go_back_over_one_without_session_files_ends_its_trial(cfg, server, desk, out):  # noqa: F811
    update(cfg, server, B, 11, "second", kwin=False)
    apply.back(cfg, hooks(cfg, Calls(), out=out, idle=lambda c, v: out))
    assert version(cfg) == A[:7] and not (cfg.state_dir / "unconfirmed.json").exists()


def test_the_confirmed_version_is_kept_on_disk(cfg, server, desk):  # noqa: F811
    update(cfg, server, B, 11, "second")
    update(cfg, server, C, 12, "third")
    assert {p.name[:7] for p in (cfg.opt / "versions").iterdir()} >= {A[:7], C[:7]}


def test_after_a_confirmed_one_the_way_back_is_one_version_again(cfg, server, desk):  # noqa: F811
    update(cfg, server, B, 11, "second")
    sign_in(cfg)
    update(cfg, server, C, 12, "third")
    assert status.read_installed(cfg)["previous"]["commit"] == B
    assert results(cfg)[1] == STARTED
    assert restarts(cfg, [opened()]) == [True] and version(cfg) == B[:7] and kwin(cfg) == "second"
