import os, re, shutil, subprocess
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "install-server.sh"


def _extract(text, name):
    m = re.search(rf"^{re.escape(name)}\(\)\s*\{{", text, re.M)
    assert m, f"{name}() not found"
    i, d = m.end() - 1, 0
    while True:
        d += (text[i] == "{") - (text[i] == "}")
        if d == 0:
            return text[m.start():i + 1]
        i += 1


def _run(tmp_path, *, taos_uid="1000", running_uid="1000", os_name="Linux",
         subuid_existing=None, subgid_existing=None, tee_rc=0, restart_rc=0):
    """Run _ensure_subid_mapping in a stubbed sandbox.

    ``taos_uid`` is what ``id -u taos`` reports (empty string -> no taos user).
    ``running_uid`` is what ``id -u`` (the caller) reports; anything but "0"
    makes the function prefix sudo. ``subuid_existing`` / ``subgid_existing``
    are the starting contents of the two subid files (None -> file absent).
    Returns (CompletedProcess, calls log text, subuid content, subgid content).
    """
    b = tmp_path / "bin"
    b.mkdir()
    log = tmp_path / "calls.log"
    for tool in ["grep", "sed", "head", "awk", "cat", "mktemp", "mv", "rm", "tr",
                 "chmod", "bash", "sh", "env", "mkdir", "rmdir"]:
        p = shutil.which(tool)
        if p:
            os.symlink(p, b / tool)

    def stub(name, body):
        (b / name).write_text(f'#!/bin/sh\necho "{name} $*" >> {log}\n{body}\n')
        (b / name).chmod(0o755)

    # id -u taos -> taos_uid ; id -u -> running_uid
    stub("id", f'case "$*" in *taos*) echo "{taos_uid}" ;; *) echo "{running_uid}" ;; esac')
    # tee -a appends; honour tee_rc so we can test the append-failure path.
    # Real tee treats -a as "append"; strip a leading -a so "$*" names the file.
    if tee_rc == 0:
        stub("tee", 'a=""; [ "$1" = "-a" ] && { a=1; shift; }; cat >> "$@" 2>/dev/null || true')
    else:
        stub("tee", f"exit {tee_rc}")
    stub("systemctl", f"exit {restart_rc}")
    stub("sudo", 'eval "$*"')

    subuid = tmp_path / "subuid"
    subgid = tmp_path / "subgid"
    if subuid_existing is not None:
        subuid.write_text(subuid_existing)
    if subgid_existing is not None:
        subgid.write_text(subgid_existing)

    text = SCRIPT.read_text()
    fns = _extract(text, "_ensure_subid_mapping")
    w = tmp_path / "w.sh"
    w.write_text(
        "log(){ echo \"LOG $*\"; }\n"
        "warn(){ echo \"WARN $*\" >&2; }\n"
        f"os_name={os_name}\n"
        + fns
        + "\n_ensure_subid_mapping\necho RC=$?\n"
    )
    r = subprocess.run(
        [shutil.which("bash"), str(w)],
        env={
            "PATH": str(b),
            "HOME": str(tmp_path),
            "TAOS_SUBUID": str(subuid),
            "TAOS_SUBGID": str(subgid),
        },
        capture_output=True,
        text=True,
        timeout=30,
    )
    calls = log.read_text() if log.exists() else ""
    subuid_content = subuid.read_text() if subuid.exists() else None
    subgid_content = subgid.read_text() if subgid.exists() else None
    return r, calls, subuid_content, subgid_content


def test_adds_line_to_both_files_and_restarts(tmp_path):
    r, calls, subuid, subgid = _run(tmp_path)
    assert subuid == "root:1000:1\n", subuid
    assert subgid == "root:1000:1\n", subgid
    assert "systemctl restart incus.service" in calls, calls
    # The "added ..." confirmation is a log() line on stdout, not a tool call.
    assert "added root:1000:1" in r.stdout, r.stdout
    assert r.stdout.strip().endswith("RC=0")


def test_idempotent_no_duplicate_when_line_present(tmp_path):
    r, calls, subuid, subgid = _run(
        tmp_path, subuid_existing="root:1000:1\n", subgid_existing="root:1000:1\n"
    )
    # Exactly one line each: the pre-existing one, no duplicate appended.
    assert subuid.count("root:1000:1") == 1, subuid
    assert subgid.count("root:1000:1") == 1, subgid
    # Nothing changed -> incus is NOT restarted.
    assert "systemctl restart incus.service" not in calls, calls
    assert r.stdout.strip().endswith("RC=0")


def test_appends_to_file_that_lacks_the_line(tmp_path):
    r, calls, subuid, subgid = _run(
        tmp_path, subuid_existing="other:1000:1\n", subgid_existing="root:1000:1\n"
    )
    # subuid lacked the line -> appended; subgid already had it -> untouched.
    assert subuid == "other:1000:1\nroot:1000:1\n", subuid
    assert subgid == "root:1000:1\n", subgid
    # Something changed (subuid) -> incus IS restarted.
    assert "systemctl restart incus.service" in calls, calls


def test_no_taos_user_is_noop(tmp_path):
    r, calls, subuid, subgid = _run(tmp_path, taos_uid="")
    # No taos user -> nothing written, no restart, clean exit.
    assert subuid is None, subuid
    assert subgid is None, subgid
    assert "systemctl restart incus.service" not in calls, calls
    assert r.stdout.strip().endswith("RC=0")


def test_non_linux_is_noop(tmp_path):
    r, calls, subuid, subgid = _run(tmp_path, os_name="Darwin")
    assert subuid is None, subuid
    assert subgid is None, subgid
    assert "systemctl restart incus.service" not in calls, calls
    assert r.stdout.strip().endswith("RC=0")


def test_root_caller_skips_sudo(tmp_path):
    r, calls, subuid, subgid = _run(tmp_path, running_uid="0")
    assert subuid == "root:1000:1\n", subuid
    # Running as root: no sudo prefix on the restart.
    assert "sudo systemctl restart incus.service" not in calls, calls
    assert "systemctl restart incus.service" in calls, calls


def test_append_failure_warns_and_continues(tmp_path):
    r, calls, subuid, subgid = _run(tmp_path, tee_rc=1)
    # tee fails -> warn, and because nothing was added incus is not restarted.
    assert "could not append root:1000:1" in r.stderr, r.stderr
    assert "systemctl restart incus.service" not in calls, calls
    assert r.stdout.strip().endswith("RC=0")


def test_restart_failure_warns(tmp_path):
    r, calls, subuid, subgid = _run(tmp_path, restart_rc=1)
    # Line added but restart fails -> warn with the manual-restart hint.
    assert subuid == "root:1000:1\n", subuid
    assert "could not restart incus" in r.stderr, r.stderr
    assert r.stdout.strip().endswith("RC=0")