"""Regression tests for the Docker official-repo fallback in install-server.sh.

The fallback (`_apt_install_docker_official_repo`, added for Debian/Armbian
trixie — taOS#2) writes /etc/apt/keyrings/docker.asc and
/etc/apt/sources.list.d/docker.list, then rolls the repo config back when
`apt-get update` or `apt-get install` fails.

The rollback originally tracked "did we successfully write this file", not
"did this file exist beforehand", so a host that already carried a customised
Docker repo (an internal mirror, a pinned suite, a corporate signing key) had
that configuration OVERWRITTEN and then DELETED by the failure path. These
tests run the real function against a fake apt root with stubbed
sudo/curl/gpg/apt-get and assert the host is left exactly as it was found:

* pre-existing docker.asc / docker.list are restored byte-for-byte on failure
* files this invocation created are still deleted on failure
* the success path leaves Docker's own repo config in place

The fallback also removes the distro docker.io/containerd/runc to make room
for docker-ce. The caller installs docker.io immediately before entering the
fallback, so a failure after that removal used to leave the host with NO
Docker at all -- strictly worse than before the installer ran. The package
rollback is covered here too.
"""
import os
import subprocess
from pathlib import Path

import pytest

INSTALL_SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "install-server.sh"

PREEXISTING_KEY = "PRE-EXISTING-CORPORATE-DOCKER-KEY\n"
PREEXISTING_LIST = "deb [signed-by=/etc/apt/keyrings/docker.asc] https://mirror.internal/docker bookworm stable\n"

# The fingerprint the script pins for download.docker.com's signing key; the
# gpg stub below must echo it or the function bails before touching apt.
DOCKER_FP = "9DC858229FC7DD38854AE2D88D81803C0EBFCD88"


def _extract_func(name: str) -> str:
    """Return the shell source text for a single function from install-server.sh.

    Extracts from `name() {` up to and including the closing `}` on its own
    line (standard bash function layout used throughout install-server.sh).
    """
    lines = INSTALL_SCRIPT.read_text().splitlines()
    collecting = False
    brace_depth = 0
    collected: list[str] = []
    for line in lines:
        if not collecting:
            if line.startswith(f"{name}()"):
                collecting = True
        if collecting:
            collected.append(line)
            brace_depth += line.count("{") - line.count("}")
            if brace_depth <= 0 and len(collected) > 1:
                break
    return "\n".join(collected)


# Stubs standing in for everything the fallback shells out to. `sudo` just
# drops a leading VAR=value env prefix and exec's the rest unprivileged; the
# /etc/apt prefix is redirected onto a temp root by _APT_ROOT_SUB below, so
# the test exercises the real control flow without touching the host.
_PREAMBLE = r"""
set -euo pipefail
log()  { printf '[log] %s\n' "$*" >&2; }
warn() { printf '[warn] %s\n' "$*" >&2; }

sudo() {
    while [[ $# -gt 0 ]]; do
        case "$1" in
            [A-Z_]*=*) shift; continue ;;
        esac
        break
    done
    "$@"
}

lsb_release() { echo "trixie"; }

# `dpkg -l` output the fallback greps for ^ii to decide what to remove.
# With DOCKER_BUILDX=1 the host also carries Debian's docker-buildx -- on
# trixie `docker.io` -> `docker-cli` -> `Recommends: docker-buildx`, and
# Debian's docker-buildx owns /usr/libexec/docker/cli-plugins/docker-buildx,
# the SAME path Docker's docker-buildx-plugin installs (VM run 4, lead msg
# 10096 item 2: dpkg "trying to overwrite ... which is also in package
# docker-buildx", rollback, "Docker Compose v2 is unavailable").
dpkg() {
    [[ "$DISTRO_PKGS" == "1" ]] || return 0
    printf 'ii  docker.io   20.10.25  amd64  Linux container runtime\n'
    printf 'ii  containerd  1.6.20    amd64  daemon to control runC\n'
    printf 'ii  runc        1.1.5     amd64  Open Container runtime\n'
    if [[ "${DOCKER_BUILDX:-0}" == "1" ]]; then
        printf 'ii  docker-buildx  0.13.1+ds1-2  amd64  Docker CLI plugin for extended build capabilities\n'
    fi
}

curl() {
    local out=""
    while [[ $# -gt 0 ]]; do
        [[ "$1" == "-o" ]] && { out="$2"; shift 2; continue; }
        shift
    done
    printf 'DOCKER-COM-OFFICIAL-KEY\n' > "$out"
}

gpg() { printf 'fpr:::::::::%s:\n' "$DOCKER_FP"; }

# Every apt-get invocation is journalled so the tests can assert that the
# distro packages were removed and then put back. Only the docker-ce install
# is failable -- a reinstall of docker.io must be able to succeed while the
# docker-ce transaction that triggered the rollback fails.
apt-get() {
    printf '%s\n' "$*" >> "$APT_LOG"
    for a in "$@"; do
        case "$a" in
            update)    return "$APT_UPDATE_RC" ;;
            remove)    return 0 ;;
            docker-ce) return "$APT_INSTALL_RC" ;;
        esac
    done
    return 0
}
"""


def _run_preexisting_docker_compose_path(tmp_path):
    script = "\n".join([
        "set -euo pipefail",
        "log()  { printf '[log] %s\\n' \"$*\" >&2; }",
        "warn() { printf '[warn] %s\\n' \"$*\" >&2; }",
        "sudo() {",
        "    while [[ $# -gt 0 ]]; do",
        "        case \"$1\" in",
        "            [A-Z_]*=*) shift; continue ;;",
        "        esac",
        "        break",
        "    done",
        "    \"$@\"",
        "}",
        "uname() { echo Linux; }",
        "apt-cache() { return 1; }",
        "apt-get() { return 0; }",
        "systemctl() { return 0; }",
        "compose_available=0",
        "OFFICIAL_REPO_CALLED=0",
        "docker() {",
        "    case \"${1:-}\" in",
        "        --version) echo 'Docker version 27.0.0' ;;",
        "        info) return 0 ;;",
        "        compose)",
        "            if [[ \"${2:-}\" == version && \"$compose_available\" == 1 ]]; then",
        "                echo 'Docker Compose version v2.30.0'",
        "                return 0",
        "            fi",
        "            echo \"docker: 'compose' is not a docker command\" >&2",
        "            return 1",
        "            ;;",
        "    esac",
        "}",
        "_docker_running() { sudo docker info; }",
        _extract_func("_apt_install_compose"),
        _extract_func("_install_compose_v2"),
        _extract_func("ensure_docker_for_apps"),
        "_apt_install_docker_official_repo() {",
        "    OFFICIAL_REPO_CALLED=1",
        "    compose_available=1",
        "}",
        "ensure_rc=0",
        "ensure_docker_for_apps || ensure_rc=$?",
        "compose_rc=0",
        "docker compose version >/dev/null 2>&1 || compose_rc=$?",
        "printf 'ensure_rc=%s official_repo_called=%s compose_rc=%s\\n' \\",
        "    \"$ensure_rc\" \"$OFFICIAL_REPO_CALLED\" \"$compose_rc\"",
    ])
    proc = subprocess.run(
        ["bash", "-c", script],
        capture_output=True,
        text=True,
        env={**os.environ, "USER": "root", "SUDO_USER": "root", "arch": "aarch64"},
        timeout=30,
    )
    assert "ensure_rc=" in proc.stdout, (
        f"ensure_docker_for_apps never completed.\nstdout={proc.stdout}\nstderr={proc.stderr}"
    )
    values = dict(
        item.split("=", 1)
        for item in proc.stdout.strip().split()
        if "=" in item
    )
    return proc, {key: int(value) for key, value in values.items()}


@pytest.mark.skipif(os.name != "posix", reason="bash-only test")
def test_bookworm_arm64_preexisting_docker_gets_compose_from_official_repo(tmp_path):
    proc, values = _run_preexisting_docker_compose_path(tmp_path)

    assert proc.returncode == 0, f"wrapper failed: {proc.stderr}"
    assert values["ensure_rc"] == 0, f"installer Docker setup failed: {proc.stderr}"
    assert values["official_repo_called"] == 1, (
        "a pre-existing Docker install with no distro Compose package must use "
        f"Docker's official repo fallback; stdout={proc.stdout!r} stderr={proc.stderr!r}"
    )
    assert values["compose_rc"] == 0, (
        "bookworm ARM64-shaped path left 'docker compose' unavailable; "
        f"stdout={proc.stdout!r} stderr={proc.stderr!r}"
    )


def _run_fallback(
    tmp_path,
    *,
    preexisting: bool,
    update_rc: int,
    install_rc: int,
    distro_pkgs: bool = False,
    docker_buildx: bool = False,
):
    """Run the real fallback against a fake apt root.

    Returns (rc, keyring, list, stderr, apt_log). `keyring` / `list` are the
    files' contents afterwards, or None if absent; `apt_log` is one line per
    apt-get invocation, in order. `docker_buildx=True` makes the fake host
    carry Debian's docker-buildx alongside the distro trio (the trixie shape).
    """
    fake = tmp_path / "fakeroot"
    keyrings = fake / "etc/apt/keyrings"
    sources = fake / "etc/apt/sources.list.d"
    keyrings.mkdir(parents=True)
    sources.mkdir(parents=True)
    keyring = keyrings / "docker.asc"
    listfile = sources / "docker.list"
    if preexisting:
        keyring.write_text(PREEXISTING_KEY)
        listfile.write_text(PREEXISTING_LIST)

    # The fallback hardcodes absolute /etc/apt paths (correct in production,
    # untestable in place — `[[ -e ]]` is a builtin, so a sudo stub cannot
    # redirect it). Rebase that one prefix onto the temp root; every branch,
    # backup and restore below is the script's own code, unmodified.
    apt_log = tmp_path / "apt.log"
    apt_log.touch()

    script = "\n".join([
        _PREAMBLE,
        _extract_func("_docker_apt_restore"),
        _extract_func("_docker_restore_distro_pkgs"),
        _extract_func("_apt_install_docker_official_repo"),
        "_apt_install_docker_official_repo && echo RC=0 || echo RC=$?",
    ]).replace("/etc/apt", f"{fake}/etc/apt")
    env = os.environ.copy()
    env.update({
        "DOCKER_FP": DOCKER_FP,
        "APT_LOG": str(apt_log),
        "DISTRO_PKGS": "1" if distro_pkgs else "0",
        "DOCKER_BUILDX": "1" if docker_buildx else "0",
        "APT_UPDATE_RC": str(update_rc),
        "APT_INSTALL_RC": str(install_rc),
    })
    proc = subprocess.run(
        ["bash", "-c", script], capture_output=True, text=True, env=env, timeout=30
    )
    assert "RC=" in proc.stdout, (
        f"fallback never reached its exit line.\nstdout={proc.stdout}\nstderr={proc.stderr}"
    )
    rc = int(proc.stdout.strip().rsplit("RC=", 1)[1].split()[0])
    return (
        rc,
        keyring.read_text() if keyring.exists() else None,
        listfile.read_text() if listfile.exists() else None,
        proc.stderr,
        apt_log.read_text().splitlines(),
    )


@pytest.mark.skipif(os.name != "posix", reason="bash-only test")
class TestDockerRepoFallbackRollback:
    """The fallback must never destroy apt config it did not create."""

    def test_preexisting_files_restored_when_apt_update_fails(self, tmp_path):
        """A host's own docker.asc/docker.list survive an apt-get update failure."""
        rc, keyring, listfile, stderr, _apt = _run_fallback(
            tmp_path, preexisting=True, update_rc=1, install_rc=0
        )
        assert rc == 1, f"fallback should report failure; stderr={stderr}"
        assert keyring == PREEXISTING_KEY, (
            "pre-existing /etc/apt/keyrings/docker.asc was not restored "
            f"(got {keyring!r}); stderr={stderr}"
        )
        assert listfile == PREEXISTING_LIST, (
            "pre-existing /etc/apt/sources.list.d/docker.list was not restored "
            f"(got {listfile!r}); stderr={stderr}"
        )

    def test_preexisting_files_restored_when_apt_install_fails(self, tmp_path):
        """Same guarantee on the later apt-get install failure path."""
        rc, keyring, listfile, stderr, _apt = _run_fallback(
            tmp_path, preexisting=True, update_rc=0, install_rc=1
        )
        assert rc == 1, f"fallback should report failure; stderr={stderr}"
        assert keyring == PREEXISTING_KEY, (
            f"pre-existing docker.asc was not restored (got {keyring!r}); stderr={stderr}"
        )
        assert listfile == PREEXISTING_LIST, (
            f"pre-existing docker.list was not restored (got {listfile!r}); stderr={stderr}"
        )

    def test_files_we_created_are_deleted_when_apt_update_fails(self, tmp_path):
        """The original cleanup still applies to files this invocation created."""
        rc, keyring, listfile, stderr, _apt = _run_fallback(
            tmp_path, preexisting=False, update_rc=1, install_rc=0
        )
        assert rc == 1, f"fallback should report failure; stderr={stderr}"
        assert keyring is None, (
            f"docker.asc created by this run should be removed; stderr={stderr}"
        )
        assert listfile is None, (
            f"docker.list created by this run should be removed; stderr={stderr}"
        )

    def test_success_keeps_dockers_own_repo_config(self, tmp_path):
        """On success the fetched key and docker.com suite stay in place."""
        rc, keyring, listfile, stderr, _apt = _run_fallback(
            tmp_path, preexisting=True, update_rc=0, install_rc=0
        )
        assert rc == 0, f"fallback should succeed; stderr={stderr}"
        assert keyring == "DOCKER-COM-OFFICIAL-KEY\n", (
            f"the fetched docker.com key should be installed (got {keyring!r})"
        )
        assert listfile is not None and "download.docker.com" in listfile, (
            f"docker.list should point at download.docker.com (got {listfile!r})"
        )


@pytest.mark.skipif(os.name != "posix", reason="bash-only test")
class TestDistroPackageRollback:
    """A failed fallback must not leave the host with no Docker at all."""

    @staticmethod
    def _installs(apt_log):
        return [ln for ln in apt_log if " install " in f" {ln} "]

    def test_distro_packages_reinstalled_when_apt_update_fails(self, tmp_path):
        """docker.io/containerd/runc come back after an apt-get update failure."""
        rc, _k, _l, stderr, apt = _run_fallback(
            tmp_path, preexisting=False, update_rc=1, install_rc=0, distro_pkgs=True
        )
        assert rc == 1, f"fallback should report failure; stderr={stderr}"
        assert any("remove" in ln for ln in apt), (
            f"the test never exercised the removal it guards; apt={apt}"
        )
        restored = [
            ln for ln in self._installs(apt)
            if "docker.io" in ln and "containerd" in ln and "runc" in ln
        ]
        assert restored, (
            "distro docker.io/containerd/runc were removed but never reinstalled "
            f"after apt-get update failed -- the host is left with no Docker. apt={apt}"
        )

    def test_distro_packages_reinstalled_when_docker_ce_install_fails(self, tmp_path):
        """Same guarantee when the docker-ce transaction itself fails."""
        rc, _k, _l, stderr, apt = _run_fallback(
            tmp_path, preexisting=False, update_rc=0, install_rc=1, distro_pkgs=True
        )
        assert rc == 1, f"fallback should report failure; stderr={stderr}"
        restored = [
            ln for ln in self._installs(apt)
            if "docker.io" in ln and "containerd" in ln and "runc" in ln
        ]
        assert restored, (
            "distro docker.io/containerd/runc were removed but never reinstalled "
            f"after the docker-ce install failed. apt={apt}"
        )
        # The reinstall must come after the failed docker-ce transaction, not
        # be the removal line read backwards.
        assert apt.index(restored[-1]) > next(
            i for i, ln in enumerate(apt) if "docker-ce" in ln
        ), f"reinstall did not happen after the docker-ce failure; apt={apt}"

    def test_success_does_not_reinstall_the_distro_packages(self, tmp_path):
        """docker-ce installed cleanly: the distro trio must stay removed."""
        rc, _k, _l, stderr, apt = _run_fallback(
            tmp_path, preexisting=False, update_rc=0, install_rc=0, distro_pkgs=True
        )
        assert rc == 0, f"fallback should succeed; stderr={stderr}"
        assert not [
            ln for ln in self._installs(apt)
            if "docker.io" in ln and "runc" in ln
        ], f"docker.io/runc were reinstalled on the success path, undoing the swap; apt={apt}"

    def test_nothing_reinstalled_when_nothing_was_installed(self, tmp_path):
        """No distro packages present: the rollback stays a no-op."""
        rc, _k, _l, stderr, apt = _run_fallback(
            tmp_path, preexisting=False, update_rc=1, install_rc=0, distro_pkgs=False
        )
        assert rc == 1, f"fallback should report failure; stderr={stderr}"
        assert not [ln for ln in apt if "remove" in ln], (
            f"nothing was installed, so nothing should be removed; apt={apt}"
        )
        assert not [ln for ln in self._installs(apt) if "docker.io" in ln], (
            f"nothing was removed, so nothing should be reinstalled; apt={apt}"
        )


@pytest.mark.skipif(os.name != "posix", reason="bash-only test")
class TestTrixieBuildxOverwrite:
    """Debian's docker-buildx must be removed before docker-ce (VM run 4, msg 10096).

    On trixie the Docker step installs docker.io, whose docker-cli Recommends
    docker-buildx; Debian's docker-buildx owns
    /usr/libexec/docker/cli-plugins/docker-buildx, the SAME path Docker's
    docker-buildx-plugin installs. The old removal list (docker.io containerd
    runc) left docker-buildx in place, so apt hit "trying to overwrite ...
    which is also in package docker-buildx", rolled back, and ended with
    "Docker Compose v2 is unavailable" + an unreachable daemon. The fallback
    must remove docker-buildx too (and put it back on the failure paths).
    """

    @staticmethod
    def _removals(apt_log):
        return [ln for ln in apt_log if " remove " in f" {ln} "]

    def test_distro_buildx_removed_before_docker_ce(self, tmp_path):
        """A trixie host's docker-buildx is removed alongside the distro trio."""
        rc, _k, _l, stderr, apt = _run_fallback(
            tmp_path, preexisting=False, update_rc=0, install_rc=0,
            distro_pkgs=True, docker_buildx=True,
        )
        assert rc == 0, f"fallback should succeed; stderr={stderr}"
        removals = self._removals(apt)
        assert any("docker-buildx" in ln for ln in removals), (
            "Debian's docker-buildx was not removed before installing docker-ce; "
            f"docker-buildx-plugin would overwrite its file and dpkg would roll "
            f"back. removals={removals}"
        )
        # the docker-ce install (with docker-buildx-plugin) must come AFTER the removal
        assert next(i for i, ln in enumerate(apt) if "docker-buildx" in ln and " remove " in f" {ln} ") < next(
            i for i, ln in enumerate(apt) if "docker-ce" in ln and " install " in f" {ln} "
        ), f"buildx removal did not precede the docker-ce install; apt={apt}"

    def test_distro_buildx_reinstalled_when_docker_ce_fails(self, tmp_path):
        """A failed fallback puts docker-buildx back with the rest of the trio."""
        rc, _k, _l, stderr, apt = _run_fallback(
            tmp_path, preexisting=False, update_rc=0, install_rc=1,
            distro_pkgs=True, docker_buildx=True,
        )
        assert rc == 1, f"fallback should report failure; stderr={stderr}"
        installs = [ln for ln in apt if " install " in f" {ln} "]
        restored = [ln for ln in installs if "docker-buildx" in ln and "docker-ce" not in ln]
        assert restored, (
            "docker-buildx was removed but never reinstalled after the docker-ce "
            f"install failed -- the host loses buildx. installs={installs}"
        )

    def test_no_buildx_removal_when_host_has_none(self, tmp_path):
        """A host without Debian's docker-buildx: the removal list stays the trio."""
        rc, _k, _l, stderr, apt = _run_fallback(
            tmp_path, preexisting=False, update_rc=0, install_rc=0,
            distro_pkgs=True, docker_buildx=False,
        )
        assert rc == 0, f"fallback should succeed; stderr={stderr}"
        removals = self._removals(apt)
        assert removals and not any("docker-buildx" in ln for ln in removals), (
            f"no docker-buildx on the host, so it must not be removed; removals={removals}"
        )


@pytest.mark.skipif(os.name != "posix", reason="bash-only test")
class TestRestorePurgesLeftoverDockerRepoPkgs:
    """A failed docker-ce install can leave Docker-repo packages unpacked.

    docker-buildx-plugin owns /usr/libexec/docker/cli-plugins/docker-buildx --
    the SAME file Debian's docker-buildx owns (VM run 4, lead msg 10096 item 2).
    If the docker-ce install unpacked the plugin and THEN failed, the rollback's
    reinstall of the recorded distro packages (docker.io/containerd/runc/
    docker-buildx) hits that file conflict and fails too, leaving the host with
    no working buildx. The restore must purge any leftover Docker-repo package
    BEFORE reinstalling the distro ones (CodeRabbit Major on #4814/#4815).
    """

    @staticmethod
    def _restore_script(tmp_path, dpkg_body):
        """Run the real _docker_restore_distro_pkgs against a stubbed dpkg."""
        apt_log = tmp_path / "apt.log"
        apt_log.touch()
        script = "\n".join([
            _PREAMBLE,
            dpkg_body,
            _extract_func("_docker_restore_distro_pkgs"),
            '_docker_restore_distro_pkgs "docker.io containerd runc docker-buildx"',
        ])
        env = os.environ.copy()
        env["APT_LOG"] = str(apt_log)
        proc = subprocess.run(
            ["bash", "-c", script], capture_output=True, text=True, env=env, timeout=30
        )
        return proc, apt_log.read_text().splitlines()

    def test_leftover_plugin_purged_before_distro_restore(self, tmp_path):
        """Plugin unpacked by a failed install is purged before the distro reinstall."""
        dpkg_body = (
            "dpkg() {\n"
            "    printf 'iU  docker-buildx-plugin  27.0.0  amd64  Docker Buildx plugin\\n'\n"
            "}"
        )
        proc, apt = self._restore_script(tmp_path, dpkg_body)
        purges = [
            ln for ln in apt
            if " purge " in f" {ln} " and "docker-buildx-plugin" in ln
        ]
        assert purges, (
            "a leftover docker-buildx-plugin was not purged before restoring the "
            f"distro packages -- the reinstall would hit the file conflict. apt={apt}"
        )
        installs = [
            ln for ln in apt
            if " install " in f" {ln} " and "docker-buildx" in ln and "docker-ce" not in ln
        ]
        assert installs, (
            f"the distro docker-buildx was not reinstalled; apt={apt}\nstderr={proc.stderr}"
        )
        assert apt.index(purges[0]) < apt.index(installs[-1]), (
            f"the purge did not precede the distro reinstall; apt={apt}"
        )

    def test_no_purge_when_no_docker_repo_package_present(self, tmp_path):
        """A clean failure (no plugin unpacked) does not purge anything."""
        dpkg_body = "dpkg() { return 0; }"
        proc, apt = self._restore_script(tmp_path, dpkg_body)
        purges = [ln for ln in apt if " purge " in f" {ln} "]
        assert not purges, (
            f"no Docker-repo package was present, so nothing should be purged; apt={apt}"
        )
        installs = [
            ln for ln in apt
            if " install " in f" {ln} " and "docker-buildx" in ln and "docker-ce" not in ln
        ]
        assert installs, f"the distro packages were still not reinstalled; apt={apt}"
