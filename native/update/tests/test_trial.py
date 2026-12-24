"""The sign-in trial across Go back and a boot restore, and whose folder the proof goes in."""
import os
import stat

import pytest

from test_confirm import A, B, HEALTHY, Step, boots, desktop, kwin, sign_in_as, update  # noqa: F401
from taos_update import apply, session, status


def back(cfg):
    apply.back(cfg, apply.Hooks(**{**HEALTHY.__dict__, "desktop": lambda c: os.getuid()}))


def test_going_back_to_a_package_nobody_tried_puts_it_on_trial(cfg, server, desktop):  # noqa: F811
    update(cfg, server, A, 10, "first")
    update(cfg, server, B, 11, "second")
    sign_in_as(cfg)
    back(cfg)
    assert kwin(cfg) == "first"
    assert True in boots(cfg, 4) and kwin(cfg) == "second"


def test_after_a_boot_restore_the_untried_files_are_never_offered_again(cfg, server, desktop):  # noqa: F811
    update(cfg, server, A, 10, "first")
    update(cfg, server, B, 11, "second")
    assert True in boots(cfg) and kwin(cfg) == "hand edited list"
    back(cfg)
    assert kwin(cfg) == "hand edited list"


def test_the_proof_folder_belongs_to_the_desktop_user_alone(cfg, server, desktop):  # noqa: F811
    update(cfg, server, A, 10, "first")
    found = os.stat(cfg.state_dir / "confirm")
    assert stat.S_IMODE(found.st_mode) == 0o755 and found.st_uid == os.getuid()


# ---- the trial is only started when the sign-in file now in place can pass it
class SignIn(Step):
    """A session step that brings the new sign-in file, as the real package does."""

    def apply(self, undo):
        super().apply(undo)
        (self.cfg.root / session.SIGN_IN).write_bytes(b"# new: writes into TAOS_UPDATE_CONFIRM_DIR")


@pytest.mark.parametrize("now", ["old file", "missing", "unreadable", "new file"])
def test_going_back_is_on_trial_only_when_a_sign_in_could_pass_it(cfg, server, desktop, now):  # noqa: F811
    """A Go back to session files from before the updater was undone at the third boot: they can never confirm."""
    sign_in = cfg.root / session.SIGN_IN
    sign_in.parent.mkdir(parents=True, exist_ok=True)
    sign_in.write_bytes(b"# writes into TAOS_UPDATE_CONFIRM_DIR" if now == "new file" else b"# from before")
    server.publish(A, 10, "first")
    apply.install(cfg, A, apply.Hooks(**{**HEALTHY.__dict__, "session": lambda c, m, d: SignIn(cfg, "first"),
                                          "desktop": lambda c: os.getuid()}))
    sign_in_as(cfg)

    def health(c):          # runs once the earlier files are back, before the trial is decided
        if now in ("missing", "unreadable"):
            sign_in.unlink()
        if now == "unreadable":
            sign_in.mkdir()
        return True, ""

    apply.back(cfg, apply.Hooks(**{**HEALTHY.__dict__, "health": health, "desktop": lambda c: os.getuid()}))
    assert kwin(cfg) == "hand edited list"
    restored = True in boots(cfg)
    said = [line for line in status.history(cfg) if "cannot report a sign-in" in line["result"]]
    if now == "new file":
        assert restored and kwin(cfg) == "first" and not said
    else:
        assert not restored and kwin(cfg) == "hand edited list" and len(said) == 1
        assert not (cfg.state_dir / "unconfirmed.json").exists()
