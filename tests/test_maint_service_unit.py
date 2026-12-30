"""What the maintenance service may do on the machine."""
from __future__ import annotations

from pathlib import Path

REPO = Path(__file__).resolve().parent.parent


def test_service_unit_lets_a_step_set_shared_folder_rights():
    """The memory step gives its folders mode 2770; with RestrictSUIDSGID=yes the kernel refuses that."""
    steps = "".join(p.read_text() for p in (REPO / "maint" / "steps").glob("*.sh"))
    assert "-m 2770" in steps  # the reason for this test; drop both together
    unit = (REPO / "scripts" / "systemd" / "taos-maint.service").read_text()
    assert not [line for line in unit.splitlines() if line.startswith("RestrictSUIDSGID=")]
