"""What the helper does as root inside a container: the program that starts sessions.
The fixed text that runs there is the real one, below another root folder and with
stand-ins for systemd."""
from __future__ import annotations

import ast
import hashlib
import json
import os
import re
import shutil
import socket
import stat
import tempfile
import time
from pathlib import Path

import pytest

from .test_helper import CONTENT, NOW, ORDER, UUID, _hold_lock, _refused, world  # noqa: F401 (a fixture)

ME, MINE = os.getuid(), os.getgid()
SETUP, ADDRESS = b"taos-container-setup-v1\n", b"taos-container-address-v1\n"
AT = "https://192.0.2.7:6969"
PROGRAM = bytes(range(256)) * 400  # more than a pipe holds
PLACE = "etc/taos/session-start"
START = "taosplc_" + "a" * 43 + "\n" + "a" * 64 + "\n6974\nac-1\nu-1\n"


class Box:
    """One container: its files below ``root``, its commands as scripts that note their use."""

    def __init__(self, world, monkeypatch):  # noqa: F811
        self.world, self.helper = world, world.helper
        self.root = Path(tempfile.mkdtemp(prefix="tb"))  # short: a socket's name may not be long
        self.home, self.tools = self.root / "home/p q\"'", self.root / "tools"
        for d in ("run/systemd/system", "etc/systemd/system", "opt", f"run/user/{ME}", "tools"):
            (self.root / d).mkdir(parents=True)
        (self.home / ".local/bin").mkdir(parents=True)
        self.tool("openssl", "echo 'OpenSSL 3.0.2 x'")
        for name in ("loginctl", "systemctl", "systemd-run"):
            self.tool(name, f'echo "{name} $@" >> {self.root}/ran')
        self.put(self.home / ".local/bin/tuiui", f"#!/bin/sh\ntouch {self.root}/ran-tuiui\n")
        self.bus = socket.socket(socket.AF_UNIX)
        self.bus.bind(str(self.root / f"run/user/{ME}/bus"))
        self.bus.listen(8)
        text = self.helper._INSIDE
        for old, new in (('BASE, ROOT = "", 0', f'BASE, ROOT = {str(self.root)!r}, {ME}'), ('"/usr/bin/openssl"', repr(str(self.tools / "openssl"))),
                         ('"/usr/bin/loginctl"', repr(str(self.tools / "loginctl"))), ('"/usr/bin/systemctl"', repr(str(self.tools / "systemctl"))),
                         ('"/usr/bin/systemd-run"', repr(str(self.tools / "systemd-run"))), ("time.monotonic() + 15", "time.monotonic() + 1"), ("time.monotonic() + 40", "time.monotonic() + 2"),
                         ("time.sleep(1.5)", "pass"), ("pwd.getpwuid(uid)", f"__import__('types').SimpleNamespace(pw_dir={str(self.home)!r}, pw_gid={MINE})")):
            assert text.count(old) == 1, old
            text = text.replace(old, new)
        monkeypatch.setattr(self.helper, "_INSIDE", text)
        self.program = world.root / "lib/x/program"
        self.program.parent.mkdir(parents=True)
        self.program.write_bytes(PROGRAM)
        self.program.chmod(0o644)
        monkeypatch.setattr(self.helper, "PROGRAM", self.program)

    @staticmethod
    def put(path, text):
        path.write_text(text)
        path.chmod(0o755)

    def tool(self, name, line):
        self.put(self.tools / name, f"#!/bin/sh\n{line}\n")

    def ran(self):
        f = self.root / "ran"
        return f.read_text().splitlines() if f.exists() else []

    def order(self, prefix=SETUP, **over):
        order = {"worker": "box", "pairing": "f" * 16, "project": "default", "container": "leads", "uuid": UUID, "uid": ME, "gid": MINE,
                 "serial": 1, "expires": NOW + 300, "nonce": "n" * 32, "address": AT, **over}
        text = json.dumps({k: v for k, v in order.items() if v is not None})
        return {"order": text, "signature": self.world.key.sign(prefix + text.encode()).hex()}

    def files(self):
        return sorted(str(p.relative_to(self.root)) for d in ("opt", "etc") for p in (self.root / d).rglob("*") if not p.is_dir())


@pytest.fixture
def box(world, monkeypatch):  # noqa: F811
    b = Box(world, monkeypatch)
    yield b
    b.bus.close()
    shutil.rmtree(b.root)


def test_everything_is_written_and_started(box):
    assert box.helper.setup(box.order()) == {"ok": True, "serial": 1}
    assert box.files() == [f"etc/systemd/system/{(unit := 'taos-session-start.service')}", f"{PLACE}/controller", f"{PLACE}/hub.pub",
                           f"{PLACE}/place.json", "opt/taos/session-start/installed", "opt/taos/session-start/taos-session-start.pyz"]
    assert (box.root / "opt/taos/session-start/taos-session-start.pyz").read_bytes() == PROGRAM
    assert (box.root / PLACE / "hub.pub").read_text() == (box.world.etc / "hub.pub").read_text()
    assert (box.root / PLACE / "controller").read_text() == AT + "\n"
    assert json.loads((box.root / PLACE / "place.json").read_text()) == {"home": str(box.home), "roots": {"home": str(box.home)}}
    text = (box.root / "etc/systemd/system" / unit).read_text()
    assert f"User={ME}\n" in text and "KillMode=process\n" in text and f"After=user@{ME}.service " in text
    assert "ExecStart=/usr/bin/python3 -I /opt/taos/session-start/taos-session-start.pyz\n" in text and str(box.home) not in text
    assert box.ran() == [f"loginctl enable-linger {ME}", "systemctl daemon-reload", f"systemctl enable {unit}",
                         f"systemctl restart {unit}", f"systemctl is-active {unit}"]
    assert all(stat.S_IMODE((box.root / f).stat().st_mode) == 0o644 for f in box.files())
    assert not (box.root / "ran-tuiui").exists()  # nothing of the person's is run


def test_the_program_reads_what_setup_writes(box):
    from tinyagentos.coding_start.controller import read_address
    from tinyagentos.coding_start.launch import Place
    box.helper.setup(box.order())
    assert read_address(6974, path=box.root / PLACE / "controller", owner=ME) == ("192.0.2.7", 6969)
    assert Place.read(box.root / PLACE / "place.json", owner=ME).home == os.path.realpath(box.home)


@pytest.mark.parametrize("why, change", [
    ("systemd", lambda b: (b.root / "run/systemd/system").rmdir()),
    ("systemd", lambda b: (b.tools / "systemd-run").unlink()),
    ("openssl", lambda b: b.tool("openssl", "echo 'OpenSSL 1.1.1 x'")),
    ("openssl", lambda b: (b.tools / "openssl").unlink()),
    ("tuiui", lambda b: (b.home / ".local/bin/tuiui").unlink()),
    ("tuiui", lambda b: (b.home / ".local/bin/tuiui").chmod(0o644)),
    ("person", lambda b: shutil.rmtree(b.home)),
    ("user-bus", lambda b: b.bus.close()),
    ("user-bus", lambda b: b.tool("loginctl", "exit 1")),
])
def test_what_is_missing_is_named_and_nothing_is_written(box, why, change):
    change(box)
    assert box.helper.setup(box.order()) == {"missing": why, "serial": 1}
    assert box.files() == []


def test_another_group_than_the_recorded_one(box):
    assert box.helper.setup(box.order(gid=MINE + 1))["missing"] == "person"


def test_a_service_that_does_not_come_up_is_said(box):
    box.tool("systemctl", '[ "$1" != is-active ]')
    assert box.helper.setup(box.order())["missing"] == "service"


@pytest.mark.parametrize("tool, why", [("loginctl", "user-bus"), ("systemctl", "service")])
def test_slow_steps_have_an_end_together_and_the_next_setup_repairs_it(box, tool, why):
    """One slow step would fit, all of them would not."""
    before = (box.tools / tool).read_text()
    box.tool(tool, "exec sleep 30")
    began = time.monotonic()
    assert box.helper.setup(box.order())["missing"] == why
    assert time.monotonic() - began < 6
    (box.tools / tool).write_text(before)
    assert box.helper.setup(box.order(serial=2)) == {"ok": True, "serial": 2}
    assert len(box.files()) == 6 and box.ran()[-1].startswith("systemctl is-active")


def look(box, monkeypatch):
    """What the worker's round is told, read from this container."""
    with monkeypatch.context() as m:
        m.setattr(box.helper, "_LOOK", box.helper._LOOK.replace("/opt/taos", f"{box.root}/opt/taos").replace("/etc/taos", f"{box.root}/etc/taos"))
        entry = {"id": "ac-1", "project": "default", "name": "leads", "instance_uuid": UUID, "uid": ME, "gid": MINE, "purposes": ["session-start"]}
        got = box.helper.state({**box.world.state_request(containers=[], files=[entry]), "purpose": "session-start"})
    return got["program_sha256"] == got["program_wanted"], got["installed_sha256"] == got["program_wanted"]


@pytest.mark.parametrize("step", ["daemon-reload", "enable", "restart", "is-active", "killed"])
@pytest.mark.parametrize("there", [False, True])
def test_a_setup_that_was_cut_off_does_not_count(box, monkeypatch, step, there):
    """Also over one that was finished before."""
    if there:
        box.helper.setup(box.order())
        assert look(box, monkeypatch) == (True, True)
    before = (box.tools / "systemctl").read_text()
    with monkeypatch.context() as m:
        if step == "killed":
            first = 'write(OPT + "/taos-session-start.pyz", program)\n'
            assert box.helper._INSIDE.count(first) == 1
            m.setattr(box.helper, "_INSIDE", box.helper._INSIDE.replace(first, first + "os.kill(os.getpid(), 9)\n"))
            with pytest.raises(box.helper.Refused):
                box.helper.setup(box.order(serial=2))
        else:
            box.tool("systemctl", f'[ "$1" != {step} ]')
            assert box.helper.setup(box.order(serial=2))["missing"] == "service"
    assert look(box, monkeypatch) == (True, False)
    (box.tools / "systemctl").write_text(before)
    assert box.helper.setup(box.order(serial=3))["ok"] and look(box, monkeypatch) == (True, True)


def test_no_site_folder_is_read(box, monkeypatch):
    """A .pth file there is run by Python, and others than root may write it."""
    seen, real = [], box.helper._incus
    monkeypatch.setattr(box.helper, "_incus", lambda args, *a: (seen.append(args), real(args, *a))[1])
    box.helper.setup(box.order())
    [args] = [a for a in seen if "/usr/bin/python3" in a]
    assert args[args.index("/usr/bin/python3") + 1:-1] == ["-I", "-S", "-c"]


def test_without_python(box):
    box.world.incus.write_text(box.world.incus.read_text().replace('cut = args.index("--")', 'cut = args.index("--"); sys.exit(127) if "python3" in args[cut + 1] else 0'))
    assert box.helper.setup(box.order())["missing"] == "python3"


@pytest.mark.parametrize("path", ["opt", "opt/taos", "opt/taos/session-start", "etc", "etc/taos", PLACE, "etc/systemd", "etc/systemd/system"])
@pytest.mark.parametrize("how", ["writable", "link", "file"])
def test_every_folder_has_to_be_roots(box, path, how):
    p, away = box.root / path, box.root / "away"
    p.mkdir(parents=True, exist_ok=True)
    if how == "link":
        p.rename(away)
        p.symlink_to(away)
    elif how == "file":
        shutil.rmtree(p)
        p.write_text("")
    else:
        p.chmod(0o777)
    assert box.helper.setup(box.order())["missing"] == "folders"
    assert box.files() in ([], [path])  # at most the link itself
    assert box.ran() == []  # and nothing was changed before it was seen
    assert not away.exists() or not [f for f in away.rglob("*") if f.is_file()]


def test_a_program_that_arrives_cut_off_is_not_written(box):
    real = box.world.incus.read_text()
    box.world.incus.write_text(real.replace("env=env).returncode", "env=env, input=sys.stdin.buffer.read()[:-1]).returncode"))
    assert box.helper.setup(box.order())["missing"] == "transfer" and box.files() == []


def test_a_link_in_place_of_a_file_is_replaced_not_followed(box):
    (box.root / PLACE).mkdir(parents=True, mode=0o755)
    victim = box.root / "victim"
    victim.write_text("v")
    for name in ("controller", "controller.taos-new"):
        (box.root / PLACE / name).symlink_to(victim)
    assert box.helper.setup(box.order())["ok"]
    assert victim.read_text() == "v" and (box.root / PLACE / "controller").read_text() == AT + "\n"


# -- the address -----------------------------------------------------------------------


def test_a_new_address_is_all_that_changes(box):
    assert box.helper.address(box.order(ADDRESS)) == {"missing": "not-set-up", "serial": 1}
    assert box.files() == []
    box.helper.setup(box.order())
    before, ran = {f: (box.root / f).read_bytes() for f in box.files()}, box.ran()
    assert box.helper.address(box.order(ADDRESS, serial=2, address="https://[fd00::1]:7000")) == {"ok": True, "serial": 2}
    after = {f: (box.root / f).read_bytes() for f in box.files()}
    assert {f for f in after if after[f] != before[f]} == {f"{PLACE}/controller"} and box.ran() == ran


@pytest.mark.parametrize("path", ["etc", "etc/taos", PLACE])
@pytest.mark.parametrize("how", ["writable", "link"])
def test_an_address_goes_only_into_folders_of_root(box, path, how):
    box.helper.setup(box.order())
    p, away = box.root / path, box.root / "away"
    if how == "link":
        p.rename(away)
        p.symlink_to(away)
    else:
        p.chmod(0o777)
    assert box.helper.address(box.order(ADDRESS, address="https://192.0.2.9:1"))["missing"] == "folders"
    assert (box.root / PLACE / "controller").read_text() == AT + "\n"


def test_the_address_file_stays_roots_and_readable(box):
    box.helper.setup(box.order())
    f = box.root / PLACE / "controller"
    f.chmod(0o666)
    assert box.helper.address(box.order(ADDRESS))["ok"]
    assert (stat.S_IMODE(f.stat().st_mode), f.stat().st_uid) == (0o644, ME) and f.read_text() == AT + "\n"


@pytest.mark.parametrize("bad", ["http://a", "https://a/x", "https://a@b", "https://a\nb", "https://a\n", "https://", "https://a b", "https://a?x", "https://a#b", "", 7, None])
def test_only_a_plain_address(box, bad):
    for call, prefix in ((box.helper.setup, SETUP), (box.helper.address, ADDRESS)):
        _refused(box.world, call, box.order(prefix, address=bad))
    assert box.world.calls() == []


# -- an order is good for one thing, once, in one container ----------------------------


def test_no_order_can_be_used_as_another(box):
    calls = {SETUP: box.helper.setup, ADDRESS: box.helper.address, ORDER: box.helper.put}
    for prefix, call in calls.items():
        for other in calls:
            if other != prefix:
                _refused(box.world, call, {**box.order(other), "content": CONTENT})
                _refused(box.world, call, box.world.order(prefix=other))
    assert box.world.calls() == []


@pytest.mark.parametrize("over", [
    {"worker": "another"}, {"expires": NOW - 1}, {"expires": NOW + 9999}, {"uuid": "2" * 8}, {"uid": 0}, {"gid": 0}, {"uid": "1"}, {"container": "--x"},
    {"project": "a/b"}, {"serial": 0}, {"serial": None}, {"extra": 1}])
def test_what_the_controller_did_not_mean(box, over):
    _refused(box.world, box.helper.setup, box.order(**over))
    assert not [c for c in box.world.calls() if c[0] == "exec"] and box.files() == []


def test_an_order_is_good_once_and_each_kind_counts_for_itself(box):
    box.helper.setup(box.order(serial=5))
    _refused(box.world, box.helper.setup, box.order(serial=5))
    assert box.helper.address(box.order(ADDRESS, serial=1))["ok"]
    assert box.world.helper.put(box.world.order(serial=1))["ok"]
    assert sorted(p.name for p in (box.helper.STATE_DIR / "serial").iterdir()) == [UUID, f"{UUID}.+address", f"{UUID}.+setup"]


def test_a_container_that_does_not_read_or_says_something_else(box, monkeypatch):
    monkeypatch.setattr(box.helper, "SETUP_TIMEOUT", box.helper.TIMEOUT + 2)
    real = box.world.incus.read_text()
    box.program.write_bytes(b"x" * 1_000_000)
    for n, act in enumerate(("time.sleep(30)", "print('{\"missing\": \"<b>\"}')", "print('[1]')", "print('[' * 3000)", "print('{\"ok\": true, \"x\": 1}')"), 1):
        box.world.incus.write_text(real.replace('    cut = args.index("--")', f"    import time; {act}; sys.exit(0)"))
        began = time.monotonic()
        _refused(box.world, box.helper.setup, box.order(serial=n))
        assert time.monotonic() - began < 10


def test_a_slow_container_holds_up_no_other(box, monkeypatch):
    monkeypatch.setattr(box.helper, "LOCK_WAIT", 0.5)
    other = "2" * 36
    box.world.add("second", uuid=other)
    holder = _hold_lock(box.world, 8)
    try:
        _refused(box.world, box.helper.setup, box.order())
        assert box.helper.put(box.world.order(container="second", uuid=other))["ok"]
    finally:
        holder.kill()
        holder.wait()


@pytest.mark.parametrize("spoil", [lambda p: p.chmod(0o666), lambda p: p.unlink(), lambda p: p.write_bytes(b""), lambda p: p.write_bytes(b"x" * 1_100_000)])
def test_the_program_has_to_be_roots_and_of_a_size(box, spoil):
    spoil(box.program)
    _refused(box.world, box.helper.setup, box.order())
    assert box.world.calls() == []


def test_the_whole_setup_ends_before_the_worker_gives_up(box):
    from tinyagentos.worker import collector_provision
    assert box.helper.SETUP_TIMEOUT < collector_provision._HELPER_TIMEOUT_S
    assert int(re.search(r"signal\.alarm\((\d+)\)", box.helper._INSIDE)[1]) <= box.helper.SETUP_TIMEOUT - 2 * box.helper.TIMEOUT
    ast.parse(box.helper._INSIDE)


# -- credentials for other purposes ----------------------------------------------------


def test_a_credential_of_another_purpose_has_a_file_and_serials_of_its_own(world):  # noqa: F811
    world.helper.put(world.order(serial=9))
    assert world.helper.put(world.order(START, purpose="session-start", serial=1))["ok"]
    folder = world.target().parent
    assert (folder / "session-start-credential").read_text() == START and world.target().read_text() == CONTENT
    assert stat.S_IMODE((folder / "session-start-credential").stat().st_mode) == 0o600
    _refused(world, world.helper.put, world.order(START, purpose="session-start", serial=1))
    assert world.helper.put(world.order(START.replace("ac-1", "x"), purpose="new", serial=1))["ok"]
    assert sorted(p.name for p in (world.helper.STATE_DIR / "serial").iterdir()) == [UUID, f"{UUID}.new", f"{UUID}.session-start"]
    # none is lost while another one is written
    assert world.helper.put(world.order(START, purpose="session-start", serial=2))["ok"]
    _refused(world, world.helper.put, world.order(START, purpose="new", serial=1))


@pytest.mark.parametrize("purpose", ["collector", "a/b", "a.b", "../x", "Abc", "", "a" * 32, "-a", "a\n", "+setup", 1, None, "a b", "$(x)"])
def test_a_purpose_that_is_none(world, purpose):  # noqa: F811
    _refused(world, world.helper.put, world.order(START, purpose=purpose))
    assert world.calls() == []


@pytest.mark.parametrize("content", [START + "x\n", START.replace("ac-1", "a b"), START.replace("u-1", "u" * 65), START[:-1], START.replace("taosplc_", "x"), "taosplc_a\n"])
def test_content_that_is_not_a_credential(world, content):  # noqa: F811
    _refused(world, world.helper.put, world.order(content, purpose="session-start"))


def test_a_container_that_left_the_list_keeps_its_file(box):
    """A missing file would count as refused there, and end sessions."""
    box.helper.put(box.world.order(START, purpose="session-start"))
    file = box.world.target().parent / "session-start-credential"
    for listed in ({"files": []}, {"files": None}, {}):
        _refused(box.world, lambda _, listed=listed: box.helper.state({**box.world.state_request(**listed), "purpose": "session-start"}), None)
    assert file.read_text() == START


def test_state_of_a_place(box):
    entry = {"id": "ac-1", "project": "default", "name": "leads", "instance_uuid": UUID, "uid": ME, "gid": MINE}

    def look(purpose="session-start", **listed):
        listed = {"containers": [], "files": [{**entry, "purposes": ["session-start"]}], **listed}
        return box.helper.state({**box.world.state_request(**listed), "purpose": purpose})

    got = look()
    assert got["file_sha256"] == "" and got["helper_version"] == box.helper.VERSION and got["program_wanted"] == hashlib.sha256(PROGRAM).hexdigest()
    box.helper.put(box.world.order(START, purpose="session-start"))
    assert look()["file_sha256"] == hashlib.sha256(START.encode()).hexdigest()
    for purpose, listed in (("collector-list", {}), ("other", {}), ("session-start", {"files": []}), ("session-start", {"files": [entry]}),
                            ("session-start", {"files": [], "containers": [entry]}), ("session-start", {"files": None})):
        _refused(box.world, lambda _: look(purpose, **listed), None)
