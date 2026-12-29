"""install-worker.sh inside the worker container, run as the shell runs it.

``dispatch_phase`` is called in the middle of the script, and bash knows only
the functions above that line. The script itself runs here, top to bottom. Its
system folders are moved into the test's folder, and PATH holds nothing but
stubs and a few plain text tools: no installer, service command or package
manager of this machine can be reached.
"""
from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
TOOLS = ("bash", "env", "cat", "cp", "sed", "rm", "chmod", "mkdir", "grep", "awk", "head", "tail", "tr", "cut",
         "dirname", "basename", "readlink", "realpath", "date", "mktemp", "stat", "id")
STUBS = ("apt", "apt-get", "incus", "systemctl", "ip", "hostname", "blkid", "loginctl", "curl", "git", "sudo",
         "python3", "getent")

pytestmark = pytest.mark.skipif(shutil.which("bash") is None, reason="bash required")


def _run_inside(tmp_path: Path) -> tuple[subprocess.CompletedProcess, str]:
    bindir, install, root = tmp_path / "bin", tmp_path / "worker", tmp_path / "root"
    for folder in (bindir, install / "scripts", root / "usr/local/bin", root / "etc/systemd/system"):
        folder.mkdir(parents=True)
    log = tmp_path / "log"
    log.write_text("")
    for tool in TOOLS:
        (bindir / tool).symlink_to(shutil.which(tool))
    for name in STUBS:
        (bindir / name).write_text(f'#!{shutil.which("bash")}\necho "{name} $*" >> "{log}"\n')
        (bindir / name).chmod(0o755)
    (bindir / "uname").write_text(f'#!{shutil.which("bash")}\n[ "$1" = "-s" ] && echo Linux || echo x86_64\n')
    (bindir / "uname").chmod(0o755)
    shutil.copy(SCRIPTS / "taos-deploy-helper.sh", install / "scripts")

    text = (SCRIPTS / "install-worker.sh").read_text()
    for folder in ("/usr/local/bin", "/etc/systemd", "/etc/bees", "/var/lib/bees", "/etc/sudoers.d", "/etc/taos"):
        text = text.replace(folder, f"{root}{folder}")
    # Fetching code, building the venv and pairing are other tests' work.
    line = "\ndispatch_phase\n"
    assert text.count(line) == 1
    played = "".join(f'\n{name}() {{ echo "{name}" >> "{log}"; }}'
                     for name in ("clone_or_update_repo", "setup_python_venv", "install_and_enroll_incus"))
    script = tmp_path / "install-worker.sh"
    script.write_text(text.replace(line, f"{played}\n{line}"))
    done = subprocess.run(
        [shutil.which("bash"), str(script), "http://controller.invalid:6969"], capture_output=True, text=True,
        timeout=60, stdin=subprocess.DEVNULL, cwd=tmp_path,
        env={"PATH": str(bindir), "HOME": str(tmp_path), "TAOS_INSIDE_WORKER": "1", "TAOS_NO_DEDUP": "1",
             "TAOS_INSTALL_DIR": str(install), "TAOS_WORKER_NAME": "box-worker"})
    return done, log.read_text()


def test_the_install_inside_the_container_reaches_its_end(tmp_path):
    done, log = _run_inside(tmp_path)
    assert done.returncode == 0, done.stderr
    assert "phase 2 complete" in done.stdout
    assert log.splitlines()[-1] == "systemctl restart tinyagentos-worker"
    helper = tmp_path / "root/usr/local/bin/taos-deploy-helper"
    assert f'WORKER_DIR="${{TAOS_INSTALL_DIR:-{tmp_path / "worker"}}}"' in helper.read_text().splitlines()
    assert os.access(helper, os.X_OK)
    unit = (tmp_path / "root/etc/systemd/system/tinyagentos-worker.service").read_text()
    assert f"Environment=TAOS_INSTALL_DIR={tmp_path / 'worker'}" in unit
