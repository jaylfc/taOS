"""TAOS_INCUS_ENROLL=1: the installer's one root enrolment step (tsk-qpo2al).

The shell function is extracted from the shipped installer and run for real:
it copies the shipped enrolment file, checks its digest and runs it. ``incus``
is ``tests/fake_incus.py`` on PATH, ``sudo`` passes through and the controller
is a small HTTP server on loopback. Nothing outside the temp dir is touched.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import re
import shutil
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from fake_incus import new_state, writes

REPO_ROOT = Path(__file__).resolve().parents[1]
INSTALL_SCRIPT = REPO_ROOT / "scripts" / "install-worker.sh"
ENROL_FILE = REPO_ROOT / "tinyagentos" / "worker" / "incus_enroll_root.py"
FAKE = REPO_ROOT / "tests" / "fake_incus.py"
KEY = b"\x07" * 32
CONTROLLER_FP = "c0ffee" * 8

pytestmark = pytest.mark.skipif(
    shutil.which("bash") is None, reason="bash required to exercise the installer"
)


def _function(name: str) -> str:
    text = INSTALL_SCRIPT.read_text()
    one_line = re.search(rf"^{name}\(\) \{{.*\}}$", text, re.MULTILINE)
    if one_line:
        return one_line.group(0)
    block = re.search(rf"^{name}\(\) \{{\n.*?^\}}$", text, re.MULTILINE | re.DOTALL)
    assert block, f"{name}() not found in the installer"
    return block.group(0)


def _variable(name: str) -> str:
    match = re.search(rf'^{name}="([^"]*)"$', INSTALL_SCRIPT.read_text(), re.MULTILINE)
    assert match, f"{name} not set in the installer"
    return match.group(1)


class Controller:
    """The signed incus-enroll route, as far as the worker can see it."""

    def __init__(self, state_file: Path):
        self.state_file = state_file
        self.requests: list[dict] = []
        self.has_remote = False
        self.old = False
        self.reject_token = False
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_POST(self):
                body = self.rfile.read(int(self.headers["content-length"]))
                stamp = self.headers["X-TAOS-Timestamp"]
                message = f"{stamp}.POST.{self.path}.{hashlib.sha256(body).hexdigest()}"
                good = hmac.new(KEY, message.encode(), hashlib.sha256).hexdigest()
                if self.headers["X-TAOS-Signature"] != good:
                    return self.reply(401, {"error": "bad signature"})
                payload = json.loads(body)
                outer.requests.append(payload)
                if payload.get("check_only"):
                    if outer.old:
                        return self.reply(422, {"detail": "token required"})
                    return self.reply(200, {"ok": True, "enrolled": outer.has_remote,
                                            "client_fingerprint": CONTROLLER_FP})
                if outer.reject_token:
                    return self.reply(500, {"error": "no: " + payload["token"]})
                outer.redeem(payload["token"])
                return self.reply(200, {"ok": True})

            def reply(self, status, payload):
                data = json.dumps(payload).encode()
                self.send_response(status)
                self.send_header("content-length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def redeem(self, token: str) -> None:
        claim = json.loads(base64.b64decode(token))
        state = json.loads(self.state_file.read_text())
        # As incus does: a certificate already trusted keeps its old rights.
        if not any(t["fingerprint"] == CONTROLLER_FP for t in state["trust"]):
            state["trust"].append({"name": claim["client_name"], "fingerprint": CONTROLLER_FP,
                                   "restricted": claim["restricted"], "projects": claim["projects"]})
        self.state_file.write_text(json.dumps(state))
        self.has_remote = True

    @property
    def tokens(self) -> list[str]:
        return [r["token"] for r in self.requests if r.get("token")]


class Box:
    def __init__(self, tmp: Path):
        self.tmp = tmp
        self.state_file = tmp / "incus.json"
        self.state_file.write_text(json.dumps(new_state()))
        self.controller = Controller(self.state_file)
        self.bindir = tmp / "bin"
        self.bindir.mkdir()
        self._script("sudo", 'exec "$@"')
        self._script("incus", f'exec "{sys.executable}" "{FAKE}" "$@"')
        self.install = tmp / "inst"
        dest = self.install / "tinyagentos" / "worker"
        dest.mkdir(parents=True)
        shutil.copy(ENROL_FILE, dest / ENROL_FILE.name)
        (tmp / "state").mkdir()
        (tmp / "state" / "signing_key").write_bytes(KEY)
        self.ports = tmp / "etc" / "ports.tsv"

    def _script(self, name: str, body: str) -> None:
        path = self.bindir / name
        path.write_text(f"#!/bin/bash\n{body}\n")
        path.chmod(0o755)

    @property
    def state(self) -> dict:
        return json.loads(self.state_file.read_text())

    def patch(self, **over) -> None:
        self.state_file.write_text(json.dumps({**self.state, **over}))

    def run(self, env: str = "TAOS_INCUS_ENROLL=1", before: str = "") -> subprocess.CompletedProcess:
        funcs = "\n".join(_function(n) for n in ("log", "warn", "die", "enrol_incus_in_place"))
        wrapper = self.tmp / "wrapper.sh"
        wrapper.write_text(f"""set -euo pipefail
INSTALL_DIR="{self.install}"
WORKER_STATE_DIR="{self.tmp}/state"
PORTS_TSV="{self.ports}"
CONTROLLER_URL="{self.controller.url}"
WORKER_NAME="box-worker"
BRANCH=dev
ENROL_PYTHON="{sys.executable}"
INCUS_ENROLL_SHA256="{_variable('INCUS_ENROLL_SHA256')}"
{env}
{before}
{funcs}
enrol_incus_in_place
echo STEP_DONE
""")
        return subprocess.run(
            ["bash", str(wrapper)], capture_output=True, text=True, timeout=60,
            env={"PATH": f"{self.bindir}:/usr/bin:/bin", "HOME": str(self.tmp),
                 "TMPDIR": str(self.tmp), "FAKE_INCUS_STATE": str(self.state_file)},
        )


@pytest.fixture
def box(tmp_path):
    made = Box(tmp_path)
    yield made
    made.controller.server.shutdown()


def _taos(state: dict) -> dict:
    return next(p for p in state["projects"] if p["name"] == "taos")


def test_installer_pins_the_shipped_enrolment_file():
    assert _variable("INCUS_ENROLL_SHA256") == hashlib.sha256(ENROL_FILE.read_bytes()).hexdigest()


def test_fresh_join_enrols_with_a_key_limited_to_taos(box):
    proc = box.run()
    assert proc.returncode == 0, proc.stdout + proc.stderr
    state = box.state
    add = next(c for c in state["calls"] if c[:3] == ["config", "trust", "add"])
    assert add[3:] == ["taos-controller-enroll", "--restricted", "--projects", "taos"]
    assert [(t["restricted"], t["projects"]) for t in state["trust"]] == [(True, ["taos"])]
    config = _taos(state)["config"]
    assert config["restricted"] == "true"
    assert config["features.profiles"] == "false"
    assert config["restricted.devices.proxy"] == "block"
    assert config["restricted.devices.disk"] == "managed"
    assert config["restricted.containers.privilege"] == "unprivileged"
    assert config["restricted.networks.access"] == "incusbr0"
    assert state["listener"] == "127.0.0.1:30900"
    assert box.ports.read_text().startswith("30900\ttaos-incus\t")
    token = box.controller.tokens[0]
    assert token not in proc.stdout + proc.stderr
    assert token not in json.dumps(state["calls"])
    assert state["pending"] == []


def test_second_run_changes_nothing(box):
    assert box.run().returncode == 0
    before, posts = box.state, len(box.controller.requests)
    ports = box.ports.read_text()
    proc = box.run()
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert "nothing changed" in proc.stdout
    after = box.state
    assert writes(after["calls"][len(before["calls"]):]) == []
    assert {**after, "calls": []} == {**before, "calls": []}
    assert box.ports.read_text() == ports
    assert [r.get("check_only") for r in box.controller.requests[posts:]] == [True]


@pytest.mark.parametrize("name", ["taos-controller-enroll", "added-by-hand"])
def test_worker_joined_earlier_loses_the_unrestricted_key(box, name):
    """Re-run on a joined worker: same pairing, the open entry is replaced."""
    box.patch(trust=[{"name": name, "fingerprint": CONTROLLER_FP,
                      "restricted": False, "projects": []},
                     {"name": "owner-laptop", "fingerprint": "ab" * 32,
                      "restricted": False, "projects": []}])
    box.controller.has_remote = True
    proc = box.run()
    assert proc.returncode == 0, proc.stdout + proc.stderr
    trust = {t["name"]: t for t in box.state["trust"]}
    assert trust["taos-controller-enroll"]["projects"] == ["taos"]
    assert trust["taos-controller-enroll"]["restricted"] is True
    assert "owner-laptop" in trust  # not the controller's: left alone
    assert (box.tmp / "state" / "signing_key").read_bytes() == KEY


def test_failed_project_creation_sends_nothing(box):
    box.patch(fail={"project create": "permission denied"})
    proc = box.run()
    assert proc.returncode != 0
    assert "cannot create incus project" in proc.stderr
    assert "permission denied" in proc.stderr
    assert box.controller.requests == []
    assert box.state["listener"] == ""
    assert not any(c[:3] == ["config", "trust", "add"] for c in box.state["calls"])


def test_containers_in_default_are_neither_listed_nor_changed(box):
    before = box.state["projects"][0]
    assert box.run().returncode == 0
    state = box.state
    assert state["projects"][0] == before
    for call in state["calls"]:
        assert call[0] in ("project", "profile", "config"), call
        assert "--all-projects" not in call
        assert not (call[:2] == ["project", "set"] and call[2] == "default")


def test_someone_elses_project_is_not_taken_over(box):
    box.patch(projects=box.state["projects"] + [
        {"name": "taos", "config": {}, "used_by": ["/1.0/instances/mine?project=taos"]}])
    proc = box.run()
    assert proc.returncode != 0 and "not created by taOS" in proc.stderr
    assert writes(box.state["calls"]) == []
    assert box.controller.requests == []


@pytest.mark.parametrize("mode,service,expected", [
    ("in-place", "auto", ["service", "enrol"]),
    ("lxc", "auto", ["service"]),
    ("in-place", "skip", []),
])
def test_installer_runs_the_step_after_the_service_is_installed(mode, service, expected):
    """Runs the installer's own final service block with the steps stubbed.
    A fresh join and a re-run take the same block."""
    text = INSTALL_SCRIPT.read_text()
    start = text.index('if [[ "$SERVICE_MODE" == "skip" ]]; then\n')
    block = text[start:text.index('log "install complete"', start)]
    script = (
        "set -euo pipefail\n"
        "log() { :; }; warn() { :; }\n"
        "install_linux_systemd() { echo service; }\n"
        "install_macos_launchd() { echo service; }\n"
        "enrol_incus_in_place() { echo enrol; }\n"
        f"WORKER_MODE={mode}; SERVICE_MODE={service}; os_name=Linux\n"
        "INSTALL_DIR=x; CONTROLLER_URL=x; WORKER_NAME=x\n"
    ) + block
    for _run in ("fresh join", "re-run"):
        proc = subprocess.run(["bash", "-c", script], capture_output=True, text=True, timeout=30)
        assert proc.returncode == 0, proc.stderr
        assert proc.stdout.split() == expected


def test_without_the_switch_nothing_happens(box):
    proc = box.run(env="")
    assert proc.returncode == 0 and "STEP_DONE" in proc.stdout
    assert box.state["calls"] == [] and box.controller.requests == []


def test_host_without_incus_is_left_alone(box):
    proc = box.run(before='command() { [[ "$2" == incus ]] && return 1; builtin command "$@"; }')
    assert proc.returncode == 0, proc.stderr
    assert "incus is not installed" in proc.stdout and "STEP_DONE" in proc.stdout


def test_changed_enrolment_file_is_never_run(box):
    target = box.install / "tinyagentos" / "worker" / ENROL_FILE.name
    target.write_text("open('planted', 'w')\n")
    proc = box.run()
    assert proc.returncode != 0 and "does not match this installer" in proc.stderr
    assert not (box.tmp / "planted").exists()
    assert box.state["calls"] == []


def test_controller_without_restricted_enrolment_gets_no_token(box):
    box.controller.old = True
    proc = box.run()
    assert proc.returncode != 0 and "update taOS" in proc.stderr
    assert not any(c[:3] == ["config", "trust", "add"] for c in box.state["calls"])


def test_rejected_token_is_revoked_and_not_printed(box):
    box.controller.reject_token = True
    proc = box.run()
    assert proc.returncode != 0
    assert box.controller.tokens[0] not in proc.stdout + proc.stderr
    assert box.state["pending"] == []


@pytest.mark.parametrize("revoke_fails", [False, True])
def test_leftover_token_is_revoked_or_the_step_fails(box, revoke_fails):
    assert box.run().returncode == 0
    leftover = base64.b64encode(json.dumps({"client_name": "taos-controller-enroll"}).encode()).decode()
    fail = {"incus config trust revoke-token": "boom", "config trust revoke-token": "boom"}
    box.patch(pending=[leftover], fail=fail if revoke_fails else {})
    proc = box.run()
    if revoke_fails:
        assert proc.returncode != 0 and "cannot revoke" in proc.stderr
    else:
        assert proc.returncode == 0, proc.stderr
        assert box.state["pending"] == []


def test_existing_listener_is_not_replaced(box):
    box.patch(listener="10.9.9.9:30999")
    proc = box.run()
    assert proc.returncode != 0 and "TAOS_INCUS_REPLACE_LISTENER" in proc.stderr
    assert box.state["listener"] == "10.9.9.9:30999"
    assert box.controller.requests == []
