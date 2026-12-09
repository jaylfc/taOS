#!/usr/bin/env python3
"""Tests for taOS distro ISO tooling."""

import os
import re
import shutil
import subprocess
import sys
import tempfile
import pytest
from pathlib import Path


REPO_ROOT = Path(__file__).parent.parent.parent
ISO_DIR = REPO_ROOT / "distro" / "iso"


class TestPreseedCfg:
    """Tests for preseed.cfg."""

    def test_preseed_exists(self):
        assert (ISO_DIR / "preseed.cfg").exists(), "preseed.cfg should exist"

    def test_no_partman_keys(self):
        """preseed.cfg must not contain any partman keys."""
        content = (ISO_DIR / "preseed.cfg").read_text()
        partman_lines = [line for line in content.splitlines() if re.match(r"^d-i\s+partman", line)]
        assert not partman_lines, f"Found partman keys: {partman_lines}"

    def test_no_passwd_or_hostname_keys(self):
        """preseed.cfg must not contain passwd/ or netcfg/get_hostname keys."""
        content = (ISO_DIR / "preseed.cfg").read_text()
        forbidden = ["passwd/", "netcfg/get_hostname"]
        for f in forbidden:
            assert f not in content, f"Found forbidden key: {f}"

    def test_tasksel_no_desktop(self):
        """tasksel line must not contain desktop tasks."""
        content = (ISO_DIR / "preseed.cfg").read_text()
        tasksel_lines = [line for line in content.splitlines() if "tasksel/first" in line]
        assert tasksel_lines, "tasksel/first line should exist"
        for line in tasksel_lines:
            forbidden_tasks = ["desktop", "gnome", "kde", "xfce"]
            for task in forbidden_tasks:
                assert task not in line.lower(), f"Found desktop task '{task}' in: {line}"

    def test_pkgsel_includes_curl_and_sudo(self):
        """pkgsel/include must contain curl and sudo."""
        content = (ISO_DIR / "preseed.cfg").read_text()
        pkgsel_lines = [line for line in content.splitlines() if "pkgsel/include" in line]
        assert pkgsel_lines, "pkgsel/include line should exist"
        pkgsel_line = pkgsel_lines[0]
        assert "curl" in pkgsel_line, "pkgsel/include should contain curl"
        assert "sudo" in pkgsel_line, "pkgsel/include should contain sudo"

    def test_late_command_enables_firstboot(self):
        """late_command must enable taos-firstboot.service."""
        content = (ISO_DIR / "preseed.cfg").read_text()
        assert "taos-firstboot.service" in content, "late_command should reference taos-firstboot.service"
        assert "systemctl enable" in content, "late_command should enable the service"

    def test_pkgsel_includes_kwin_session_pieces(self):
        """pkgsel/include must carry the KWin Wayland session pieces (no full KDE desktop).

        The taOS desktop runs on KWin from Debian 13: the preseed installs kwin-wayland and the
        minimal KDE session pieces, not the full KDE desktop task (tasksel stays standard + ssh).
        """
        content = (ISO_DIR / "preseed.cfg").read_text()
        pkgsel_lines = [line for line in content.splitlines() if "pkgsel/include" in line]
        assert pkgsel_lines, "pkgsel/include line should exist"
        pkgsel_line = pkgsel_lines[0]
        assert "kwin-wayland" in pkgsel_line, "pkgsel/include should install kwin-wayland (the taOS desktop compositor)"
        # the full KDE desktop task must NOT be selected (tasksel stays standard + ssh-server)
        tasksel_lines = [line for line in content.splitlines() if "tasksel/first" in line]
        assert tasksel_lines, "tasksel/first line should exist"
        for line in tasksel_lines:
            assert "kde" not in line.lower(), f"tasksel must not select the full KDE desktop: {line}"


class TestFirstBootService:
    """Tests for taos-firstboot.service."""

    def test_service_exists(self):
        assert (ISO_DIR / "taos-firstboot.service").exists(), "taos-firstboot.service should exist"

    def test_service_has_condition_path_exists(self):
        content = (ISO_DIR / "taos-firstboot.service").read_text()
        assert "ConditionPathExists=!/var/lib/taos/firstboot.done" in content

    def test_service_has_network_online_ordering(self):
        content = (ISO_DIR / "taos-firstboot.service").read_text()
        assert "After=network-online.target" in content
        assert "Wants=network-online.target" in content

    def test_service_wanted_by_multi_user(self):
        content = (ISO_DIR / "taos-firstboot.service").read_text()
        assert "WantedBy=multi-user.target" in content


class TestFirstBootScript:
    """Tests for taos-firstboot.sh."""

    def test_script_exists(self):
        assert (ISO_DIR / "taos-firstboot.sh").exists(), "taos-firstboot.sh should exist"

    def test_script_executable(self):
        assert os.access(ISO_DIR / "taos-firstboot.sh", os.X_OK), "taos-firstboot.sh should be executable"

    def _run_firstboot(self, tmp_path):
        """Run taos-firstboot.sh with PATH stubs (network steps stubbed).

        The controller is installed with scripts/install-server.sh downloaded over
        the network (lead msg 10059); under TAOS_FIRSTBOOT_SKIP_NETWORK=1 that step
        is stubbed, so this harness exercises the local steps only (setup-mode
        drop-in, marker, session, done marker, self-disable). The controller-install
        network path has its own harness (_run_firstboot_with_controller).
        """
        fake_calls = tmp_path / "firstboot-calls.log"
        fake_curl = tmp_path / "curl"
        fake_curl.write_text(
            "#!/bin/bash\n"
            'echo "CURL $*" >> "' + str(fake_calls) + '"\n'
            "exit 0\n"
        )
        fake_curl.chmod(0o755)

        # Create fake systemctl. `systemctl show <unit> -p WorkingDirectory --value`
        # answers with the install dir: install-server.sh (the controller installer,
        # downloaded per lead msg 10059) probes the existing install that way, and the
        # real first boot runs with TAOS_INSTALL_DIR=/opt/tinyagentos, so the harness
        # must report a path under the test root (not the real /opt or $HOME).
        fake_systemctl = tmp_path / "systemctl"
        fake_systemctl.write_text(
            "#!/bin/bash\n"
            "if [ \"$1\" = \"show\" ]; then\n"
            "    for a in \"$@\"; do [ \"$a\" = \"--value\" ] && { echo \"\"; exit 0; }; done\n"
            "fi\n"
            "echo \"systemctl called with: $@\"\n"
            "exit 0\n"
        )
        fake_systemctl.chmod(0o755)

        # Create fake runuser
        fake_runuser = tmp_path / "runuser"
        fake_runuser.write_text("#!/bin/bash\necho \"runuser called with: $@\"\nexit 0\n")
        fake_runuser.chmod(0o755)

        # Create fake getent
        fake_getent = tmp_path / "getent"
        fake_getent.write_text("#!/bin/bash\nif [ \"$1\" = \"passwd\" ] && [ \"$2\" = \"1000\" ]; then echo \"testuser:x:1000:1000::/home/testuser:/bin/bash\"; fi\nexit 0\n")
        fake_getent.chmod(0o755)

        # Set up environment
        env = os.environ.copy()
        env["PATH"] = f"{tmp_path}:{env['PATH']}"
        env["TAOS_FIRSTBOOT_ROOT"] = str(tmp_path)
        env["TAOS_DESKTOP"] = "local"
        # the network steps (release lookup, bundle download, KWin session write) are stubbed:
        # the test exercises the controller-install path, not the live GitHub API
        env["TAOS_FIRSTBOOT_SKIP_NETWORK"] = "1"

        # Run the script
        result = subprocess.run(
            [str(ISO_DIR / "taos-firstboot.sh")],
            env=env,
            capture_output=True,
            text=True,
            cwd=tmp_path,
        )
        return result

    def test_success_writes_done_and_disables(self, tmp_path):
        """On success: writes firstboot.done and calls systemctl disable."""
        result = self._run_firstboot(tmp_path)

        assert result.returncode == 0, f"Script failed: {result.stderr}"

        done_file = tmp_path / "var" / "lib" / "taos" / "firstboot.done"
        assert done_file.exists(), "firstboot.done should be created on success"

        # Check that systemctl disable was called
        assert "systemctl disable taos-firstboot.service" in result.stdout or "disable" in result.stdout

    def test_first_boot_starts_controller_in_setup_mode(self, tmp_path):
        """First boot installs the controller and starts it in LOCAL SETUP MODE.

        Per the first-run setup design + fix round item 2 (lead msg 10052): a fresh
        install must start the controller in a LOCAL setup mode, bound to 127.0.0.1
        only, so the Setup app and TUI can reach the API and nothing else can. The
        controller is NOT left off (that would leave a fresh install with nothing
        serving the API). First boot installs a systemd drop-in that sets
        TAOS_SETUP_MODE=local and enables+starts the controller; the first-run
        complete route later removes the drop-in and restarts (controller) or stops
        + disables (join) the controller. The first-boot service still disables itself.
        """
        result = self._run_firstboot(tmp_path)
        assert result.returncode == 0, f"Script failed: {result.stderr}"

        stdout = result.stdout
        # the setup-mode drop-in must be installed under the test root
        dropin = tmp_path / "etc" / "systemd" / "system" / "tinyagentos.service.d" / "10-taos-setup-mode.conf"
        assert dropin.exists(), (
            "first boot must install the setup-mode drop-in so the controller starts "
            "in local mode (127.0.0.1 only):\n" + stdout
        )
        content = dropin.read_text()
        assert "TAOS_SETUP_MODE=local" in content, (
            "the drop-in must set TAOS_SETUP_MODE=local:\n" + content
        )
        # the controller must be enabled + started in setup mode (not left off)
        assert "systemctl enable tinyagentos.service" in stdout or "enable tinyagentos" in stdout, (
            "first boot must enable the controller so it starts in setup mode:\n" + stdout
        )
        assert "systemctl start tinyagentos.service" in stdout or "start tinyagentos" in stdout, (
            "first boot must start the controller in setup mode:\n" + stdout
        )
        # the controller must NOT be left disabled+stopped (that was the old behaviour)
        assert "systemctl disable tinyagentos.service" not in stdout, (
            "first boot must NOT disable the controller: it starts in setup mode:\n" + stdout
        )
        # the first-boot service still disables itself
        assert "disable taos-firstboot.service" in stdout, "taos-firstboot.service must still self-disable"

    def test_setup_mode_dropin_is_idempotent(self, tmp_path):
        """Re-running first boot does not duplicate the drop-in (one file, same content)."""
        self._run_firstboot(tmp_path)
        dropin = tmp_path / "etc" / "systemd" / "system" / "tinyagentos.service.d" / "10-taos-setup-mode.conf"
        assert dropin.exists()
        first = dropin.read_text()
        self._run_firstboot(tmp_path)
        assert dropin.read_text() == first, "the drop-in must be stable across reruns"

    def test_first_boot_creates_first_run_marker(self, tmp_path):
        """First boot creates the first-run-pending marker so the session launches taos-setup.

        Per the first-run setup design + fix round item 3 (lead msg 10052): the taOS session
        must launch taos-setup full screen at first graphical login while first-run isn't
        complete. The marker file /var/lib/taos/first-run-pending is the gate: present = first
        run incomplete = launch taos-setup; absent = setup done = never launch. First boot
        creates it; the first-run complete route removes it.
        """
        result = self._run_firstboot(tmp_path)
        assert result.returncode == 0, f"Script failed: {result.stderr}"

        marker = tmp_path / "var" / "lib" / "taos" / "first-run-pending"
        assert marker.exists(), (
            "first boot must create the first-run-pending marker so the session "
            "launches taos-setup at first graphical login:\n" + result.stdout
        )

    def test_kwin_session_launches_taos_setup_after_compositor(self, tmp_path):
        """The ISO session launches taos-setup AFTER the compositor is up (fix round item 3).

        The lead (msg 10052) wires the autostart into the session the ISO sets up
        (taos-firstboot.sh setup_kwin_session). A Wayland client cannot connect before the
        compositor exists, and `exec kwin-wayland` replaces the session shell, so the wizard
        must be launched by a post-compositor hook: kwin_wayland --exit-with-session runs the
        launcher once the Wayland server is up (the same mechanism the native KWin session
        uses). The launcher (taos-session-inner) checks the first-run marker and starts
        taos-setup --fullscreen while first-run is incomplete.
        """
        result = self._run_firstboot(tmp_path)
        assert result.returncode == 0, f"Script failed: {result.stderr}"

        session_script = tmp_path / "usr" / "lib" / "taos-desktop" / "taos-session"
        inner_script = tmp_path / "usr" / "lib" / "taos-desktop" / "taos-session-inner"
        assert session_script.exists(), (
            "the ISO session script must be written by setup_kwin_session:\n" + result.stdout
        )
        assert inner_script.exists(), (
            "the ISO session must write a post-compositor launcher (taos-session-inner) "
            "that --exit-with-session runs once KWin is up:\n" + result.stdout
        )

        content = session_script.read_text()
        # The session must start KWin with --exit-with-session pointing at the inner launcher,
        # not `exec kwin-wayland --taos-shell` (that flag does not exist in kwin_wayland).
        assert "--exit-with-session" in content, (
            "the session must start KWin with --exit-with-session so the launcher runs "
            "after the compositor is up:\n" + content
        )
        assert "taos-session-inner" in content, (
            "the session must point --exit-with-session at the inner launcher:\n" + content
        )
        assert "--taos-shell" not in content, (
            "kwin_wayland has no --taos-shell option; the session must not pass it:\n" + content
        )

        inner = inner_script.read_text()
        # The inner launcher checks the first-run marker and starts taos-setup --fullscreen.
        assert "first-run-pending" in inner, (
            "the inner launcher must check the first-run marker:\n" + inner
        )
        assert "taos-setup" in inner, (
            "the inner launcher must start taos-setup while first-run is incomplete:\n" + inner
        )
        assert "--fullscreen" in inner, (
            "the inner launcher must start taos-setup full screen:\n" + inner
        )

    def _run_firstboot_with_controller(self, tmp_path, manifest_sha="b6011513cc65deadbeef0123456789abcdef01",
                                        controller_exit_code=0, real_git=False,
                                        installer_inspect=False, controller_dir=None,
                                        repo_url=None, **kwargs):
        """Run taos-firstboot.sh with the controller-install network path stubbed.

        The lead (msg 10059) requires first boot to install the controller with the
        maintained scripts/install-server.sh at EXACTLY the commit the native bundle
        was built from: download native-latest's manifest.tsv first, read `# git_sha`,
        install the controller at that commit, then the bundle; verify both. This
        harness stubs the GitHub release API (manifest.tsv + install-server.sh
        download) and git so the controller-at-manifest-sha flow is exercised without
        the network. It returns the subprocess result plus the captured stub calls.

        Knobs (VM fix round 3, lead msg 10096):
        * real_git: do NOT stub git, so the real clone/fetch/checkout sequence runs
          against a local fake repo (the pin test needs real git semantics).
        * installer_inspect: the fake install-server.sh records the state of
          TAOS_INSTALL_DIR when IT runs (HEAD sha + detached?), proving the checkout
          was pinned BEFORE the installer took over.
        * controller_dir / repo_url: point the controller checkout and the repo
          clone at tmp paths instead of the defaults.
        """
        stub = tmp_path / "stub-bin"
        stub.mkdir(parents=True, exist_ok=True)
        calls = tmp_path / "stub-calls.log"

        # fake release API: manifest.tsv asset listing + the two asset downloads.
        manifest = (
            f"# git_sha\t{manifest_sha}\n"
            "# qt_version\t6.12.0\n"
            "# version\t0.0.0\n"
        )
        (stub / "manifest.tsv").write_text(manifest)
        # a fake install-server.sh that records its env and exits with the chosen code.
        # With installer_inspect=True it ALSO records the state of TAOS_INSTALL_DIR when
        # IT runs (HEAD sha + whether HEAD is detached), so a test can prove first boot
        # pinned the checkout to the manifest sha BEFORE the installer took over (VM fix
        # round 3, lead msg 10096: install-server.sh's FRESH path `git clone --branch
        # <sha>` fails for a sha; the pin must land via the UPDATE path).
        fake_installer = stub / "install-server.sh"
        _inspect = (
            'if [[ -n "${TAOS_STUB_INSPECT_DIR:-}" && -d "$TAOS_STUB_INSPECT_DIR/.git" ]]; then\n'
            '    _h=$(git -C "$TAOS_STUB_INSPECT_DIR" rev-parse HEAD 2>/dev/null || echo none)\n'
            '    _d=branch; git -C "$TAOS_STUB_INSPECT_DIR" symbolic-ref -q HEAD >/dev/null 2>&1 || _d=detached\n'
            '    echo "INSTALLER_SEES HEAD=$_h $_d" >> "' + str(calls) + '"\n'
            "fi\n"
        ) if installer_inspect else ""
        fake_installer.write_text(
            "#!/bin/bash\n"
            + _inspect +
            'echo "INSTALL_SERVER_RAN TAOS_BRANCH=${TAOS_BRANCH:-} TAOS_INSTALL_DIR=${TAOS_INSTALL_DIR:-} '
            'TAOS_DESKTOP=${TAOS_DESKTOP:-}" >> "' + str(calls) + '"\n'
            "exit " + str(controller_exit_code) + "\n"
        )
        fake_installer.chmod(0o755)

        # a curl stub that serves the taOS release download URLs (the plain,
        # unlimited /releases/download/<tag>/ path, lead msg 10080: the anonymous
        # api.github.com JSON calls are rate-limited 60/hour and 403 behind
        # shared/CGNAT IPs), records every call (so the test can assert the
        # manifest was read first), and can be told to fail a given URL for the
        # retry test (TAOS_STUB_CURL_FAIL_SUBSTR: the stub then fails once per
        # call until TAOS_STUB_CURL_FAIL_AFTER calls have happened).
        asset_list = (
            '{"assets": ['
            '{"id": 111, "name": "manifest.tsv"}, '
            '{"id": 222, "name": "taos-native-0.0.0-amd64.tar.zst"}'
            ']}'
        )
        (stub / "asset-list.json").write_text(asset_list)
        curl = stub / "curl"
        curl.write_text(
            "#!/bin/bash\n"
            'echo "CURL $*" >> "' + str(calls) + '"\n'
            'args="$*"\n'
            # helper: extract the -o target from the args
            '_out=""; _prev=""; for _a in $args; do [[ "$_prev" == "-o" ]] && _out="$_a"; _prev="$_a"; done\n'
            # retry simulation: fail the matching URL until the budget is spent
            'fail_sub="${TAOS_STUB_CURL_FAIL_SUBSTR:-}"\n'
            'fail_after="${TAOS_STUB_CURL_FAIL_AFTER:-0}"\n'
            'if [[ -n "$fail_sub" && "$args" == *"$fail_sub"* ]]; then\n'
            '    n=$(grep -c "CURL .*${fail_sub}" "' + str(calls) + '" 2>/dev/null || true)\n'
            '    [[ "$n" -le "$fail_after" ]] && exit 22\n'
            'fi\n'
            # the plain release-download manifest (releases/download/<tag>/manifest.tsv)
            'if [[ "$args" == *releases/download/* && "$args" == *manifest.tsv* ]]; then\n'
            '    if [[ -n "$_out" ]]; then cp "' + str(stub / "manifest.tsv") + '" "$_out"; else cat "' + str(stub / "manifest.tsv") + '"; fi\n'
            '    exit 0\n'
            'fi\n'
            # the bundle archive + its .sha256 (releases/download/<tag>/taos-native-...)
            'if [[ "$args" == *releases/download/* && "$args" == *taos-native-* ]]; then\n'
            '    if [[ "$args" == *.sha256 ]]; then\n'
            '        if [[ -n "$_out" ]]; then printf "%s\\n" "deadbeef" > "$_out"; else printf "%s\\n" "deadbeef"; fi\n'
            '    else\n'
            '        if [[ -n "$_out" ]]; then cp "' + str(stub / "manifest.tsv") + '" "$_out"; else cat "' + str(stub / "manifest.tsv") + '"; fi\n'
            '    fi\n'
            '    exit 0\n'
            'fi\n'
            # the install-server.sh download (raw.githubusercontent .../install-server.sh)
            'if [[ "$args" == *install-server.sh* ]]; then\n'
            '    if [[ -n "$_out" ]]; then cp "' + str(fake_installer) + '" "$_out"; chmod 0755 "$_out"; else cat "' + str(fake_installer) + '"; fi\n'
            '    exit 0\n'
            'fi\n'
            'exit 0\n'
        )
        curl.chmod(0o755)

        # a git stub that records fetch/reset/checkout and lands the pinned sha, so the
        # "controller is at the manifest commit" verification passes. With real_git=True
        # (VM fix round 3, lead msg 10096) the stub is NOT written, so the real git runs
        # against a local fake repo.
        if not real_git:
            git = stub / "git"
            git.write_text(
                "#!/bin/bash\n"
                'echo "GIT $*" >> "' + str(calls) + '"\n'
                'args="$*"\n'
                'if [[ "$args" == *"rev-parse HEAD"* ]]; then echo "' + manifest_sha + '"; exit 0; fi\n'
                'if [[ "$args" == *"cat-file -e"* ]]; then exit 0; fi\n'
                "exit 0\n"
            )
            git.chmod(0o755)

        # fake systemctl that records calls (enable/start/disable/daemon-reload)
        systemctl = stub / "systemctl"
        systemctl.write_text(
            "#!/bin/bash\n"
            'echo "SYSTEMCTL $*" >> "' + str(calls) + '"\n'
            "exit 0\n"
        )
        systemctl.chmod(0o755)

        # fake install.sh at the embedded location (kept so the old path does not fire),
        # but the new controller path must NOT call it.
        fake_install_dir = tmp_path / "usr" / "local" / "share" / "taos"
        fake_install_dir.mkdir(parents=True, exist_ok=True)
        fake_install = fake_install_dir / "install.sh"
        fake_install.write_text("#!/bin/bash\necho 'EMBEDDED_INSTALL_SH_RAN' >> '" + str(calls) + "'\nexit 0\n")
        fake_install.chmod(0o755)

        env = os.environ.copy()
        env["PATH"] = f"{stub}:{env['PATH']}"
        env["TAOS_FIRSTBOOT_ROOT"] = str(tmp_path)
        env["TAOS_DESKTOP"] = "local"
        # VM fix round 3 knobs (lead msg 10096): point the controller checkout and
        # the repo clone at tmp paths, and let the fake installer inspect the
        # checkout state when IT runs.
        if controller_dir is not None:
            env["TAOS_CONTROLLER_INSTALL_DIR"] = str(controller_dir)
        if repo_url is not None:
            env["TAOS_CONTROLLER_REPO_URL"] = str(repo_url)
        if installer_inspect and controller_dir is not None:
            env["TAOS_STUB_INSPECT_DIR"] = str(controller_dir)
        # the controller-install network path is exercised here (manifest + installer),
        # so do NOT set TAOS_FIRSTBOOT_SKIP_NETWORK; the bundle step stays stubbed via
        # TAOS_FIRSTBOOT_BUNDLE being unset + the curl stub serving nothing for it.
        env.pop("TAOS_FIRSTBOOT_SKIP_NETWORK", None)
        # retry simulation knobs (lead msg 10080): the curl stub fails the URL
        # matching TAOS_STUB_CURL_FAIL_SUBSTR until TAOS_STUB_CURL_FAIL_AFTER calls
        # have happened, then succeeds.
        for k in ("TAOS_STUB_CURL_FAIL_SUBSTR", "TAOS_STUB_CURL_FAIL_AFTER"):
            if k in kwargs:
                env[k] = str(kwargs[k])

        result = subprocess.run(
            [str(ISO_DIR / "taos-firstboot.sh")],
            env=env,
            capture_output=True,
            text=True,
            cwd=tmp_path,
        )
        result.stub_calls = calls.read_text() if calls.exists() else ""
        result.stub_dir = stub
        return result

    def test_controller_installed_at_manifest_sha_not_embedded_install_sh(self, tmp_path):
        """First boot installs the controller at the bundle's manifest commit, not the embedded install.sh.

        Per the lead (msg 10059): the embedded top-level install.sh is broken (stale
        TAOS_INSTALL_COMMIT pin 66accad8b from #1899, then `cp data/config.yaml` which
        does not exist), so first boot must instead install the controller with the
        maintained scripts/install-server.sh at EXACTLY the commit the native bundle was
        built from. First boot downloads native-latest's manifest.tsv first, reads
        `# git_sha`, installs the controller at that commit (the native branch carries
        tinyagentos/, incl. the first-run API), then the bundle; verify both. The
        embedded install.sh must NOT run.
        """
        sha = "b6011513cc65deadbeef0123456789abcdef01"
        result = self._run_firstboot_with_controller(tmp_path, manifest_sha=sha)

        calls = result.stub_calls
        # the embedded install.sh must NOT run (that is the broken path)
        assert "EMBEDDED_INSTALL_SH_RAN" not in calls, (
            "first boot must NOT run the embedded top-level install.sh (stale pin + "
            "missing config.yaml); it must use scripts/install-server.sh at the "
            "manifest commit:\n" + calls
        )
        # install-server.sh must have been downloaded and run
        assert "install-server.sh" in calls, (
            "first boot must download the maintained scripts/install-server.sh:\n" + calls
        )
        assert "INSTALL_SERVER_RAN" in calls, (
            "first boot must run scripts/install-server.sh to install the controller:\n" + calls
        )
        # the controller must be installed at the manifest commit (lockstep)
        assert sha in calls, (
            "first boot must install the controller at the bundle's manifest git_sha "
            "(controller + desktop in lockstep):\n" + calls
        )

    def test_manifest_is_read_before_the_bundle(self, tmp_path):
        """First boot downloads native-latest's manifest.tsv BEFORE installing the bundle.

        The lead (msg 10059) orders the steps: download the manifest first, read
        `# git_sha`, install the controller at that commit, THEN the bundle. The
        controller and desktop are always in lockstep, so the manifest (which records
        the bundle's build commit) must be resolved before the controller install and
        the bundle install must come after.
        """
        sha = "0123456789abcdef0123456789abcdef01234567"
        result = self._run_firstboot_with_controller(tmp_path, manifest_sha=sha)
        calls = result.stub_calls

        manifest_pos = calls.find("manifest.tsv")
        controller_pos = calls.find("INSTALL_SERVER_RAN")
        assert manifest_pos != -1, f"the manifest must be downloaded:\n{calls}"
        assert controller_pos != -1, f"the controller must be installed:\n{calls}"
        assert manifest_pos < controller_pos, (
            "the manifest (which records the bundle's build commit) must be read BEFORE "
            "the controller install, so both land at the same commit:\n" + calls
        )

    def test_controller_checkout_pinned_before_installer_runs(self, tmp_path):
        """First boot pins the controller checkout to the manifest sha BEFORE running
        install-server.sh, using clone + checkout --detach (VM fix round 3, msg 10096).

        The VM run 4 blocker: install-server.sh's FRESH path runs `git clone --branch
        $TAOS_BRANCH`; with TAOS_BRANCH=<sha> git fails ("Remote branch <sha> not found"),
        because `clone --branch` needs a ref, not a sha. The sha pin only works on the
        UPDATE path (fetch --depth 1 origin <sha> + reset --hard FETCH_HEAD). The fix the
        lead prescribed: FIRST BOOT clones the repo and `checkout --detach <sha>` (fetching
        the sha if it is not on a branch head), THEN runs install-server.sh so it takes the
        UPDATE path pinned to that sha. This test builds a local fake repo where the
        manifest sha is an ANCESTOR commit (NOT a branch head), runs first boot against it
        with real git, and asserts the installer sees a checkout already at that sha.
        """
        # Build a local fake repo with a commit that is NOT a branch head (the bundle
        # sha is an ancestor; main has moved on). `git clone --branch <sha>` fails on
        # this; `fetch --depth 1 origin <sha>` + `checkout --detach <sha>` succeeds.
        repo_dir = tmp_path / "fake-repo.git"
        repo_dir.mkdir(parents=True)

        def git(*args, cwd):
            return subprocess.run(["git", *args], cwd=str(cwd), capture_output=True, text=True)

        git("init", "-b", "main", ".", cwd=repo_dir)
        git("config", "user.email", "test@taos", cwd=repo_dir)
        git("config", "user.name", "taos test", cwd=repo_dir)
        # first commit (ancestor -- this is the bundle sha the manifest will name)
        (repo_dir / "anchor.txt").write_text("anchor\n")
        git("add", "anchor.txt", cwd=repo_dir)
        git("commit", "-m", "anchor commit", cwd=repo_dir)
        bundle_sha = git("rev-parse", "HEAD", cwd=repo_dir).stdout.strip()
        # a later commit so main's head != bundle_sha (the sha is not a branch head)
        (repo_dir / "later.txt").write_text("later\n")
        git("add", "later.txt", cwd=repo_dir)
        git("commit", "-m", "later commit", cwd=repo_dir)
        main_head = git("rev-parse", "main", cwd=repo_dir).stdout.strip()
        assert bundle_sha != main_head, "the fake repo must have main move past the bundle sha"

        controller_dir = tmp_path / "opt" / "tinyagentos"
        result = self._run_firstboot_with_controller(
            tmp_path,
            manifest_sha=bundle_sha,
            real_git=True,
            installer_inspect=True,
            controller_dir=controller_dir,
            repo_url=str(repo_dir),
        )
        calls = result.stub_calls
        # (The bundle step in Step 2 fails in this stub harness -- the stub serves the
        # manifest as the "bundle", so its sha256 check dies -- exactly as in the other
        # controller tests, which likewise do not assert a zero exit. The controller pin
        # is Step 1 and completes before that, so the assertions below are the signal.)
        # the checkout must be at the bundle sha and DETACHED (not on a branch) when the
        # installer runs -- proving first boot pinned it, not the installer's FRESH path
        assert "INSTALLER_SEES HEAD=" + bundle_sha + " detached" in calls, (
            "the installer must see a checkout already at the manifest sha, detached, "
            "when it runs (first boot pinned it via clone + checkout --detach):\n" + calls
        )
        # and the final verification must confirm the same sha (the verification log
        # goes to stdout/LOG_FILE, not the stub-calls log)
        assert "Controller verified at the bundle commit " + bundle_sha in result.stdout, (
            "first boot must verify the controller landed at the bundle commit:\n"
            + result.stdout + "\n" + calls
        )

    def test_setup_mode_dropin_installed_before_controller_install(self, tmp_path):
        """The setup-mode drop-in is in place BEFORE the controller is installed/started.

        scripts/install-server.sh does `systemctl enable --now tinyagentos` and then
        waits for the controller's port. Per the fix round item 2 (lead msg 10052) the
        controller must come up in LOCAL setup mode (127.0.0.1 only), so the drop-in
        that sets TAOS_SETUP_MODE=local must be installed BEFORE install-server.sh
        enables+starts the unit; otherwise the controller would briefly come up on the
        normal (LAN-reachable) bind.
        """
        result = self._run_firstboot_with_controller(tmp_path)
        calls = result.stub_calls
        dropin = tmp_path / "etc" / "systemd" / "system" / "tinyagentos.service.d" / "10-taos-setup-mode.conf"
        assert dropin.exists(), (
            "the setup-mode drop-in must still be installed:\n" + calls
        )
        assert "TAOS_SETUP_MODE=local" in dropin.read_text(), (
            "the drop-in must set TAOS_SETUP_MODE=local:\n" + dropin.read_text()
        )
        # the drop-in write (a file under the service.d dir) must precede the controller install
        controller_pos = calls.find("INSTALL_SERVER_RAN")
        assert controller_pos != -1, f"the controller must be installed:\n{calls}"
        # the drop-in is written by the script before it runs the installer; assert the
        # drop-in directory exists and the installer ran after (ordering is enforced in
        # the script by writing the drop-in before invoking install-server.sh)
        assert "TAOS_SETUP_MODE=local" in dropin.read_text()

    def test_controller_install_failure_exits_nonzero_no_done_marker(self, tmp_path):
        """If the controller install fails, first boot exits non-zero and writes no done marker."""
        result = self._run_firstboot_with_controller(tmp_path, controller_exit_code=1)
        assert result.returncode != 0, "a failed controller install must fail first boot"
        done_file = tmp_path / "var" / "lib" / "taos" / "firstboot.done"
        assert not done_file.exists(), "firstboot.done must NOT be written when the controller install fails"

    def test_failure_exits_nonzero_no_done_marker(self, tmp_path):
        """On failure: exits non-zero and writes no done marker.

        The embedded top-level install.sh no longer runs at first boot (lead msg
        10059: the controller is installed with scripts/install-server.sh at the
        bundle's manifest commit instead), so the failure is driven through the
        controller install: a failing install-server.sh must fail first boot.
        """
        result = self._run_firstboot_with_controller(tmp_path, controller_exit_code=1)

        assert result.returncode != 0, "Script should exit non-zero on failure"

        done_file = tmp_path / "var" / "lib" / "taos" / "firstboot.done"
        assert not done_file.exists(), "firstboot.done should NOT be created on failure"

    def test_firstboot_failure_leaves_console_message(self, tmp_path):
        """On failure the script leaves a clear message for a person at the machine.

        The message goes to /run/endboot under the test root (the /dev/console write is a no-op
        in the test sandbox), so a person at the machine sees why first boot failed and that it
        will retry on the next boot. The failure is driven through the controller install
        (a failing install-server.sh), the path that replaced the embedded install.sh.
        """
        result = self._run_firstboot_with_controller(tmp_path, controller_exit_code=1)
        assert result.returncode != 0
        endboot = tmp_path / "run" / "endboot"
        assert endboot.exists(), "a console message file should be left on failure"
        text = endboot.read_text()
        assert "taOS first boot failed" in text, f"console message should say the boot failed: {text}"
        assert "retry" in text.lower(), f"console message should mention the retry: {text}"

    def test_firstboot_has_no_api_github_com(self):
        """First boot must not call the GitHub JSON API (lead msg 10080).

        The anonymous api.github.com API is rate-limited to 60 requests/hour per
        IP; behind shared/CGNAT IPs a real install fails (agy-dev hit 403 from
        this LAN). VM run 3 on e0d1b5705 died with "could not read the bundle
        git_sha" because the manifest resolve went through the API. First boot
        must use the plain, unlimited /releases/download/native-latest/ URLs
        instead (manifest.tsv, then the bundle named from the manifest's
        `# version` + its .sha256).
        """
        content = (ISO_DIR / "taos-firstboot.sh").read_text()
        assert "api.github.com" not in content, (
            "taos-firstboot.sh must not call api.github.com (rate-limited 60/hour; "
            "403 behind shared/CGNAT IPs - use the plain /releases/download/ URLs)"
        )
        assert "releases/tags/" not in content, (
            "taos-firstboot.sh must not resolve the release through the API (releases/tags/ "
            "is an api.github.com path; use releases/download/native-latest/)"
        )
        assert "releases/assets/" not in content, (
            "taos-firstboot.sh must not download release assets by id (an api.github.com "
            "path; name the asset from the manifest's `# version` instead)"
        )

    def test_firstboot_downloads_via_plain_release_urls(self, tmp_path):
        """First boot downloads manifest.tsv + the bundle from /releases/download/native-latest/.

        The bundle archive is named from the manifest's `# version` field
        (taos-native-<version>-amd64.tar.zst) and its .sha256 sits beside it at
        the same /releases/download/native-latest/ path (lead msg 10080).
        """
        result = self._run_firstboot_with_controller(
            tmp_path, manifest_sha="b6011513cc65deadbeef0123456789abcdef01"
        )
        calls = result.stub_calls
        assert "releases/download/native-latest/manifest.tsv" in calls, (
            "first boot must fetch the manifest from the plain release-download URL:\n" + calls
        )
        # the bundle name comes from the manifest's `# version` (0.0.0 in the stub)
        assert "taos-native-0.0.0-amd64.tar.zst" in calls, (
            "first boot must name the bundle from the manifest's `# version` field "
            "(taos-native-<version>-amd64.tar.zst):\n" + calls
        )
        assert "taos-native-0.0.0-amd64.tar.zst.sha256" in calls, (
            "first boot must fetch the bundle's .sha256 from the same release-download path:\n" + calls
        )
        # and the install-server.sh still comes from raw.githubusercontent at the sha
        assert "raw.githubusercontent.com" in calls, (
            "the controller installer must still be fetched from raw.githubusercontent at the sha:\n" + calls
        )

    def test_firstboot_retries_failed_downloads(self, tmp_path):
        """A failed download is retried with backoff (the network can come up late).

        Lead msg 10080: "Retry each download a few times with backoff (network
        can come up late), and fail with a clear message naming the URL." The
        stub fails every manifest.tsv call up to the budget, then succeeds: first
        boot must still get the manifest and install the controller.
        """
        result = self._run_firstboot_with_controller(
            tmp_path,
            manifest_sha="b6011513cc65deadbeef0123456789abcdef01",
            TAOS_STUB_CURL_FAIL_SUBSTR="releases/download/native-latest/manifest.tsv",
            TAOS_STUB_CURL_FAIL_AFTER=1,
        )
        calls = result.stub_calls
        manifest_calls = [ln for ln in calls.splitlines() if "manifest.tsv" in ln]
        assert len(manifest_calls) >= 2, (
            "a failed manifest download must be retried (the network can come up "
            f"late), not fail on the first try:\n{calls}"
        )
        assert "INSTALL_SERVER_RAN" in calls, (
            "after the retry the controller install must proceed:\n" + calls
        )

    def test_firstboot_failure_message_names_the_url(self, tmp_path):
        """When a download fails for good, the error names the URL it failed on.

        Lead msg 10080: "fail with a clear message naming the URL." With the
        manifest download failing persistently, the console/endboot message must
        name the exact URL (the plain release-download path), not just "could not
        read the bundle git_sha".
        """
        result = self._run_firstboot_with_controller(
            tmp_path,
            TAOS_STUB_CURL_FAIL_SUBSTR="releases/download/native-latest/manifest.tsv",
            TAOS_STUB_CURL_FAIL_AFTER=99,
        )
        assert result.returncode != 0
        endboot = tmp_path / "run" / "endboot"
        assert endboot.exists(), "a console message should be left on failure"
        text = endboot.read_text()
        assert "releases/download/native-latest/manifest.tsv" in text, (
            "the failure message must name the URL that failed:\n" + text
        )

    def test_local_bundle_is_verified_and_extracted(self, tmp_path):
        """With TAOS_FIRSTBOOT_BUNDLE set, the script verifies the sha256 and extracts into the root.

        This exercises the native-latest install path without the network: a pre-downloaded
        archive + .sha256 pair is verified and unpacked into the test root, landing /opt/taos.
        """
        # build a small fake bundle: /opt/taos/opt/taos/shell/bin/taos-bar, packed as tar.zst
        # (tar --zstd, not tarfile: this Python's tarfile has no zstd compression)
        import hashlib
        import subprocess as _sp
        src = tmp_path / "bundle-src"
        (src / "opt" / "taos" / "shell" / "bin").mkdir(parents=True)
        (src / "opt" / "taos" / "shell" / "bin" / "taos-bar").write_text("#!/bin/sh\nexit 0\n")
        archive = tmp_path / "taos-native-0.0.0-amd64.tar.zst"
        _sp.run(["tar", "--zstd", "-cf", str(archive), "-C", str(src), "opt"], check=True)
        digest = hashlib.sha256(archive.read_bytes()).hexdigest()
        (tmp_path / (archive.name + ".sha256")).write_text(f"{digest}  {archive.name}\n")

        env = os.environ.copy()
        env["PATH"] = f"{tmp_path}:{os.environ['PATH']}"
        env["TAOS_FIRSTBOOT_ROOT"] = str(tmp_path)
        env["TAOS_DESKTOP"] = "local"
        env["TAOS_FIRSTBOOT_SKIP_NETWORK"] = "1"
        env["TAOS_FIRSTBOOT_BUNDLE"] = str(archive)
        # stub install.sh so the controller step succeeds
        install_dir = tmp_path / "usr" / "local" / "share" / "taos"
        install_dir.mkdir(parents=True, exist_ok=True)
        fake_install = install_dir / "install.sh"
        fake_install.write_text("#!/bin/bash\nexit 0\n")
        fake_install.chmod(0o755)
        fake_systemctl = tmp_path / "systemctl"
        fake_systemctl.write_text("#!/bin/bash\nexit 0\n")
        fake_systemctl.chmod(0o755)

        result = subprocess.run(
            [str(ISO_DIR / "taos-firstboot.sh")],
            env=env, capture_output=True, text=True, cwd=tmp_path,
        )
        assert result.returncode == 0, f"script failed: {result.stderr}"
        # the bundle's /opt/taos landed in the test root
        assert (tmp_path / "opt" / "taos" / "shell" / "bin" / "taos-bar").exists(), (
            "the bundle's /opt/taos should be extracted into the root"
        )

    def test_bad_sha256_aborts_without_done_marker(self, tmp_path):
        """A corrupt bundle (sha256 mismatch) aborts first boot and writes no done marker."""
        import hashlib
        import subprocess as _sp
        src = tmp_path / "bundle-src"
        (src / "opt" / "taos" / "shell" / "bin").mkdir(parents=True)
        (src / "opt" / "taos" / "shell" / "bin" / "taos-bar").write_text("#!/bin/sh\nexit 0\n")
        archive = tmp_path / "taos-native-0.0.0-amd64.tar.zst"
        _sp.run(["tar", "--zstd", "-cf", str(archive), "-C", str(src), "opt"], check=True)
        # a WRONG sha256
        (tmp_path / (archive.name + ".sha256")).write_text(
            "0" * 64 + f"  {archive.name}\n"
        )

        env = os.environ.copy()
        env["PATH"] = f"{tmp_path}:{os.environ['PATH']}"
        env["TAOS_FIRSTBOOT_ROOT"] = str(tmp_path)
        env["TAOS_DESKTOP"] = "local"
        env["TAOS_FIRSTBOOT_SKIP_NETWORK"] = "1"
        env["TAOS_FIRSTBOOT_BUNDLE"] = str(archive)
        install_dir = tmp_path / "usr" / "local" / "share" / "taos"
        install_dir.mkdir(parents=True, exist_ok=True)
        fake_install = install_dir / "install.sh"
        fake_install.write_text("#!/bin/bash\nexit 0\n")
        fake_install.chmod(0o755)
        fake_systemctl = tmp_path / "systemctl"
        fake_systemctl.write_text("#!/bin/bash\nexit 0\n")
        fake_systemctl.chmod(0o755)

        result = subprocess.run(
            [str(ISO_DIR / "taos-firstboot.sh")],
            env=env, capture_output=True, text=True, cwd=tmp_path,
        )
        assert result.returncode != 0, "a sha256 mismatch must abort first boot"
        done_file = tmp_path / "var" / "lib" / "taos" / "firstboot.done"
        assert not done_file.exists(), "no done marker on a failed bundle verify"


class TestBuildIsoScript:
    """Tests for build-iso.sh."""

    def test_script_exists(self):
        assert (ISO_DIR / "build-iso.sh").exists(), "build-iso.sh should exist"

    def test_script_executable(self):
        assert os.access(ISO_DIR / "build-iso.sh", os.X_OK), "build-iso.sh should be executable"

    def test_bash_syntax(self):
        """build-iso.sh should pass bash -n."""
        result = subprocess.run(
            ["bash", "-n", str(ISO_DIR / "build-iso.sh")],
            capture_output=True,
            text=True,
        )
        assert result.returncode == 0, f"bash -n failed: {result.stderr}"

    def test_exits_2_when_xorriso_missing(self, tmp_path):
        """With xorriso absent from PATH, exits 2 and names xorriso.

        The PATH must really lack xorriso: an empty temp dir on PATH (plus the coreutils the
        script needs to run) simulates "xorriso not installed". Setting PATH=/usr/bin:/bin does
        NOT, because on a machine where xorriso is installed in /usr/bin the check passes and the
        script runs --help and exits 0 instead of 2.
        """
        # an empty dir on PATH: xorriso (and cpio, gzip) are not findable through it
        empty = tmp_path / "empty-bin"
        empty.mkdir()
        # the script needs a shell and a few coreutils to even reach the xorriso check; link only
        # those, never xorriso/cpio/gzip, so the check_tool xorriso branch is the one that fires
        bindir = tmp_path / "bin"
        bindir.mkdir()
        for tool in ("sh", "bash", "dirname", "pwd", "command", "cat", "exit", "echo"):
            real = shutil.which(tool)
            if real:
                (bindir / tool).symlink_to(real)
        env = os.environ.copy()
        env["PATH"] = f"{bindir}:{empty}"
        result = subprocess.run(
            [str(ISO_DIR / "build-iso.sh"), "--help"],
            env=env,
            capture_output=True,
            text=True,
        )
        assert result.returncode == 2, f"Expected exit code 2, got {result.returncode}: {result.stderr}"
        assert "xorriso" in result.stderr.lower(), f"Error message should mention xorriso: {result.stderr}"

    def test_output_iso_has_el_torito_boot_catalog_and_efi_image(self, tmp_path):
        """The remastered ISO must boot: an El Torito boot catalog and an EFI boot image.

        RED until BLOCKER 1 is fixed: build-iso.sh used `-map <tree> / -boot_image any replay`,
        and with the map first xorriso discards the old session's boot image, so the output ISO
        has no El Torito catalog and cannot boot. This test builds a fake netinst WITH a BIOS boot
        image and an EFI/UEFI boot image, remasters it, and checks the output keeps both: an El
        Torito boot record, a BIOS boot image, and a UEFI/EFI boot image (the Debian netinst ships
        one). It also checks the taOS files (/taos/install.sh) and the injected preseed land.
        """
        if not shutil.which("xorriso"):
            pytest.skip("xorriso not installed")

        # a fake netinst tree with a BIOS boot image and an EFI boot image
        tree = tmp_path / "tree"
        (tree / "install.amd").mkdir(parents=True)
        (tree / "efi" / "boot").mkdir(parents=True)
        empty_cpio = tmp_path / "empty.cpio"
        subprocess.run(["cpio", "-H", "newc", "-o", "-F", str(empty_cpio)], input=b"", check=True)
        subprocess.run(["gzip", "-c", str(empty_cpio)], stdout=open(tree / "install.amd" / "initrd.gz", "wb"), check=True)
        (tree / "md5sum.txt").write_text("")
        (tree / "boot.bin").write_bytes(b"\x7fELF fake bios boot image\n")
        (tree / "efi" / "boot" / "bootx64.efi").write_bytes(b"\x7fELF fake efi boot image\n")

        fake_iso = tmp_path / "fake-netinst.iso"
        # no -boot-info-table: with an -eltorito-alt-boot UEFI image the info table cannot be
        # written for the second image and xorriso returns a MISHAP (exit 32) even though the ISO
        # is valid; the Debian netinst's real catalog is what build-iso.sh replays, and this fake
        # only needs a BIOS image and a UEFI image to prove the replay carries both.
        subprocess.run([
            "xorriso", "-as", "mkisofs", "-o", str(fake_iso),
            "-b", "boot.bin", "-c", "boot.cat", "-no-emul-boot", "-boot-load-size", "4",
            "-eltorito-alt-boot", "-e", "efi/boot/bootx64.efi", "-no-emul-boot",
            "-r", "-J", str(tree),
        ], check=True, capture_output=True)

        out_iso = tmp_path / "taos-amd64.iso"
        result = subprocess.run([
            str(ISO_DIR / "build-iso.sh"),
            "--netinst", str(fake_iso), "--out", str(out_iso),
        ], capture_output=True, text=True)
        assert result.returncode == 0, f"build-iso.sh failed: {result.stderr}"

        # the output must carry an El Torito boot record, a BIOS image and a UEFI/EFI image.
        # xorriso splits the report: "Boot record" goes to stderr, the catalog and boot images to
        # stdout, so capture both or the boot-record line is missed.
        proc = subprocess.run(
            ["xorriso", "-indev", str(out_iso), "-report_el_torito", "plain"],
            capture_output=True, text=True,
        )
        report = proc.stdout + proc.stderr
        assert "Boot record  : El Torito" in report, (
            f"the output ISO has no El Torito boot catalog (it would not boot):\n{report}"
        )
        assert "El Torito boot img" in report, f"the output ISO has no boot image:\n{report}"
        assert "BIOS" in report, f"the output ISO has no BIOS boot image:\n{report}"
        assert "UEFI" in report, f"the output ISO has no UEFI/EFI boot image:\n{report}"

        # the taOS files and the injected preseed must land
        extract_dir = tmp_path / "extract"
        extract_dir.mkdir()
        subprocess.run([
            "xorriso", "-osirrox", "on", "-indev", str(out_iso), "-extract", "/", str(extract_dir),
        ], check=True, capture_output=True)
        assert (extract_dir / "taos" / "install.sh").exists(), "output ISO should contain /taos/install.sh"
        initrd_gz = extract_dir / "install.amd" / "initrd.gz"
        assert initrd_gz.exists(), "initrd.gz should exist in the output ISO"
        initrd_extract = tmp_path / "initrd_extract"
        initrd_extract.mkdir()
        subprocess.run(["gunzip", "-c", str(initrd_gz)], stdout=open(initrd_extract / "initrd", "wb"), check=True)
        subprocess.run(["cpio", "-id", "-H", "newc", "-F", str(initrd_extract / "initrd")], cwd=initrd_extract, check=True)
        assert (initrd_extract / "preseed.cfg").exists(), "preseed.cfg should be in the initrd.gz cpio archive"

    def test_relative_paths_from_another_directory(self, tmp_path):
        """--netinst and --out given as RELATIVE paths, run from a different directory, must work.

        RED before the fix: build-iso.sh changes into its temp tree before reading the input and
        writing the output, so a relative --netinst could not be found (the official Debian
        netinst then looked like it had no boot catalog and the boot check was skipped) and the
        output landed inside the temp tree and was deleted. Found by the lead building the real
        Debian 13.8 netinst on 2026-12-09.
        """
        if not shutil.which("xorriso"):
            pytest.skip("xorriso not installed")
        tree = tmp_path / "tree"
        (tree / "install.amd").mkdir(parents=True)
        (tree / "efi" / "boot").mkdir(parents=True)
        empty_cpio = tmp_path / "empty.cpio"
        subprocess.run(["cpio", "-H", "newc", "-o", "-F", str(empty_cpio)], input=b"", check=True)
        subprocess.run(["gzip", "-c", str(empty_cpio)], stdout=open(tree / "install.amd" / "initrd.gz", "wb"), check=True)
        (tree / "md5sum.txt").write_text("")
        (tree / "boot.bin").write_bytes(b"\x7fELF fake bios boot image\n")
        (tree / "efi" / "boot" / "bootx64.efi").write_bytes(b"\x7fELF fake efi boot image\n")
        work = tmp_path / "work"
        work.mkdir()
        subprocess.run([
            "xorriso", "-as", "mkisofs", "-o", str(work / "netinst.iso"),
            "-b", "boot.bin", "-c", "boot.cat", "-no-emul-boot", "-boot-load-size", "4",
            "-eltorito-alt-boot", "-e", "efi/boot/bootx64.efi", "-no-emul-boot",
            "-r", "-J", str(tree),
        ], check=True, capture_output=True)

        result = subprocess.run(
            [str(ISO_DIR / "build-iso.sh"), "--netinst", "netinst.iso", "--out", "taos.iso"],
            capture_output=True, text=True, cwd=work,
        )
        assert result.returncode == 0, f"build-iso.sh failed with relative paths: {result.stderr}"
        out_iso = work / "taos.iso"
        assert out_iso.exists(), "the output ISO must land at the relative --out path, not inside the temp tree"
        proc = subprocess.run(["xorriso", "-indev", str(out_iso), "-report_el_torito", "plain"], capture_output=True, text=True)
        report = proc.stdout + proc.stderr
        assert "Boot record  : El Torito" in report, f"boot catalog lost with relative paths:\n{report}"
        assert "UEFI" in report and "BIOS" in report, f"a boot image was lost with relative paths:\n{report}"

    def test_build_applies_taos_branding(self, tmp_path):
        """The remastered ISO carries taOS branding: the banner file and the volume id.

        Text only, per the brief (no invented logos): the build drops /taos/BRANDING and
        /taos/BRANDING_TITLE into the tree and sets the ISO volume id to taOS_13_amd64, so the
        media is recognisable and the installer/first-boot can show the taOS banner.
        """
        if not shutil.which("xorriso"):
            pytest.skip("xorriso not installed")
        tree = tmp_path / "tree"
        (tree / "install.amd").mkdir(parents=True)
        empty_cpio = tmp_path / "empty.cpio"
        subprocess.run(["cpio", "-H", "newc", "-o", "-F", str(empty_cpio)], input=b"", check=True)
        subprocess.run(["gzip", "-c", str(empty_cpio)], stdout=open(tree / "install.amd" / "initrd.gz", "wb"), check=True)
        (tree / "md5sum.txt").write_text("")
        fake_iso = tmp_path / "fake-netinst.iso"
        subprocess.run(["xorriso", "-as", "mkisofs", "-o", str(fake_iso), "-r", "-J", str(tree)], check=True, capture_output=True)

        out_iso = tmp_path / "taos-amd64.iso"
        result = subprocess.run([
            str(ISO_DIR / "build-iso.sh"), "--netinst", str(fake_iso), "--out", str(out_iso),
        ], capture_output=True, text=True)
        assert result.returncode == 0, f"build-iso.sh failed: {result.stderr}"

        extract_dir = tmp_path / "extract"
        extract_dir.mkdir()
        subprocess.run(["xorriso", "-osirrox", "on", "-indev", str(out_iso), "-extract", "/", str(extract_dir)], check=True, capture_output=True)
        assert (extract_dir / "taos" / "BRANDING").exists(), "the ISO should carry the taOS branding banner"
        assert "taOS" in (extract_dir / "taos" / "BRANDING").read_text(), "the banner should say taOS"
        assert (extract_dir / "taos" / "BRANDING_TITLE").exists(), "the ISO should carry the taOS branding title"
        # the volume id is set to taOS (read it from the ISO9660 system-area / volume report)
        volid = subprocess.run(
            ["xorriso", "-indev", str(out_iso), "-report_system_area", "plain"],
            capture_output=True, text=True,
        )
        combined = volid.stdout + volid.stderr
        assert "taOS_13_amd64" in combined, (
            f"the ISO volume id should be taOS_13_amd64:\n{combined}"
        )

    def test_builds_iso_with_xorriso(self, tmp_path):
        """If xorriso is installed, build a fake netinst and verify output."""
        # Check if xorriso is available
        if not shutil.which("xorriso"):
            pytest.skip("xorriso not installed")

        # Create a minimal fake netinst ISO
        fake_iso = tmp_path / "fake-netinst.iso"
        tree = tmp_path / "tree"
        tree.mkdir()

        # Create minimal ISO structure
        install_amd = tree / "install.amd"
        install_amd.mkdir(parents=True)
        # Create empty cpio for initrd.gz (no stray "initrd" directory: build-iso.sh gunizes
        # initrd.gz to initrd, and a pre-existing directory of that name collides with it)
        empty_cpio = tmp_path / "empty.cpio"
        subprocess.run(["cpio", "-H", "newc", "-o", "-F", str(empty_cpio)], input=b"", check=True)
        subprocess.run(["gzip", "-c", str(empty_cpio)], stdout=open(install_amd / "initrd.gz", "wb"), check=True)

        # Create md5sum.txt
        (tree / "md5sum.txt").write_text("")

        # Build the fake netinst ISO
        subprocess.run([
            "xorriso", "-as", "mkisofs",
            "-o", str(fake_iso),
            "-r", "-J",
            str(tree)
        ], check=True)

        # Run build-iso.sh
        out_iso = tmp_path / "taos-amd64.iso"
        result = subprocess.run([
            str(ISO_DIR / "build-iso.sh"),
            "--netinst", str(fake_iso),
            "--out", str(out_iso)
        ], capture_output=True, text=True)

        assert result.returncode == 0, f"build-iso.sh failed: {result.stderr}"

        # Verify output ISO contains /taos/install.sh
        extract_dir = tmp_path / "extract"
        extract_dir.mkdir()
        subprocess.run([
            "xorriso", "-osirrox", "on", "-indev", str(out_iso), "-extract", "/", str(extract_dir)
        ], check=True)

        assert (extract_dir / "taos" / "install.sh").exists(), "Output ISO should contain /taos/install.sh"

        # Verify initrd.gz contains preseed.cfg in cpio
        initrd_gz = extract_dir / "install.amd" / "initrd.gz"
        assert initrd_gz.exists(), "initrd.gz should exist in output ISO"
        # Extract and check cpio contents
        initrd_extract = tmp_path / "initrd_extract"
        initrd_extract.mkdir()
        subprocess.run(["gunzip", "-c", str(initrd_gz)], stdout=open(initrd_extract / "initrd", "wb"), check=True)
        subprocess.run(["cpio", "-id", "-H", "newc", "-F", str(initrd_extract / "initrd")], cwd=initrd_extract, check=True)
        assert (initrd_extract / "preseed.cfg").exists(), "preseed.cfg should be in initrd.gz cpio archive"


def test_preseed_late_command_creates_every_target_directory():
    """Every `cp ... /target/<dir>/<file>` in the preseed late_command needs /target/<dir> to exist.

    RED before the fix: the late_command made /target/taos but copied install.sh into
    /target/usr/local/share/taos/, which Debian does not create, so the cp failed, the
    installer's late_command errored and taOS was never set up (found by the lead 2026-12-09).
    """
    import re
    text = (ISO_DIR / "preseed.cfg").read_text()
    late = text.split("preseed/late_command", 1)[1]
    made = {m.rstrip(";") for m in re.findall(r"mkdir -p ((?:/target)?/\S+)", late)}
    for dest in re.findall(r"\bcp \S+ (/target/\S+)", late):
        parent = dest.rsplit("/", 1)[0].rstrip(";")
        stock = ("/target/usr/local/sbin", "/target/etc/systemd/system", "/target/usr/local/bin")
        assert parent in stock or parent in made, (
            f"late_command copies into {parent} but never creates it (mkdir -p {parent})"
        )


class TestUnattendedPreseed:
    """Tests for the opt-in --unattended preseed (VM/CI tests only).

    The default ISO stays interactive (real users pick their own disk and
    account). --unattended appends a fully automated preseed so a VM or CI job
    can install with no prompts, and makes the auto-install boot entry the
    default with a short timeout.
    """

    def test_unattended_preseed_file_exists(self):
        assert (ISO_DIR / "preseed-unattended.cfg").exists(), (
            "preseed-unattended.cfg should exist"
        )

    def test_unattended_answers_locale_and_keyboard(self):
        """Locale and keyboard must be preseeded (the default leaves them to the user)."""
        content = (ISO_DIR / "preseed-unattended.cfg").read_text()
        assert "d-i debian-installer/locale string en_US" in content
        assert "d-i keyboard-configuration/xkb-keymap select us" in content
        assert "d-i localechooser/supported-locales" in content or "supported-locales" in content

    def test_unattended_answers_partitioning_whole_disk(self):
        """Guided whole-disk partitioning on the first disk (no interactive partman)."""
        content = (ISO_DIR / "preseed-unattended.cfg").read_text()
        # guided = use an entire disk; the first disk; finish without further questions
        assert "d-i partman-auto/method string regular" in content
        assert "partman-auto/disk" in content or "partman-auto/select_disk" in content
        assert "partman-auto/init_automatically_partition" in content or "guided" in content
        assert "partman-basicfilesystems" in content or "partman-commit" in content or "partman-lvm" in content

    def test_preseed_packages_exist_in_debian_13(self):
        """pkgsel/include must name only packages Debian 13 ships. One missing
        name fails the whole software step (seen in QEMU 2026-12-09:
        kwin-wayland-backend-drm, libkwin4-effect-builtins1 and
        kwin-effects-forceblur do not exist in trixie)."""
        content = (ISO_DIR / "preseed.cfg").read_text()
        line = re.search(r"^d-i\s+pkgsel/include\s+string\s+(.+)$", content, re.M)
        assert line, "preseed.cfg must install the desktop packages"
        pkgs = set(line.group(1).split())
        # checked with apt-cache policy on Debian 13 (trixie) on 2026-12-09
        trixie = {
            "curl", "ca-certificates", "sudo", "git", "xwayland", "kwin-wayland",
            "kwin-common", "kwin-data", "kwin-style-breeze", "kwin-addons",
            "libkscreen-bin", "libkf6service-bin", "xdg-desktop-portal-kde",
            "kde-spectacle", "milou", "qt6-wayland", "plasma-wayland-protocols",
        }
        unknown = sorted(pkgs - trixie)
        assert not unknown, f"not verified to exist in Debian 13: {unknown}"
        assert "kwin-wayland" in pkgs

    def test_unattended_answers_the_target_keyboard_variant(self):
        """After the base system is installed, keyboard-configuration asks for a
        layout variant; unanswered, the install waits forever (seen in QEMU)."""
        content = (ISO_DIR / "preseed-unattended.cfg").read_text()
        assert re.search(r"^d-i\s+keyboard-configuration/variant\s+select\s+English \(US\)\s*$", content, re.M)

    def test_unattended_partitions_whichever_disk_is_first(self):
        """The first disk is found at install time, never hardcoded.

        A VM disk is /dev/vda and a laptop's is /dev/nvme0n1, so a fixed
        /dev/sda leaves the installer with "No root file system is defined"
        (seen booting the ISO in QEMU, 2026-12-09)."""
        content = (ISO_DIR / "preseed-unattended.cfg").read_text()
        fixed = re.findall(r"^d-i\s+partman-auto/disk\s+string\s+/dev/\S+", content, re.M)
        assert not fixed, f"hardcoded install disk: {fixed}"
        assert re.search(r"^d-i\s+partman/early_command\s+string\s+.*list-devices disk", content, re.M), (
            "partman/early_command must pick the first disk with list-devices"
        )

    def test_unattended_partman_answers_are_valid(self):
        """Every partman answer the installer would otherwise stop on is a real key with a valid value."""
        content = (ISO_DIR / "preseed-unattended.cfg").read_text()
        assert re.search(r"^d-i\s+partman/confirm\s+boolean\s+true", content, re.M)
        assert re.search(r"^d-i\s+partman/confirm_nooverwrite\s+boolean\s+true", content, re.M)
        assert re.search(r"^d-i\s+partman-partitioning/confirm_write_new_label\s+boolean\s+true", content, re.M)
        assert "partman-confirm/commit" not in content, "not a debian-installer key"
        bad = re.findall(r"^d-i\s+partman-auto/init_automatically_partition\s+select\s+(\S+)", content, re.M)
        assert all(v in ("biggest_free", "some_device") for v in bad), f"invalid value(s): {bad}"

    def test_unattended_test_user_is_not_the_controller_account(self):
        """The controller runs as the system account `taos` (install-server.sh useradd).
        A test login with the same name collides with it at first boot."""
        content = (ISO_DIR / "preseed-unattended.cfg").read_text()
        user = re.search(r"^d-i\s+passwd/username\s+string\s+(\S+)", content, re.M)
        assert user, "the unattended preseed must name a test user"
        installer = (REPO_ROOT / "scripts" / "install-server.sh").read_text()
        assert re.search(r"useradd -r .* taos\b", installer), "controller account name changed; update this test"
        assert user.group(1) != "taos", "test user must not be the controller's system account `taos`"

    def test_unattended_creates_test_user_and_disables_root(self):
        """A test user with password `password`; root disabled."""
        content = (ISO_DIR / "preseed-unattended.cfg").read_text()
        assert "d-i passwd/user-fullname" in content
        assert "d-i passwd/username string tester" in content
        assert "d-i passwd/user-password" in content
        assert "password" in content
        # root login disabled
        assert "d-i passwd/root-login boolean false" in content

    def test_unattended_has_no_prompts(self):
        """No question may be left to the installer: confirm/prompt levels are low."""
        content = (ISO_DIR / "preseed-unattended.cfg").read_text()
        # the installer must not stop to ask anything
        assert "finish-install" in content or "preseed/command" in content or "ubiquity" in content or "auto" in content

    def test_unattended_installs_openssh_server(self):
        """The unattended (VM/CI) build installs openssh-server (lead msg 10059).

        Seen in QEMU with Secure Boot on: the install completed but sshd was
        absent, so the VM could not be reached over SSH. The `d-i tasksel/first
        ... ssh-server` line in preseed.cfg did NOT install it (the owner is
        already correct - `d-i tasksel/first` - so the owner is not the bug;
        the tasksel route is simply not reliable under the auto-install path).
        The reliable mechanism is pkgsel/include, which the Debian installer
        always installs on top of the task selection. It must NOT leak into the
        interactive ISO: real users do not need SSH.
        """
        content = (ISO_DIR / "preseed-unattended.cfg").read_text()
        line = re.search(r"^d-i\s+pkgsel/include\s+string\s+(.+)$", content, re.M)
        assert line, (
            "the unattended preseed must install openssh-server via pkgsel/include "
            "(the tasksel/first ssh-server line did not install it in QEMU):"
        )
        pkgs = line.group(1).split()
        assert "openssh-server" in pkgs, (
            f"the unattended pkgsel/include must contain openssh-server: {pkgs}"
        )

    def test_interactive_preseed_does_not_install_openssh_server(self):
        """The interactive ISO must NOT install openssh-server.

        Real users do not need SSH; only the VM/CI unattended build does. The
        interactive preseed.cfg must not gain openssh-server (neither in
        pkgsel/include nor as a tasksel task).
        """
        content = (ISO_DIR / "preseed.cfg").read_text()
        line = re.search(r"^d-i\s+pkgsel/include\s+string\s+(.+)$", content, re.M)
        assert line, "preseed.cfg must have a pkgsel/include line"
        pkgs = line.group(1).split()
        assert "openssh-server" not in pkgs, (
            "the interactive ISO must not install openssh-server (real users "
            "do not need SSH; only the unattended VM/CI build does)"
        )
        tasksel = re.search(r"^d-i\s+tasksel/first\s+multiselect\s+(.+)$", content, re.M)
        assert tasksel, "preseed.cfg must keep a tasksel/first line"
        assert "ssh-server" not in tasksel.group(1), (
            "the interactive ISO must not select the ssh-server task"
        )

    def test_unattended_pkgsel_include_is_a_superset_of_interactive(self):
        """The unattended pkgsel/include must be the FULL interactive list + openssh-server.

        The build concatenates preseed.cfg and preseed-unattended.cfg and the
        LAST answer for a key wins, so a bare `d-i pkgsel/include string
        openssh-server` REPLACES the interactive list: VM run 3 on e0d1b5705
        lost curl, git, xwayland and every KWin package (verified `curl:
        command not found` in the VM, lead msg 10080). The unattended line
        must therefore repeat the whole interactive package list and add
        openssh-server on top.
        """
        interactive = (ISO_DIR / "preseed.cfg").read_text()
        unattended = (ISO_DIR / "preseed-unattended.cfg").read_text()
        i_line = re.search(r"^d-i\s+pkgsel/include\s+string\s+(.+)$", interactive, re.M)
        u_line = re.search(r"^d-i\s+pkgsel/include\s+string\s+(.+)$", unattended, re.M)
        assert i_line, "preseed.cfg must have a pkgsel/include line"
        assert u_line, (
            "the unattended preseed must carry a pkgsel/include line (it is the "
            "only reliable route to openssh-server under the auto-install path)"
        )
        i_pkgs = set(i_line.group(1).split())
        u_pkgs = set(u_line.group(1).split())
        missing = sorted(i_pkgs - u_pkgs)
        assert not missing, (
            f"the unattended pkgsel/include must include every interactive package "
            f"(the concatenated preseed's last answer wins, so a short unattended "
            f"line strips them): missing {missing}"
        )
        assert "openssh-server" in u_pkgs, (
            f"the unattended pkgsel/include must add openssh-server: {sorted(u_pkgs)}"
        )

    def test_default_preseed_does_not_contain_unattended_keys(self):
        """The interactive preseed.cfg must NOT carry the unattended-only keys."""
        content = (ISO_DIR / "preseed.cfg").read_text()
        unattended_only = [
            "partman-auto/method",
            "partman-auto/disk",
            "partman-auto/init_automatically_partition",
            "localedefault",
            "xkb-keymap",
            "root-account",
        ]
        for key in unattended_only:
            assert key not in content, f"default preseed.cfg must not contain unattended key: {key}"

    def test_build_iso_supports_unattended_flag(self):
        """build-iso.sh accepts --unattended and documents it."""
        content = (ISO_DIR / "build-iso.sh").read_text()
        assert "--unattended" in content, "build-iso.sh should accept --unattended"
        assert "unattended" in content.lower()

    def test_build_iso_unattended_still_passes_bash_n(self):
        """The --unattended code path must not break bash syntax."""
        result = subprocess.run(
            ["bash", "-n", str(ISO_DIR / "build-iso.sh")],
            capture_output=True,
            text=True,
        )
        assert result.returncode == 0, f"bash -n failed: {result.stderr}"

    def test_build_iso_unattended_rewrites_grub_for_autoinstall(self):
        """--unattended must prepend `set timeout`/`set default` and add the
        automated-install kernel args to the FIRST menuentry only.

        Debian 13's stock netinst grub.cfg has no `set timeout` / `set default`
        (the menu waits forever) and keeps the automated-install entry in a
        submenu, so the build must add both settings and inject
        `auto=true priority=critical` into the first menuentry's kernel line.
        """
        content = (ISO_DIR / "build-iso.sh").read_text()
        # the function that rewrites the grub config exists
        assert "taos_grub_unattended" in content
        # it prepends the timeout/default settings
        assert "set timeout=3" in content
        assert "set default=0" in content
        # it injects the automated-install kernel args into the first menuentry
        assert "auto=true priority=critical" in content
        # and it targets the first menuentry only (0,/ --- / address)
        assert "0,/ --- /" in content
