"""The image-edit install/uninstall scripts (#4491 part 2), tested against
a stub `docker`: idempotency, configuration drift, startup-failure restore,
and honest uninstall exit codes.
"""
from __future__ import annotations

import os
import subprocess
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent


def test_manifest_declares_an_uninstall_script_that_keeps_the_models():
    manifest = ROOT / "app-catalog" / "services" / "image-edit" / "manifest.yaml"
    data = yaml.safe_load(manifest.read_text())
    rel = data["install"]["uninstall"]
    script = (ROOT / rel).read_text()
    assert "docker rm" in script and "taos-image-edit" in script
    assert "volume rm" not in script and "docker volume" not in script
    assert os.access(ROOT / rel, os.X_OK)


_FAKE_DOCKER = """#!/bin/bash
echo "$@" >> "$FAKE_DOCKER_LOG"
if [ "$1" = "inspect" ]; then
  case "$3" in
    *State.Running*) echo "true" ;;
    *Config.Image*) echo "${FAKE_IMAGE:-taos-image-edit:0.1.0}" ;;
    *PortBindings*) echo "${FAKE_BINDINGS:-127.0.0.1:30910 }" ;;
    *Mounts*) echo "${FAKE_MOUNTS:-taos-image-edit-models:/models }" ;;
  esac
fi
exit 0
"""


_CURL_STUB = """#!/bin/bash
# the installer waits for /health via curl after starting a container;
# the stub answers healthy unless a test says otherwise
[ "${FAKE_HEALTH:-ok}" = "ok" ]
"""


def _write_curl_stub(bin_dir):
    stub = bin_dir / "curl"
    stub.write_text(_CURL_STUB)
    stub.chmod(0o755)


def _run_installer(tmp_path, env_extra):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(exist_ok=True)
    stub = bin_dir / "docker"
    stub.write_text(_FAKE_DOCKER)
    stub.chmod(0o755)
    _write_curl_stub(bin_dir)
    log = tmp_path / "docker.log"
    env = {**os.environ, "PATH": f"{bin_dir}:{os.environ['PATH']}",
           "FAKE_DOCKER_LOG": str(log), **env_extra}
    proc = subprocess.run(["bash", str(ROOT / "scripts" / "install-image-edit.sh")],
                          capture_output=True, text=True, env=env, timeout=60)
    return proc, log.read_text() if log.exists() else ""


def test_installer_skips_when_the_running_config_matches(tmp_path):
    proc, log = _run_installer(tmp_path, {})
    assert proc.returncode == 0, proc.stderr
    assert "run -d" not in log


def test_installer_recreates_when_the_requested_port_differs(tmp_path):
    proc, log = _run_installer(tmp_path, {"TAOS_IMAGE_EDIT_PORT": "30911"})
    assert proc.returncode == 0, proc.stderr
    assert "rm -f" in log and "run -d" in log
    assert "127.0.0.1:30911:30910" in log


_FAKE_DOCKER_V2 = """#!/bin/bash
echo "$@" >> "$FAKE_DOCKER_LOG"
case "$1" in
  inspect)
    case "$3" in
      *State.Running*) echo "true" ;;
      *Config.Image*) echo "${FAKE_IMAGE:-taos-image-edit:0.1.0}" ;;
      *PortBindings*) echo "${FAKE_BINDINGS:-127.0.0.1:30910 }" ;;
      *Mounts*) echo "${FAKE_MOUNTS:-taos-image-edit-models:/models }" ;;
    esac ;;
  container)
    if [ "$2" = "inspect" ]; then
      [ "${FAKE_CONTAINER:-present}" = "present" ] && exit 0 || exit 1
    fi
    if [ "$2" = "ls" ]; then
      [ "${FAKE_LS_FAIL:-0}" = "1" ] && exit 1
      [ -n "${FAKE_LS_NAMES:-}" ] && echo "$FAKE_LS_NAMES"
    fi ;;
  run)
    [ "${FAKE_RUN_FAIL:-0}" = "1" ] && exit 1 ;;
  rm)
    [ "${FAKE_RM_FAIL:-0}" = "1" ] && exit 1 ;;
esac
exit 0
"""


def _run_script(tmp_path, script, env_extra):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(exist_ok=True)
    stub = bin_dir / "docker"
    stub.write_text(_FAKE_DOCKER_V2)
    stub.chmod(0o755)
    _write_curl_stub(bin_dir)
    log = tmp_path / "docker.log"
    env = {**os.environ, "PATH": f"{bin_dir}:{os.environ['PATH']}",
           "FAKE_DOCKER_LOG": str(log), **env_extra}
    proc = subprocess.run(["bash", str(ROOT / "scripts" / script)],
                          capture_output=True, text=True, env=env, timeout=60)
    return proc, log.read_text() if log.exists() else ""


def test_installer_recreates_when_the_volume_is_only_a_suffix_match(tmp_path):
    """The mount check must match whole entries: asking for volume
    'image-edit-models' must not accept the existing 'taos-image-edit-models'."""
    proc, log = _run_script(tmp_path, "install-image-edit.sh",
                            {"TAOS_IMAGE_EDIT_VOLUME": "image-edit-models"})
    assert proc.returncode == 0, proc.stderr
    assert "run -d" in log


def test_installer_restores_the_previous_container_when_startup_fails(tmp_path):
    proc, log = _run_script(tmp_path, "install-image-edit.sh",
                            {"TAOS_IMAGE_EDIT_PORT": "30911", "FAKE_RUN_FAIL": "1"})
    assert proc.returncode != 0
    assert "rename taos-image-edit taos-image-edit-previous" in log
    assert "rename taos-image-edit-previous taos-image-edit" in log
    assert "start taos-image-edit" in log


def test_uninstaller_fails_when_the_container_cannot_be_removed(tmp_path):
    proc, _log = _run_script(tmp_path, "uninstall-image-edit.sh", {"FAKE_RM_FAIL": "1"})
    assert proc.returncode != 0


def test_installer_stops_the_previous_container_before_starting_the_new_one(tmp_path):
    # the renamed-aside container keeps its published port until stopped;
    # a same-port replacement could not bind while it runs
    proc, log = _run_script(tmp_path, "install-image-edit.sh",
                            {"TAOS_IMAGE_EDIT_VOLUME": "other-models"})
    assert proc.returncode == 0, proc.stderr
    assert "stop taos-image-edit-previous" in log
    assert log.index("stop taos-image-edit-previous") < log.index("run -d")


def test_uninstaller_fails_when_inspection_fails_but_the_container_exists(tmp_path):
    # inspect errors transiently while the daemon still lists the container:
    # that is not an absent container, and must not report success
    proc, _log = _run_script(tmp_path, "uninstall-image-edit.sh",
                             {"FAKE_CONTAINER": "absent", "FAKE_LS_NAMES": "taos-image-edit"})
    assert proc.returncode != 0


def test_uninstaller_is_quietly_done_when_the_container_is_absent(tmp_path):
    proc, _log = _run_script(tmp_path, "uninstall-image-edit.sh", {"FAKE_CONTAINER": "absent"})
    assert proc.returncode == 0, proc.stderr


def test_installer_restores_previous_when_new_container_never_answers_health(tmp_path):
    """`docker run` returning only proves the container started; if the new
    container never answers /health on the published port, the previous
    container must be restored, not removed, and the install must fail."""
    proc, log = _run_script(tmp_path, "install-image-edit.sh",
                            {"TAOS_IMAGE_EDIT_PORT": "30911", "FAKE_HEALTH": "fail",
                             "TAOS_IMAGE_EDIT_HEALTH_TIMEOUT": "2"})
    assert proc.returncode != 0
    assert "rename taos-image-edit-previous taos-image-edit" in log
    assert "start taos-image-edit" in log


def test_installer_removes_previous_once_new_container_answers_health(tmp_path):
    proc, log = _run_script(tmp_path, "install-image-edit.sh",
                            {"TAOS_IMAGE_EDIT_PORT": "30911", "FAKE_HEALTH": "ok"})
    assert proc.returncode == 0, proc.stderr
    # the -previous container is dropped only after the new one started:
    # the final rm of it comes after "run -d" in the log
    assert log.rindex("rm -f taos-image-edit-previous") > log.index("run -d")


def _run_installer_with_curl(tmp_path, curl_body, env_extra):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(exist_ok=True)
    stub = bin_dir / "docker"
    stub.write_text(_FAKE_DOCKER_V2)
    stub.chmod(0o755)
    curl = bin_dir / "curl"
    curl.write_text(curl_body)
    curl.chmod(0o755)
    log = tmp_path / "docker.log"
    env = {**os.environ, "PATH": f"{bin_dir}:{os.environ['PATH']}",
           "FAKE_DOCKER_LOG": str(log), **env_extra}
    proc = subprocess.run(["bash", str(ROOT / "scripts" / "install-image-edit.sh")],
                          capture_output=True, text=True, env=env, timeout=60)
    return proc, log.read_text() if log.exists() else ""


_CURL_TERMINATES_INSTALLER = """#!/bin/bash
# Simulate Ctrl-C / SIGTERM landing mid health-wait: the signal goes to
# the installer (our parent), then this probe fails like a killed curl.
kill -TERM "$PPID"
exit 1
"""


def test_installer_restores_previous_when_interrupted_during_health_wait(tmp_path):
    """After the rename+stop, an interrupt during the health wait must put
    the previous container back: without a trap the script dies with the
    old service renamed aside and stopped, and the next run removes it."""
    proc, log = _run_installer_with_curl(
        tmp_path, _CURL_TERMINATES_INSTALLER,
        {"TAOS_IMAGE_EDIT_PORT": "30911", "TAOS_IMAGE_EDIT_HEALTH_TIMEOUT": "30"})
    assert proc.returncode != 0
    assert "rename taos-image-edit-previous taos-image-edit" in log
    assert "start taos-image-edit" in log


_CURL_HANGS = """#!/bin/bash
# A health endpoint that accepts the connection but never answers: this
# probe ignores --max-time and hangs, logging the args it was given.
echo "$@" >> "$FAKE_CURL_LOG"
sleep 5
exit 1
"""


def test_installer_health_wait_bounds_a_hanging_health_probe(tmp_path):
    """The health wait must be a real deadline, not an attempt count: each
    probe gets a --max-time, and the wait gives up at the deadline even
    when a probe overruns it."""
    import time

    curl_log = tmp_path / "curl.log"
    start = time.monotonic()
    proc, log = _run_installer_with_curl(
        tmp_path, _CURL_HANGS,
        {"TAOS_IMAGE_EDIT_PORT": "30911", "TAOS_IMAGE_EDIT_HEALTH_TIMEOUT": "3",
         "FAKE_CURL_LOG": str(curl_log)})
    elapsed = time.monotonic() - start
    assert proc.returncode != 0
    assert "--max-time" in curl_log.read_text()
    assert elapsed < 12, elapsed
    assert "rename taos-image-edit-previous taos-image-edit" in log


def test_uninstaller_fails_when_the_container_listing_itself_fails(tmp_path):
    """If the listing fails, the uninstaller does not know whether the
    container exists: reporting "not present" would be a false success."""
    proc, _log = _run_script(tmp_path, "uninstall-image-edit.sh",
                             {"FAKE_CONTAINER": "absent", "FAKE_LS_FAIL": "1"})
    assert proc.returncode != 0
