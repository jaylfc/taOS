import os, re, shutil, subprocess
from pathlib import Path

import pytest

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


def _run(tmp_path, pm, init, resolvable=True, unit=True, systemctl_enable_rc=0, rc_service_rc=0, incus_pools=None, had_run=False, incus_body=None, timeout_body='shift; exec "$@"'):
    b = tmp_path / "bin"
    b.mkdir()
    log = tmp_path / "calls.log"
    for tool in ["tee", "grep", "sed", "head", "tail", "awk", "cat", "mktemp", "mv", "rm", "tr", "chmod", "bash", "sh", "env", "mkdir", "rmdir", "test"]:
        p = shutil.which(tool)
        if p:
            os.symlink(p, b / tool)

    def stub(name, body):
        (b / name).write_text(f'#!/bin/sh\necho "{name} $*" >> {log}\n{body}\n')
        (b / name).chmod(0o755)

    make_incus = (
        f"printf '#!/bin/sh\\necho \"incus $*\" >> {log}\\n' > {b}/incus; chmod +x {b}/incus"
    )
    stub("sudo", 'eval "$*"')
    stub("sleep", ":")
    stub("timeout", timeout_body)
    if pm == "apk":
        search_body = 'echo "incus-7.0.1-r1";' if resolvable else "exit 0;"
        stub("apk", f"case \"$1\" in search) {search_body} ;; add) {make_incus} ;; esac")
    elif pm == "pacman":
        stub("pacman", f'case "$1" in -Si) exit {0 if resolvable else 1} ;; -S) {make_incus} ;; esac')
    elif pm == "dnf":
        stub("dnf", f'case "$*" in *install*) {make_incus} ;; esac')
    elif pm == "apt-get":
        stub("apt-get", f'case "$*" in *install*) {make_incus} ;; esac')
        stub("apt-cache", "echo \"incus-base | 6.0 | http://deb\"")
    started = tmp_path / "started"
    if incus_pools is not None:  # installed earlier
        running, pools = incus_pools
        if running:
            started.touch()
        stub("incus", f'case "$1 $2" in "storage list") [ -e {started} ] || exit 1; printf "%s" "{pools}" ;; esac')
    if init == "systemd":
        stub("systemctl", f'case "$1" in cat) exit {0 if unit else 1} ;; enable) : > {started}; exit {systemctl_enable_rc} ;; esac')
    elif init == "openrc":
        stub("rc-update", "")
        stub("rc-service", f"exit {rc_service_rc}")
    if incus_body is not None:  # installed earlier, with its own answers
        stub("incus", incus_body)
    text = SCRIPT.read_text()
    fns = _extract(text, "ensure_container_runtime")
    if "_incus_root_ids()" in text:
        fns = _extract(text, "_incus_root_ids") + "\n" + fns
    if "_wait_incusd()" in text:
        fns = _extract(text, "_wait_incusd") + "\n" + fns
    if "_restart_incusd()" in text:
        fns = _extract(text, "_restart_incusd") + "\n" + fns
    if "_start_incusd()" in text:
        fns = _extract(text, "_start_incusd") + "\n" + fns
    if had_run:
        (tmp_path / "incus" / "database").mkdir(parents=True)
    w = tmp_path / "w.sh"
    # Set env vars for the /run directory checks so tests can control them
    # Only create the directory for the init system being tested
    systemd_run_dir = tmp_path / "run" / "systemd" / "system"
    openrc_run_dir = tmp_path / "run" / "openrc"
    if init == "systemd":
        systemd_run_dir.mkdir(parents=True, exist_ok=True)
    elif init == "openrc":
        openrc_run_dir.mkdir(parents=True, exist_ok=True)
    w.write_text(
        "log(){ echo \"LOG $*\"; }\n"
        "warn(){ echo \"WARN $*\" >&2; }\n"
        "_incus_storage_init(){ :; }\n"
        "os_name=Linux\n"
        "COW_FS_TYPE=ext4\n"
        + fns
        + "\nensure_container_runtime\necho RC=$?\n"
    )
    r = subprocess.run(
        [shutil.which("bash"), str(w)],
        env={
            "PATH": str(b),
            "HOME": str(tmp_path),
            "TAOS_SYSTEMD_RUN_DIR": str(systemd_run_dir),
            "TAOS_OPENRC_RUN_DIR": str(openrc_run_dir),
            "TAOS_ID_RANGE_DIR": str(tmp_path / "etc"),
            "TAOS_INCUS_DIR": str(tmp_path / "incus"),
        },
        capture_output=True,
        text=True,
        timeout=30,
    )
    return r, (log.read_text() if log.exists() else "")


def test_apk_openrc_installs_and_starts(tmp_path):
    r, log = _run(tmp_path, "apk", "openrc")
    assert "apk add incus incus-client" in log, log
    assert "apk add incus-openrc" in log, log
    assert "rc-update add" in log, log
    assert "rc-service" in log, log
    assert "incus admin init --auto" in log, log
    assert r.stdout.strip().endswith("RC=0")


def test_pacman_systemd_installs_and_starts(tmp_path):
    r, log = _run(tmp_path, "pacman", "systemd")
    assert "pacman -S --noconfirm --needed incus" in log, log
    assert "systemctl enable --now incus.service" in log, log
    assert "incus admin init --auto" in log, log
    assert r.stdout.strip().endswith("RC=0")


def test_dnf_systemd_installs_and_starts(tmp_path):
    r, log = _run(tmp_path, "dnf", "systemd")
    assert "dnf install -y -q incus" in log, log
    assert "systemctl enable --now incus.service" in log, log
    assert "incus admin init --auto" in log, log
    assert r.stdout.strip().endswith("RC=0")


def test_apk_systemd_without_unit_skips_init(tmp_path):
    r, log = _run(tmp_path, "apk", "systemd", unit=False)
    assert "apk add incus incus-client" in log, log
    assert "incus.service unit not found" in r.stderr, r.stderr
    assert "incus admin init --auto" not in log, log
    assert r.stdout.strip().endswith("RC=0")


def test_apk_unresolvable_keeps_hint(tmp_path):
    r, log = _run(tmp_path, "apk", "openrc", resolvable=False)
    assert "apk add" not in log, log
    assert "sudo apk add incus" in r.stderr, r.stderr


def test_apt_path_still_runs_incus_init(tmp_path):
    r, log = _run(tmp_path, "apt-get", "systemd")
    assert "apt-get install" in log, log
    assert "incus admin init --auto" in log, log
    assert "systemctl enable" not in log, log


def test_systemd_systemctl_enable_fails_no_incus_init(tmp_path):
    # systemd running (TAOS_SYSTEMD_RUN_DIR exists), but systemctl enable --now fails
    r, log = _run(tmp_path, "apk", "systemd", systemctl_enable_rc=1)
    assert "apk add incus incus-client" in log, log
    assert "systemctl enable --now incus.service" in log, log
    assert "incus admin init --auto" not in log, log
    assert r.stdout.strip().endswith("RC=0")


def test_openrc_rc_service_fails_no_incus_init(tmp_path):
    # OpenRC running (TAOS_OPENRC_RUN_DIR exists + rc-service), but rc-service start fails
    r, log = _run(tmp_path, "apk", "openrc", rc_service_rc=1)
    assert "apk add incus incus-client" in log, log
    assert "rc-update add" in log, log
    assert "rc-service" in log, log
    assert "incus admin init --auto" not in log, log
    assert r.stdout.strip().endswith("RC=0")


@pytest.mark.parametrize("running", [False, True])
def test_a_rerun_finishes_an_incus_setup_that_was_cut_off(tmp_path, running):
    """The first run can stop between the package and its setup, and beta.63
    never started Incus on Fedora. A rerun must not take that as finished."""
    r, log = _run(tmp_path, "dnf", "systemd", incus_pools=(running, ""))
    assert "dnf install" not in log, log
    assert ("systemctl enable --now incus.service" in log) is (not running), log
    assert "incus admin init --auto" in log, log
    assert r.stdout.strip().endswith("RC=0")


def test_a_rerun_leaves_a_configured_incus_alone(tmp_path):
    r, log = _run(tmp_path, "dnf", "systemd", incus_pools=(True, "mypool,dir,,,CREATED"))
    assert "dnf install" not in log, log
    assert "admin init" not in log, log
    assert "systemctl enable" not in log, log
    assert r.stdout.strip().endswith("RC=0")


def test_a_rerun_does_not_start_an_incus_that_somebody_stopped(tmp_path):
    r, log = _run(tmp_path, "dnf", "systemd", incus_pools=(False, "mypool,dir,,,CREATED"), had_run=True)
    assert "systemctl enable" not in log, log
    assert "admin init" not in log, log
    assert "left as it is" in r.stderr, r.stderr
    assert r.stdout.strip().endswith("RC=0")


def test_an_incus_that_stops_after_the_first_answer_is_left_alone(tmp_path):
    """A failed storage query is not an empty list: a configured Incus that
    stops during the run must not be initialised or restarted."""
    etc = tmp_path / "etc"
    etc.mkdir()
    asked = tmp_path / "asked"
    body = f'case "$1 $2" in "storage list") [ -e {asked} ] && exit 1; : > {asked}; echo "mypool,dir,,,CREATED" ;; esac'
    r, log = _run(tmp_path, "dnf", "systemd", incus_body=body)
    assert "admin init" not in log, log
    assert "systemctl restart" not in log, log
    assert not (etc / "subuid").exists()
    assert r.stdout.strip().endswith("RC=0")


def test_an_incus_that_does_not_answer_after_its_start_is_left_alone(tmp_path):
    body = 'case "$1 $2" in "storage list") exit 1 ;; esac'
    r, log = _run(tmp_path, "dnf", "systemd", incus_body=body)
    assert "systemctl enable --now incus.service" in log, log
    assert "admin init" not in log, log
    assert "left as it is" in r.stderr, r.stderr
    assert r.stdout.strip().endswith("RC=0")


@pytest.mark.parametrize("end", ["", "\n"])
def test_the_id_range_starts_on_its_own_line(tmp_path, end):
    """Without a final newline the new range used to be joined to the last
    line, which breaks that user's range and gives root none."""
    etc = tmp_path / "etc"
    etc.mkdir()
    for name in ("subuid", "subgid"):
        (etc / name).write_text("user:524288:65536" + end)
    _run(tmp_path, "dnf", "systemd")
    for name in ("subuid", "subgid"):
        assert (etc / name).read_text() == "user:524288:65536\nroot:1000000:1000000000\n"


def _fake_incus(tmp_path, answers_on, pools="", waitready=1):
    """An incus whose storage list answers from the n-th question on (0: never).
    waitready=1 stands for an incus that has no such command."""
    asked = tmp_path / "asked"
    return (
        f'case "$1 $2" in\n"admin waitready") exit {waitready} ;;\n'
        f'"storage list") echo x >> {asked}; n=$(grep -c x {asked})\n'
        f'  [ {answers_on} -gt 0 ] && [ "$n" -ge {answers_on} ] || exit 1; printf "%s" "{pools}" ;;\nesac'
    )


@pytest.mark.parametrize("waitready,answers_on", [
    (0, 2),  # answers as soon as it is waited for
    (1, 4),  # no waitready: one question before the start, answers on the third try
])
def test_a_started_incus_is_waited_for_and_set_up(tmp_path, waitready, answers_on):
    body = _fake_incus(tmp_path, answers_on, waitready=waitready)
    r, log = _run(tmp_path, "dnf", "systemd", incus_body=body)
    assert "incus admin waitready --timeout=60" in log, log
    assert "incus admin init --auto" in log, log
    assert "does not answer" not in r.stderr, r.stderr
    assert r.stdout.strip().endswith("RC=0")


def test_an_incus_that_never_answers_is_given_up_on(tmp_path):
    r, log = _run(tmp_path, "dnf", "systemd", incus_body=_fake_incus(tmp_path, 0))
    assert log.count("sleep 2") >= 29, log
    assert "admin init" not in log, log
    assert "left as it is" in r.stderr, r.stderr
    assert r.stdout.strip().endswith("RC=0")


def test_a_storage_query_that_hangs_does_not_outlast_the_wait(tmp_path):
    """An Incus that takes the connection and never replies would hold a query
    for an hour, so each one gets the time that is left of the wait."""
    # 124 is what timeout answers when it had to stop the command
    r, log = _run(tmp_path, "dnf", "systemd", incus_body=_fake_incus(tmp_path, 0), timeout_body="exit 124")
    limits = [int(line.split()[1]) for line in log.splitlines() if line.startswith("timeout ")]
    assert limits and all(0 < n <= 60 for n in limits), log
    assert "admin init" not in log, log
    assert "left as it is" in r.stderr, r.stderr
    assert r.stdout.strip().endswith("RC=0")


def test_an_incus_with_a_pool_is_not_waited_for_or_touched(tmp_path):
    r, log = _run(tmp_path, "dnf", "systemd", incus_body=_fake_incus(tmp_path, 1, pools="mypool,dir,,,CREATED"))
    for word in ("waitready", "admin init", "systemctl", "tee"):
        assert word not in log, log
    assert r.stdout.strip().endswith("RC=0")


@pytest.mark.parametrize("answers_on,set_up", [(4, True), (0, False)])
def test_a_restarted_incus_is_waited_for(tmp_path, answers_on, set_up):
    """Running without storage and without an ID range: after the restart the
    setup waits for the answer too."""
    asked = tmp_path / "asked"
    etc = tmp_path / "etc"
    etc.mkdir()
    (etc / "subuid").write_text("")
    (etc / "subgid").write_text("")
    # the first question is answered (no pool); after the restart, the n-th
    body = (
        f'case "$1 $2" in\n"admin waitready") exit 1 ;;\n'
        f'"storage list") echo x >> {asked}; n=$(grep -c x {asked})\n'
        f'  [ "$n" -eq 1 ] && exit 0; [ {answers_on} -gt 0 ] && [ "$n" -ge {answers_on} ] || exit 1 ;;\nesac'
    )
    r, log = _run(tmp_path, "dnf", "systemd", incus_body=body)
    assert "systemctl restart incus.service" in log, log
    assert ("incus admin init --auto" in log) is set_up, log
    assert ("does not answer" in r.stderr) is not set_up, r.stderr
    assert r.stdout.strip().endswith("RC=0")


def test_the_id_range_reads_each_file_on_its_own(tmp_path):
    """Read as one stream, a subuid without a final newline swallowed the first
    line of subgid, and root could get IDs that line already holds."""
    etc = tmp_path / "etc"
    etc.mkdir()
    (etc / "subuid").write_text("user:1000000:65536")
    (etc / "subgid").write_text("other:2000000:65536\nuser:1000000:65536\n")
    _run(tmp_path, "dnf", "systemd")
    for name in ("subuid", "subgid"):
        assert (etc / name).read_text().endswith("\nroot:2065536:1000000000\n")


@pytest.mark.parametrize("has_range", [False, True])
def test_a_running_incus_without_storage_gets_the_id_range_too(tmp_path, has_range):
    etc = tmp_path / "etc"
    etc.mkdir()
    old = "root:65536:900000\n" if has_range else ""
    (etc / "subuid").write_text(old)
    (etc / "subgid").write_text(old)
    _r, log = _run(tmp_path, "dnf", "systemd", incus_pools=(True, ""))
    assert (etc / "subuid").read_text() == (old or "root:1000000:1000000000\n")
    assert ("systemctl restart incus.service" in log) is (not has_range), log
    assert "incus admin init --auto" in log, log


def test_the_id_range_does_not_overlap_one_that_somebody_holds(tmp_path):
    etc = tmp_path / "etc"
    etc.mkdir()
    (etc / "subuid").write_text("user:1048576:65536\n")
    _r, _log = _run(tmp_path, "dnf", "systemd")
    assert (etc / "subuid").read_text() == "user:1048576:65536\nroot:1114112:1000000000\n"
    assert (etc / "subgid").read_text() == "root:1114112:1000000000\n"


@pytest.mark.parametrize("pm", ["dnf", "pacman"])
def test_root_gets_the_id_range_that_incus_needs(tmp_path, pm):
    """Fedora gives root no range. Incus then starts, but refuses every
    container: "System doesn't have a functional idmap setup"."""
    etc = tmp_path / "etc"
    etc.mkdir()
    (etc / "subuid").write_text("user:524288:65536\n")
    (etc / "subgid").write_text("user:524288:65536\nroot:65536:900000\n")
    _r, log = _run(tmp_path, pm, "systemd")
    assert (etc / "subuid").read_text() == "user:524288:65536\nroot:1000000:1000000000\n"
    assert (etc / "subgid").read_text() == "user:524288:65536\nroot:65536:900000\n"  # kept
    assert "systemctl enable --now incus.service" in log, log
