# ruff: noqa: F811 - the imported fixtures are arguments of the tests
"""taos-maint: a step that is checked again on every run (`TAOS-MAINT-STEP-RECHECK: always`)."""
from __future__ import annotations

from tests.test_maint_runner import REPO, env, keys, maint, pytestmark  # noqa: F401 - the same runner and key

RECHECK = "# TAOS-MAINT-STEP-RECHECK: always\n"


def _recheck_body(env, **kw) -> str:
    return env.step_body("alpha", **kw).replace("#!/bin/bash\n", "#!/bin/bash\n" + RECHECK, 1)


def test_recheck_step_is_applied_again_when_the_machine_drifted(env):
    env.build({"alpha": _recheck_body(env)})
    assert env.run("run-pending") == 0
    (env.marks / "alpha.applied").unlink()  # the owner changed the machine afterwards
    assert env.run("run-pending") == 0
    assert env.mark("alpha", "applied"), "the step must repair the drift although it was applied before"
    assert env.status()["result"] == "applied"


def test_recheck_step_that_is_still_current_changes_nothing(env):
    env.build({"alpha": _recheck_body(env)})
    assert env.run("run-pending") == 0
    before = env.state()["steps"]["alpha"]
    (env.marks / "alpha.log").unlink()
    assert env.run("run-pending") == 0
    assert [ln.split()[0] for ln in (env.marks / "alpha.log").read_text().splitlines()] == ["check"]
    assert env.status()["result"] == "nothing"
    assert env.status()["steps"] == [{"id": "alpha", "result": "already-applied"}]
    assert env.state()["steps"]["alpha"] == before


def test_recheck_step_that_fails_later_is_reported_and_waits_out_the_cooldown(env):
    env.build({"alpha": _recheck_body(env)})
    assert env.run("run-pending") == 0
    (env.marks / "alpha.applied").unlink()
    env.build({"alpha": _recheck_body(env, apply_rc=3)}, seq=2)
    assert env.run("run-pending") == 1
    assert env.state()["steps"]["alpha"]["status"] == "failed"
    n = (env.marks / "alpha.log").read_text().count("apply")
    assert env.run("run-pending") == 1
    assert (env.marks / "alpha.log").read_text().count("apply") == n, "no retry inside the cooldown"


def test_the_shipped_stop_step_is_rechecked_and_the_migration_is_not():
    steps = REPO / "maint" / "steps"
    assert maint.wants_recheck((steps / "stop-artifacts-refresh.sh").read_bytes())
    assert not maint.wants_recheck((steps / "qmd-upgrade-2.8.3.sh").read_bytes())
