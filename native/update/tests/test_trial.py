"""The sign-in trial across Go back and a boot restore, and whose folder the proof goes in."""
import os
import stat

from test_confirm import A, B, HEALTHY, Step, boots, desktop, kwin, sign_in_as, update  # noqa: F401
from taos_update import apply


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
