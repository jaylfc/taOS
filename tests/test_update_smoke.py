"""The updater's own import check, run as the updater runs it."""
import subprocess
import sys
from pathlib import Path

from tinyagentos.update_smoke import SMOKE_SCRIPT


def test_every_module_loads_in_the_check_of_the_updater():
    """One module that does not load stops the update on every install."""
    result = subprocess.run(
        [sys.executable, "-c", SMOKE_SCRIPT], cwd=Path(__file__).parent.parent,
        capture_output=True, text=True, timeout=170,
    )
    assert result.returncode == 0, result.stdout[-3000:] + result.stderr[-1000:]
    assert "Import smoke OK" in result.stdout
