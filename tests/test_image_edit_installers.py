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
    *Config.Image*) echo "${FAKE_IMAGE:-taos-image-edit:0.2.0}" ;;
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
    [ "${FAKE_INSPECT_FAIL:-0}" = "1" ] && exit 1
    case "$3" in
      *State.Running*) echo "true" ;;
      *Config.Image*) echo "${FAKE_IMAGE:-taos-image-edit:0.2.0}" ;;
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
  ps)
    [ "${FAKE_LS_FAIL:-0}" = "1" ] && exit 1
    [ -n "${FAKE_LS_NAMES:-}" ] && echo "$FAKE_LS_NAMES" ;;
  run)
    [ "${FAKE_RUN_FAIL:-0}" = "1" ] && exit "${FAKE_RUN_EXIT:-1}" ;;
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
# A health endpoint that accepts the connection but never answers. A real
# curl gives up at its own --max-time, so this stub sleeps for exactly the
# limit it was given: a probe configured with a larger limit really does
# block for longer, and the test's elapsed bound notices.
echo "$@" >> "$FAKE_CURL_LOG"
_max_time=0
while [ $# -gt 0 ]; do
  if [ "$1" = "--max-time" ]; then _max_time="$2"; fi
  shift
done
sleep "$_max_time"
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
    # the probe's limit is the configured one (3), not just any --max-time:
    # the stub sleeps for the limit it was given, so a larger limit would
    # show up both here and in the elapsed bound below
    assert "--max-time 3" in curl_log.read_text()
    # the configured deadline is 3s; the rest of the bound is an explicit
    # allowance for process startup and the rollback after the failed wait
    assert elapsed < 3 + 5, elapsed
    assert "rename taos-image-edit-previous taos-image-edit" in log


def test_uninstaller_fails_when_the_container_listing_itself_fails(tmp_path):
    """If the listing fails, the uninstaller does not know whether the
    container exists: reporting "not present" would be a false success."""
    proc, _log = _run_script(tmp_path, "uninstall-image-edit.sh",
                             {"FAKE_CONTAINER": "absent", "FAKE_LS_FAIL": "1"})
    assert proc.returncode != 0



def test_installer_removes_a_container_whose_first_run_fails(tmp_path):
    """First install (inspect finds nothing), and `docker run` exits 125 —
    the daemon accepted the container but could not start it. The attempt
    counts as under way from before `docker run`, so the rollback must
    still remove the new container; and with no previous container set
    aside, the failure message must not claim one was restored."""
    proc, log = _run_script(tmp_path, "install-image-edit.sh",
                            {"FAKE_CONTAINER": "absent", "FAKE_INSPECT_FAIL": "1",
                             "FAKE_LS_NAMES": "some-other-container",
                             "FAKE_RUN_FAIL": "1", "FAKE_RUN_EXIT": "125"})
    assert proc.returncode != 0
    lines = log.splitlines()
    run_at = next(i for i, line in enumerate(lines) if line.startswith("run -d"))
    assert "rm -f taos-image-edit" in lines[run_at:]
    assert "the previous container was restored" not in proc.stderr


def test_installer_does_not_claim_a_restore_on_a_first_install_health_failure(tmp_path):
    """Same honesty for the health path: on a first install whose new
    container never answers /health, the rollback removes the failed
    container — it does not "restore" a previous one that never existed."""
    proc, log = _run_script(tmp_path, "install-image-edit.sh",
                            {"TAOS_IMAGE_EDIT_PORT": "30911", "FAKE_CONTAINER": "absent",
                             "FAKE_HEALTH": "fail", "TAOS_IMAGE_EDIT_HEALTH_TIMEOUT": "2"})
    assert proc.returncode != 0
    assert "rm -f taos-image-edit" in log.splitlines()
    assert "the previous container was restored" not in proc.stderr


def test_uninstaller_does_not_pattern_match_a_dotted_container_name(tmp_path):
    """The listing check must match the container name as a fixed string:
    with TAOS_IMAGE_EDIT_CONTAINER=a.b, a listing containing only "axb"
    is NOT our container — grep without -F would match the dot as any
    character and fail the uninstall of a container that is absent."""
    proc, _log = _run_script(tmp_path, "uninstall-image-edit.sh",
                             {"TAOS_IMAGE_EDIT_CONTAINER": "a.b",
                              "FAKE_CONTAINER": "absent", "FAKE_LS_NAMES": "axb"})
    assert proc.returncode == 0, proc.stderr


def test_uninstaller_still_fails_for_the_exact_dotted_name(tmp_path):
    """The fixed-string match must still catch the name itself: a listing
    that really contains "a.b" while inspection fails is an existing
    container that could not be inspected, not an absent one."""
    proc, _log = _run_script(tmp_path, "uninstall-image-edit.sh",
                             {"TAOS_IMAGE_EDIT_CONTAINER": "a.b",
                              "FAKE_CONTAINER": "absent", "FAKE_LS_NAMES": "a.b"})
    assert proc.returncode != 0


def test_installer_stops_when_inspect_fails_but_the_container_is_listed(tmp_path):
    """`docker container inspect` fails transiently while the container
    still exists (it is in the `docker ps -a` listing): nothing was set
    aside, so proceeding would make `docker run` fail on the taken name
    and the rollback would then remove the working container. The
    install must stop instead, changing nothing: no removal of the
    existing container and no `docker run`."""
    proc, log = _run_script(tmp_path, "install-image-edit.sh",
                            {"TAOS_IMAGE_EDIT_PORT": "30911", "FAKE_CONTAINER": "absent",
                             "FAKE_LS_NAMES": "taos-image-edit"})
    assert proc.returncode != 0
    assert "exists but could not be read" in proc.stderr
    assert "nothing changed" in proc.stderr
    assert "rm -f taos-image-edit" not in log.splitlines()
    assert not any(line.startswith("run -d") for line in log.splitlines())
    assert "run -d" not in log


def test_installer_stops_when_the_container_listing_itself_fails(tmp_path):
    """`docker container inspect` fails and the `docker ps -a` listing
    fails too: the installer cannot tell whether the container exists,
    so it must stop and change nothing, for the same reason as above."""
    proc, log = _run_script(tmp_path, "install-image-edit.sh",
                            {"TAOS_IMAGE_EDIT_PORT": "30911", "FAKE_CONTAINER": "absent", "FAKE_LS_FAIL": "1"})
    assert proc.returncode != 0
    assert "nothing changed" in proc.stderr
    assert "rm -f taos-image-edit" not in log.splitlines()
    assert not any(line.startswith("run -d") for line in log.splitlines())
    assert "run -d" not in log
