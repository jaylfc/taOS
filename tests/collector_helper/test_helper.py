"""The root helper acts only on what the controller signed, and writes only
where a container's own user could."""
from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import stat
import subprocess
import sys
import time
from pathlib import Path

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

HELPER = Path(__file__).resolve().parents[2] / "scripts" / "taos-collector-helper.py"
ORDER = b"taos-collector-order-v1\n"
ANSWER = b"taos-collector-answer-v1\n"
UUID = "11111111-2222-3333-4444-555555555555"
NOW = 1_800_000_000
CONTENT = "taoscol_abc-DEF_123\n" + "a" * 64 + "\n6443\n"

_FAKE_INCUS = '''#!/usr/bin/env python3
import json, os, subprocess, sys
world = json.load(open(os.path.join(os.path.dirname(__file__), "world.json")))
args = sys.argv[1:]
with open(os.path.join(os.path.dirname(__file__), "calls"), "a") as log:
    log.write(json.dumps(args) + "\\n")
def find(name, project):
    box = world.get(project + "/" + name.removeprefix("local:"))
    if box is None:
        sys.exit("Error: not found")
    return box
if args[0] == "config":
    name, key, project = args[2], args[3], args[args.index("--project") + 1]
    print(find(name, project)["uuid"])
elif args[0] == "exec":
    cut = args.index("--")
    box = find(args[1], args[args.index("--project") + 1])
    env = {"PATH": box["bin"] + ":/usr/bin:/bin", "FAKE_HOME": box["home"]}
    sys.exit(subprocess.run(args[cut + 1:], env=env).returncode)
'''


class World:
    def __init__(self, root: Path):
        self.root = root
        self.key = Ed25519PrivateKey.generate()
        self.incus = root / "incus"
        self.incus.write_text(_FAKE_INCUS)
        self.incus.chmod(0o755)
        self.boxes: dict[str, dict] = {}
        self.etc = root / "etc"
        self.etc.mkdir(mode=0o755)
        raw = self.key.public_key().public_bytes(
            serialization.Encoding.Raw, serialization.PublicFormat.Raw)
        (self.etc / "hub.pub").write_text(raw.hex() + "\n")
        (self.etc / "hub.pub").chmod(0o644)
        (self.etc / "worker").write_text("box\n")
        (self.etc / "worker").chmod(0o644)

        spec = importlib.util.spec_from_file_location("collector_helper", HELPER)
        self.helper = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.helper)
        self.helper.KEY_FILE = self.etc / "hub.pub"
        self.helper.WORKER_FILE = self.etc / "worker"
        self.helper.STATE_DIR = root / "state"
        self.helper.INCUS = str(self.incus)
        self.helper.now = lambda: NOW
        self.logged: list[str] = []
        self.helper.log = self.logged.append
        self.add("leads")

    def add(self, name, project="default", uuid=UUID) -> Path:
        home = self.root / "boxes" / project / name / "home"
        fake = self.root / "boxes" / project / name / "bin"
        home.mkdir(parents=True)
        fake.mkdir()
        (fake / "getent").write_text(
            '#!/bin/sh\necho "u:x:1000:1000::$FAKE_HOME:/bin/sh"\n')
        (fake / "getent").chmod(0o755)
        self.boxes[f"{project}/{name}"] = {"uuid": uuid, "home": str(home), "bin": str(fake)}
        self.save()
        return home

    def save(self):
        (self.root / "world.json").write_text(json.dumps(self.boxes))

    def home(self, name="leads", project="default") -> Path:
        return Path(self.boxes[f"{project}/{name}"]["home"])

    def target(self, name="leads") -> Path:
        return self.home(name) / ".config" / "taos" / "collector-credential"

    def calls(self) -> list[list[str]]:
        log = self.root / "calls"
        return [json.loads(line) for line in log.read_text().splitlines()] if log.exists() else []

    def order(self, content=CONTENT, prefix=ORDER, key=None, **over) -> dict:
        order = {
            "purpose": "collector-list", "worker": "box", "pairing": "f" * 16,
            "project": "default", "container": "leads", "uuid": UUID, "uid": 1000, "gid": 1000,
            "content_sha256": hashlib.sha256(content.encode()).hexdigest(),
            "serial": 1, "expires": NOW + 300, "nonce": "n" * 32, **over}
        text = json.dumps(order)
        return {"order": text, "content": content,
                "signature": (key or self.key).sign(prefix + text.encode()).hex()}

    def state_request(self, rid="ac-1", key=None, **over) -> dict:
        body = {"worker": "box", "nonce": "n" * 32, "expires": NOW + 300,
                "server_cert_fingerprint": "a" * 64, "tls_port": 6443,
                "containers": [{"id": "ac-1", "project": "default", "name": "leads",
                                "instance_uuid": "", "uid": 1000, "gid": 1000}], **over}
        text = json.dumps(body)
        return {"id": rid, "answer": {
            "body": text, "signature": (key or self.key).sign(ANSWER + text.encode()).hex()}}


@pytest.fixture
def world(tmp_path):
    return World(tmp_path)


def _refused(world, call, payload):
    with pytest.raises(world.helper.Refused):
        call(payload)


def _wrote_nothing(world):
    assert not world.target().exists()
    assert not [c for c in world.calls() if c[0] == "exec"]


def test_a_signed_order_is_written_as_the_target_user(world):
    assert world.helper.put(world.order()) == {"ok": True, "serial": 1}
    assert world.target().read_text() == CONTENT
    assert stat.S_IMODE(world.target().stat().st_mode) == 0o600
    [run] = [c for c in world.calls() if c[0] == "exec"]
    assert run[run.index("--user") + 1] == "1000" and run[run.index("--group") + 1] == "1000"
    assert run[1] == "local:leads"
    assert not any("taoscol_" in part for c in world.calls() for part in c)
    assert any("leads" in line and UUID in line for line in world.logged)
    assert not any("taoscol_" in line for line in world.logged)


@pytest.mark.parametrize("how", ["other_key", "other_prefix", "changed", "expired", "far_future"])
def test_only_what_the_controller_signed_counts(world, how):
    if how == "other_key":
        request = world.order(key=Ed25519PrivateKey.generate())
    elif how == "other_prefix":
        request = world.order(prefix=ANSWER)
    elif how == "changed":
        request = world.order()
        request["order"] = request["order"].replace('"leads"', '"other"')
    elif how == "expired":
        request = world.order(expires=NOW - 1)
    else:
        request = world.order(expires=NOW + 86400)
    _refused(world, world.helper.put, request)
    _wrote_nothing(world)


def test_the_content_must_be_the_signed_one(world):
    request = world.order()
    request["content"] = CONTENT.replace("abc", "zzz")
    _refused(world, world.helper.put, request)
    _wrote_nothing(world)


@pytest.mark.parametrize("content", [
    "hello\n", CONTENT + "extra\n", CONTENT.rstrip("\n"), CONTENT + "x" * 2000,
])
def test_only_a_credential_file_is_written(world, content):
    _refused(world, world.helper.put, world.order(content=content))
    _wrote_nothing(world)


@pytest.mark.parametrize("field,value", [
    ("container", "-rf"), ("container", "other:leads"), ("container", "a/b"),
    ("container", "a\nb"), ("container", "a" * 64), ("project", "--debug"),
    ("uid", 0), ("gid", 0), ("uid", True), ("uid", "1000"), ("serial", 0),
    ("purpose", "type_into"), ("worker", "another-box"), ("uuid", "../../x"),
])
def test_names_and_numbers_are_validated(world, field, value):
    _refused(world, world.helper.put, world.order(**{field: value}))
    _wrote_nothing(world)


def test_an_order_is_good_once_and_never_after_a_newer_one(world):
    old = world.order(serial=4)
    assert world.helper.put(world.order(serial=5))
    _refused(world, world.helper.put, old)
    _refused(world, world.helper.put, world.order(serial=5))
    assert world.helper.put(world.order(serial=6))


def test_a_remade_container_of_the_same_name_gets_nothing(world):
    world.boxes["default/leads"]["uuid"] = "99999999-2222-3333-4444-555555555555"
    world.save()
    _refused(world, world.helper.put, world.order())
    _wrote_nothing(world)


def test_a_container_swapped_during_the_write_is_reported(world, monkeypatch):
    seen = iter([UUID, "99999999-2222-3333-4444-555555555555"])
    monkeypatch.setattr(world.helper, "instance_uuid", lambda project, name: next(seen))
    _refused(world, world.helper.put, world.order())


def test_a_symlink_at_the_target_is_replaced_not_followed(world, tmp_path):
    victim = tmp_path / "victim"
    victim.write_text("untouched")
    world.target().parent.mkdir(parents=True)
    world.target().symlink_to(victim)
    assert world.helper.put(world.order())
    assert victim.read_text() == "untouched"
    assert not world.target().is_symlink() and world.target().read_text() == CONTENT


def test_a_directory_at_the_target_is_an_error(world):
    world.target().mkdir(parents=True)
    _refused(world, world.helper.put, world.order())
    assert list(world.target().iterdir()) == []


@pytest.mark.parametrize("what", ["key", "worker"])
def test_the_trust_files_must_not_be_writable_by_others(world, what):
    path = world.helper.KEY_FILE if what == "key" else world.helper.WORKER_FILE
    path.chmod(0o666)
    _refused(world, world.helper.put, world.order())
    _wrote_nothing(world)


def test_no_key_means_nothing(world):
    world.helper.KEY_FILE.unlink()
    _refused(world, world.helper.put, world.order())
    _wrote_nothing(world)


def test_state_reports_uuid_and_hash_of_a_listed_container(world):
    assert world.helper.state(world.state_request()) == {"instance_uuid": UUID, "file_sha256": ""}
    world.helper.put(world.order())
    assert world.helper.state(world.state_request())["file_sha256"] == \
        hashlib.sha256(CONTENT.encode()).hexdigest()


def test_state_does_not_read_through_a_symlink(world, tmp_path):
    secret = tmp_path / "secret"
    secret.write_text("x")
    world.target().parent.mkdir(parents=True)
    world.target().symlink_to(secret)
    assert world.helper.state(world.state_request())["file_sha256"] == ""


@pytest.mark.parametrize("request_over", [
    {"rid": "ac-2"}, {"expires": NOW - 1}, {"worker": "another-box"},
    {"key": Ed25519PrivateKey.generate()},
])
def test_state_looks_only_where_the_controller_says(world, request_over):
    _refused(world, world.helper.state, world.state_request(**request_over))
    assert world.calls() == []


@pytest.mark.parametrize("argv", [[], ["put", "x"], ["list"], ["state", "--help"]])
def test_only_the_two_actions_exist(world, argv):
    assert world.helper.main(argv) != 0
    assert world.calls() == []


def test_oversized_input_is_refused(world, monkeypatch, capsys):
    import io
    monkeypatch.setattr("sys.stdin", io.TextIOWrapper(io.BytesIO(b"x" * 100_000)))
    assert world.helper.main(["put"]) != 0
    assert world.calls() == []


def test_the_helper_imports_nothing_from_the_checkout(world):
    text = HELPER.read_text()
    assert text.startswith("#!/usr/bin/python3 -I\n")
    assert "tinyagentos" not in text.split('"""', 2)[2]
    assert "os.environ" not in text


_FLOOD = '''#!/usr/bin/env python3
import os
while True:
    os.write(1, b"x" * 65536)
'''
_HANG = '''#!/bin/sh
echo started
sleep 30
'''


@pytest.mark.parametrize("script,wanted", [(_FLOOD, "too much"), (_HANG, "did not answer")])
def test_what_comes_out_of_a_container_is_limited_while_it_is_read(world, script, wanted):
    world.incus.write_text(script)
    world.helper.TIMEOUT = 2
    started = time.monotonic()
    with pytest.raises(world.helper.Refused, match=wanted):
        world.helper._incus(["exec", "local:leads"])
    assert time.monotonic() - started < 10


def test_the_flood_is_cut_off_long_before_the_time_limit(world):
    world.incus.write_text(_FLOOD)
    world.helper.TIMEOUT = 60
    started = time.monotonic()
    with pytest.raises(world.helper.Refused, match="too much"):
        world.helper._incus(["exec", "local:leads"])
    assert time.monotonic() - started < 10


def test_the_command_starts_in_a_folder_the_user_can_enter(world):
    world.helper.put(world.order())
    [run] = [c for c in world.calls() if c[0] == "exec"]
    assert run[run.index("--cwd") + 1] == "/" and run.index("--cwd") < run.index("--")


def test_the_serial_is_on_disk_before_the_container_is_written(world, monkeypatch):
    synced = []
    real = os.fsync

    def fsync(fd):
        synced.append((os.readlink(f"/proc/self/fd/{fd}"), world.target().exists()))
        real(fd)

    monkeypatch.setattr(os, "fsync", fsync)
    world.helper.put(world.order())
    folder = str(world.helper.STATE_DIR / "serial")
    assert (folder, False) in synced
    assert any(path.startswith(folder + "/") and not written for path, written in synced)


@pytest.mark.parametrize("left", ["", "\x00\x00\x00", "7x"])
def test_a_damaged_serial_record_reopens_nothing_and_recovers(world, left):
    (world.helper.STATE_DIR / "serial").mkdir(parents=True)
    record = world.helper.STATE_DIR / "serial" / UUID
    record.write_text(left)
    old = world.order(serial=NOW)
    _refused(world, world.helper.put, old)
    assert int(record.read_text()) == NOW + world.helper.MAX_LIFETIME
    _refused(world, world.helper.put, old)
    _wrote_nothing(world)
    later = NOW + world.helper.MAX_LIFETIME + 5
    world.helper.now = lambda: later
    assert world.helper.put(world.order(serial=later, expires=later + 300))["ok"]


def _hold_lock(world, seconds):
    """Another process holding the helper's lock for ``seconds``."""
    world.helper.STATE_DIR.mkdir(mode=0o700, exist_ok=True)
    holder = subprocess.Popen(
        [sys.executable, "-c",
         "import fcntl, sys, time\n"
         "lock = open(sys.argv[1], 'w')\n"
         "fcntl.flock(lock, fcntl.LOCK_EX)\n"
         "print('held', flush=True)\n"
         "time.sleep(float(sys.argv[2]))\n",
         str(world.helper.STATE_DIR / f"lock.{UUID}"), str(seconds)],
        stdout=subprocess.PIPE, text=True)
    assert holder.stdout.readline() == "held\n"
    return holder


def test_the_wait_for_the_lock_is_bounded(world, monkeypatch):
    monkeypatch.setattr(world.helper, "LOCK_WAIT", 0.5, raising=False)
    holder = _hold_lock(world, 8)
    try:
        started = time.monotonic()
        _refused(world, world.helper.put, world.order())
        assert time.monotonic() - started < 4
    finally:
        holder.kill()
        holder.wait()
    _wrote_nothing(world)
    assert not (world.helper.STATE_DIR / "serial" / UUID).exists()


def test_an_order_that_expires_during_the_wait_is_not_used(world, monkeypatch):
    world.helper.put(world.order())
    written = [c for c in world.calls() if c[0] == "exec"]
    clock = [NOW]
    world.helper.now = lambda: clock[0]
    real = world.helper.fcntl.flock

    def slow_flock(*args):
        real(*args)
        clock[0] = NOW + 301

    monkeypatch.setattr(world.helper.fcntl, "flock", slow_flock)
    _refused(world, world.helper.put, world.order(serial=2))
    assert (world.helper.STATE_DIR / "serial" / UUID).read_text() == "1"
    assert [c for c in world.calls() if c[0] == "exec"] == written


def test_every_step_of_a_put_ends_before_the_worker_gives_up(world):
    from tinyagentos.worker import collector_provision

    # the signature check, the lock, and three calls of incus
    longest = world.helper.LOCK_WAIT + 4 * world.helper.TIMEOUT
    assert longest < collector_provision._HELPER_TIMEOUT_S
