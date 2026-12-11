"""Regression tests for the install-server.sh Docker rollback guarantees.

A failed Docker official-repo fallback must leave the host exactly as it was
found: pre-existing apt config restored byte-for-byte, files this invocation
created deleted, and the distro Docker packages (docker.io/containerd/runc,
plus Debian's docker-buildx on trixie) removed for docker-ce put back. A
docker-ce install that failed AFTER unpacking a Docker-repo package must not
leave that package behind to collide with the distro reinstall. The official-
repo happy path is covered in test_install_server_docker_fallback.py.
"""

import os
import subprocess

import pytest

from install_server_docker_harness import (
    DOCKER_FP,
    PREEXISTING_KEY,
    PREEXISTING_LIST,
    _PREAMBLE,
    _extract_func,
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
    # untestable in place - `[[ -e ]]` is a builtin, so a sudo stub cannot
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
    def _restore_script(tmp_path, dpkg_body, before=""):
        """Run the real _docker_restore_distro_pkgs against a stubbed dpkg.

        `before` is the snapshot of Docker-repo packages installed BEFORE the
        fallback mutated anything; the restore must purge (leftover minus
        before). Empty by default, which keeps the pre-round-2 callers valid.
        """
        apt_log = tmp_path / "apt.log"
        apt_log.touch()
        script = "\n".join([
            _PREAMBLE,
            dpkg_body,
            _extract_func("_docker_restore_distro_pkgs"),
            f'_docker_restore_distro_pkgs "docker.io containerd runc docker-buildx" "{before}"',
        ])
        env = os.environ.copy()
        env["APT_LOG"] = str(apt_log)
        proc = subprocess.run(
            ["bash", "-c", script], capture_output=True, text=True, env=env, timeout=30
        )
        return proc, apt_log.read_text().splitlines()

    @staticmethod
    def _purged_pkgs(apt):
        """Exact package tokens passed to any `apt-get purge` in the log."""
        pkgs = []
        for ln in apt:
            parts = ln.split()
            if "purge" not in parts:
                continue
            idx = parts.index("purge")
            pkgs.extend(t for t in parts[idx + 1:] if not t.startswith("-"))
        return pkgs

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

    def test_preexisting_docker_ce_not_purged_but_new_plugin_is(self, tmp_path):
        """A Docker-repo package installed BEFORE the fallback must survive.

        A host can already carry docker-ce (plus Debian's docker-buildx) with
        no compose/buildx plugins; the fallback runs to add Compose. If the
        docker-ce install then fails, the rollback must NOT purge the
        pre-existing docker-ce -- that would remove a working engine. It must
        still purge a docker-buildx-plugin the failed install unpacked. The
        purge list is therefore (leftover Docker-repo packages) minus (a
        snapshot taken before the fallback mutated anything) (round-2 CodeRabbit
        Major on #4814/#4815).
        """
        dpkg_body = (
            "dpkg() {\n"
            "    printf 'ii  docker-ce             27.0.0  amd64  Docker Engine (pre-existing)\\n'\n"
            "    printf 'iU  docker-buildx-plugin  27.0.0  amd64  Docker Buildx plugin (newly unpacked)\\n'\n"
            "}\n"
        )
        proc, apt = self._restore_script(tmp_path, dpkg_body, before="docker-ce")
        purged = self._purged_pkgs(apt)
        assert "docker-buildx-plugin" in purged, (
            "the newly unpacked docker-buildx-plugin was not purged; "
            f"apt={apt}\nstderr={proc.stderr}"
        )
        assert "docker-ce" not in purged, (
            "a pre-existing docker-ce was purged -- the rollback removed a "
            f"working engine; purged={purged}\nstderr={proc.stderr}"
        )
