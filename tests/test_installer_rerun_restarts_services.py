"""Re-running an installer must leave the NEW code running.

`systemctl enable --now` does nothing to a unit that is already active, so a
re-run updated the checkout while the old process kept serving the old code
(a fixed first-run setup page still answered 403 until a manual restart).
The unit-activation lines are taken from the scripts and run against a stub
systemctl that models that behaviour.
"""

from __future__ import annotations

import os
import re
import subprocess
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"

STUB = r"""#!/bin/bash
[ "$1" = "--user" ] && shift
cmd="$1"; shift
now=0; unit=""
for a in "$@"; do
    case "$a" in --now) now=1 ;; -*) ;; *) unit="${a%.service}" ;; esac
done
f="$STATE/$unit"
case "$cmd" in
    enable) touch "$f.enabled"; [ "$now" = 1 ] && [ ! -f "$f" ] && echo new > "$f" ;;
    start) [ -f "$f" ] || echo new > "$f" ;;
    restart) echo new > "$f" ;;
esac
exit 0
"""


def _activation_lines(script: str, unit: str, user: bool) -> list[str]:
    prefix = r"systemctl --user" if user else r"\$sudo_cmd systemctl"
    pattern = re.compile(
        rf"^\s*{prefix} (?:enable(?: --now)?|start|restart) {re.escape(unit)}(?:\.service)?\s*$"
    )
    lines = [ln.strip() for ln in (SCRIPTS / script).read_text().splitlines() if pattern.match(ln)]
    assert lines, f"no {unit} activation found in {script} (user={user})"
    return lines


@pytest.mark.parametrize("user", [False, True], ids=["system", "user"])
@pytest.mark.parametrize(
    "script,unit",
    [("install-server.sh", "tinyagentos"), ("install-worker.sh", "tinyagentos-worker")],
)
@pytest.mark.parametrize("already_running", [False, True], ids=["fresh", "rerun"])
def test_unit_runs_new_code_and_starts_at_boot(tmp_path, script, unit, user, already_running):
    stub = tmp_path / "bin" / "systemctl"
    stub.parent.mkdir()
    stub.write_text(STUB)
    stub.chmod(0o755)
    state = tmp_path / "state"
    state.mkdir()
    if already_running:
        (state / unit).write_text("old\n")
    body = "set -euo pipefail\nsudo_cmd=\n" + "\n".join(_activation_lines(script, unit, user))
    env = {**os.environ, "PATH": f"{stub.parent}:{os.environ['PATH']}", "STATE": str(state)}
    subprocess.run(["bash", "-c", body], env=env, check=True)
    assert (state / unit).read_text().strip() == "new"
    assert (state / f"{unit}.enabled").exists()
