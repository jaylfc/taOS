"""Service-unit account contract (taOS #2073).

Every systemd unit template shipped under ``scripts/systemd/`` must state the
account it runs as, either explicitly (``User=``) or by declaring itself a
root or user-session unit in the contract.  The contract lives in
``docs/design/service-account-contract.md``; this test is its enforceable
slice so a new unit cannot silently pick an account.

The headline guarantee: ``taosmd.service`` exists and runs as the dedicated
``taos`` system account, so the A2A bus no longer drifts under whatever
account happened to install it (the 2026-07-20 production defect behind
#2073).
"""
from __future__ import annotations

from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
SYSTEMD_DIR = REPO_ROOT / "scripts" / "systemd"
CONTRACT_DOC = REPO_ROOT / "docs" / "design" / "service-account-contract.md"

# Units that deliberately run with NO ``User=`` line, and the account they run
# as by construction.  Anything outside this map (and outside the User= units)
# must add an entry here or a ``User=`` line, or the test fails.
NO_USER_UNITS = {
    # Root-owned one-shot maintenance runner (installed by install-maint.sh).
    "taos-maint.service": "root",
    # Root-owned boot tuning helper (installed by install-server.sh).
    "taos-rk3588-perf.service": "root",
    # User-session unit: runs under the logged-in user via loginctl linger,
    # so it carries no User= line by design.
    "rkllama.service": "login-user (linger)",
}

# The unit this card is about: the A2A bus must exist and run as 'taos'.
TAOSMD_UNIT = "taosmd.service"


def _unit_files() -> list[Path]:
    assert SYSTEMD_DIR.is_dir(), f"missing {SYSTEMD_DIR}"
    return sorted(SYSTEMD_DIR.glob("*.service"))


def _user_line(path: Path) -> str | None:
    """Return the value of the first ``User=`` line, or None."""
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if line.startswith("User="):
            return line[len("User="):].strip()
    return None


def test_every_service_unit_names_an_account() -> None:
    """Each shipped unit states its account: a User= line, or a documented
    root/user-session exemption in NO_USER_UNITS."""
    units = _unit_files()
    assert units, f"no *.service units found under {SYSTEMD_DIR}"

    problems: list[str] = []
    for unit in units:
        name = unit.name
        user = _user_line(unit)
        if user is not None:
            # A User= line is present; a bare placeholder is fine (the installer
            # substitutes it), but an empty value is not.
            if not user:
                problems.append(f"{name}: empty User= value")
            continue
        if name not in NO_USER_UNITS:
            problems.append(
                f"{name}: no User= line and not declared in NO_USER_UNITS "
                f"(root or user-session units must be listed in the contract)"
            )
    assert not problems, "service units missing an account declaration:\n" + "\n".join(problems)


def test_taosmd_service_exists_and_runs_as_taos() -> None:
    """The A2A bus unit template must exist and run as the 'taos' system
    account (#2073).  RED before this card: the file does not exist."""
    unit = SYSTEMD_DIR / TAOSMD_UNIT
    assert unit.is_file(), (
        f"{TAOSMD_UNIT} is missing from scripts/systemd/ - the A2A bus has no "
        f"unit template and drifts under the installing account (#2073)"
    )
    user = _user_line(unit)
    assert user == "taos", (
        f"{TAOSMD_UNIT} must run as the dedicated 'taos' system account, "
        f"got User={user!r}"
    )


def test_contract_doc_exists_and_covers_every_unit() -> None:
    """The service-account contract doc must exist and name every shipped
    unit, so the account choice is recorded, not tribal knowledge."""
    assert CONTRACT_DOC.is_file(), f"missing {CONTRACT_DOC}"
    text = CONTRACT_DOC.read_text(encoding="utf-8")
    missing = [u.name for u in _unit_files() if u.name not in text]
    assert not missing, f"contract doc does not mention: {missing}"


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__, "-v"]))