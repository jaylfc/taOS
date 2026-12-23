#!/usr/bin/python3 -I
"""Supply the containers of this worker with what taOS needs in them, as root.

Installed by ``install-collector-helper.sh`` as a root-owned program that the
worker's user may run through sudo with exactly one of four words. That user is
not trusted: this program acts only on what the controller signed with its hub
key, whose public half only root can change. Input is JSON on stdin, output JSON
on stdout. It uses the standard library and ``openssl`` only.

``state`` looks at a listed container, ``put`` writes a credential file there.
Both work inside it as its own user. ``setup`` installs the program that starts
sessions there and ``address`` tells it where the controller is: these two run as
root INSIDE the container, a fixed text that is given nothing but checked values.
"""
import fcntl
import hashlib
import json
import os
import re
import selectors
import signal
import stat
import subprocess
import sys
import syslog
import tempfile
import time
from pathlib import Path

KEY_FILE = Path("/etc/taos/collector/hub.pub")
WORKER_FILE = Path("/etc/taos/collector/worker")
STATE_DIR = Path("/var/lib/taos-collector-helper")
INCUS = "/usr/bin/incus"
OPENSSL = "/usr/bin/openssl"
PROGRAM = Path("/usr/local/libexec/taos-session-start.pyz")  # installed with this file
VERSION = "2"
ENV = {"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "LANG": "C"}

ORDER_PREFIX = b"taos-collector-order-v1\n"
ANSWER_PREFIX = b"taos-collector-answer-v1\n"
# A prefix for each, so that no order can be used as one of another kind.
SETUP_PREFIX = b"taos-container-setup-v1\n"
ADDRESS_PREFIX = b"taos-container-address-v1\n"
MAX_INPUT = 64 * 1024
MAX_LIFETIME = 600  # an order or list claiming to live longer is not ours
TIMEOUT = 30
SETUP_TIMEOUT = 120  # for all of it, less than the worker waits
MAX_PROGRAM = 1024 * 1024
LOCK_WAIT = 30  # with four steps of TIMEOUT, less than the worker waits for us
MAX_OUTPUT = 4096  # a uuid or a checksum; anything longer is not an answer

_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9-]{0,62}")
_UUID = re.compile(r"[0-9A-Fa-f][0-9A-Fa-f-]{0,63}")
_CONTENT = re.compile(r"taoscol_[A-Za-z0-9_-]{1,200}\n[0-9A-Fa-f:]{64,95}\n[0-9]{1,5}\n")
# Any other purpose: a file of its own name, with up to two lines more.
_PURPOSE = re.compile(r"[a-z][a-z0-9-]{0,30}")
_MORE = re.compile(r"taos[a-z]{3}_[A-Za-z0-9_-]{1,200}\n[0-9A-Fa-f:]{64,95}\n[0-9]{1,5}\n(?:[A-Za-z0-9_.-]{1,64}\n){0,2}")
_ADDRESS = re.compile(r"https://(?:[A-Za-z0-9][A-Za-z0-9.-]{0,252}|\[[0-9A-Fa-f:.]{2,45}\])(?::[0-9]{1,5})?")
_COMMON_KEYS = frozenset({
    "worker", "pairing", "project", "container", "uuid", "uid", "gid", "serial", "expires", "nonce"})
_ORDER_KEYS = _COMMON_KEYS | {"purpose", "content_sha256"}
_SETUP_KEYS = _COMMON_KEYS | {"address"}

# These run inside the container as its own user, so a link planted there reaches
# nothing that user could not reach anyway. $1 is the name of the file.
_HOME = '''set -eu
h=$(getent passwd "$(id -u)" | cut -d: -f6)
case $h in /*) ;; *) exit 3 ;; esac
d=$h/.config/taos
f=$d/$1
'''
_WRITE = _HOME + '''umask 077
mkdir -p -- "$d"
[ ! -d "$f" ] || [ -L "$f" ] || exit 4
t=$(mktemp "$d/.$1.XXXXXX")
trap 'rm -f -- "$t"' EXIT
cat > "$t"
mv -T -f -- "$t" "$f"
'''
_HASH = _HOME + '''if [ -f "$f" ] && [ ! -L "$f" ]; then head -c 4096 -- "$f" | sha256sum; fi
'''
_LOOK = _HASH + '''echo --
sha256sum < /opt/taos/session-start/taos-session-start.pyz || :
echo --
sha256sum < /etc/taos/session-start/controller || :
echo --
head -c 64 /opt/taos/session-start/installed || :
'''

# Runs as root inside the container, with the system's own Python. The first line of
# its input are the values, the rest is the program. Nothing the person there can
# change is run or followed: absolute names, and only folders that are root's. With
# -S no .pth file of a site folder is run, which others than root may write.
_INSIDE = r'''
import hashlib, json, os, pwd, signal, socket, stat, subprocess, sys, time
BASE, ROOT = "", 0
OPENSSL, LOGINCTL, SYSTEMCTL, RUN = "/usr/bin/openssl", "/usr/bin/loginctl", "/usr/bin/systemctl", "/usr/bin/systemd-run"
ENV = {"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "LANG": "C"}
OPT, ETC, UNITS = "/opt/taos/session-start", "/etc/taos/session-start", "/etc/systemd/system"
UNIT = "taos-session-start.service"
DONE = OPT + "/installed"  # the last thing written: the program's checksum

def stop(why):
    print(json.dumps({"missing": why}))
    sys.exit(0)

def ran(*args):
    try:
        return subprocess.run(args, env=ENV, stdin=subprocess.DEVNULL, capture_output=True,
            timeout=min(20, max(1, UNTIL - time.monotonic())))
    except (OSError, subprocess.SubprocessError):
        return None

def folder(path, make):
    """Root's all the way down, no link, writable for nobody else."""
    at = BASE
    for part in path.strip("/").split("/"):
        at += "/" + part
        try:
            info = os.lstat(at)
        except FileNotFoundError:
            if not make:
                continue
            os.mkdir(at, 0o755)
            os.chmod(at, 0o755)
            info = os.lstat(at)
        if not stat.S_ISDIR(info.st_mode) or info.st_uid != ROOT or info.st_mode & 0o022:
            stop("folders")

def write(path, data):
    path = BASE + path
    part = path + ".taos-new"
    try:
        os.unlink(part)
    except FileNotFoundError:
        pass
    fd = os.open(part, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o644)
    with os.fdopen(fd, "wb") as f:
        os.fchmod(fd, 0o644)
        f.write(data)
        f.flush()
        os.fsync(fd)
    os.rename(part, path)

def has_tuiui(home, uid, gid):
    """Only looked at, and as the person."""
    child = os.fork()
    if child == 0:
        signal.alarm(5)  # their folder may never answer
        found = 1
        try:
            if os.geteuid() != uid:
                os.setgroups([])
                os.setgid(gid)
                os.setuid(uid)
            found = 0 if any(os.path.isfile(p) and os.access(p, os.X_OK) for p in (
                home + "/.local/bin/tuiui", BASE + "/usr/local/bin/tuiui", BASE + "/usr/bin/tuiui")) else 1
        finally:
            os._exit(found)
    return os.waitpid(child, 0)[1] == 0

def bus(uid):
    until = min(time.monotonic() + 15, UNTIL)
    while time.monotonic() < until:
        try:
            with socket.socket(socket.AF_UNIX) as s:
                s.settimeout(2)
                s.connect(BASE + "/run/user/%d/bus" % uid)
                return True
        except OSError:
            time.sleep(0.2)
    return False

signal.alarm(55)
UNTIL = time.monotonic() + 40  # steps after it get a second each and fail; the next setup does it all again
os.umask(0o022)
want = json.loads(sys.stdin.buffer.readline())
program = sys.stdin.buffer.read()
address = (want["address"] + "\n").encode()
if want["do"] == "address":
    folder(ETC, False)
    if not os.path.isfile(BASE + ETC + "/place.json"):
        stop("not-set-up")
    write(ETC + "/controller", address)
    print(json.dumps({"ok": True}))
    sys.exit(0)
if hashlib.sha256(program).hexdigest() != want["sha256"]:
    stop("transfer")
uid, gid = want["uid"], want["gid"]
if not os.path.isdir(BASE + "/run/systemd/system") or not all(os.access(p, os.X_OK) for p in (LOGINCTL, SYSTEMCTL, RUN)):
    stop("systemd")
if sys.version_info < (3, 11):
    stop("python3")
got = ran(OPENSSL, "version")
if got is None or not got.stdout.startswith(b"OpenSSL 3."):
    stop("openssl")
try:
    person = pwd.getpwuid(uid)
except KeyError:
    stop("person")
home = person.pw_dir
if person.pw_gid != gid or not home.startswith("/") or home == "/" or not os.path.isdir(home):
    stop("person")
if not has_tuiui(home, uid, gid):
    stop("tuiui")
for path in (OPT, ETC, UNITS):
    folder(path, False)
if (got := ran(LOGINCTL, "enable-linger", str(uid))) is None or got.returncode or not bus(uid):
    stop("user-bus")
for path in (OPT, ETC, UNITS):
    folder(path, True)
# Away before the first write: whatever stops this in between, it is all done again.
if os.path.lexists(BASE + DONE):
    os.unlink(BASE + DONE)
    fd = os.open(BASE + OPT, os.O_RDONLY)
    os.fsync(fd)
    os.close(fd)
write(OPT + "/taos-session-start.pyz", program)
write(ETC + "/hub.pub", (want["hub"] + "\n").encode())
write(ETC + "/place.json", json.dumps({"home": home, "roots": {"home": home}}).encode())
write(ETC + "/controller", address)
write(UNITS + "/" + UNIT, ("""[Unit]
Description=taOS: starts coding sessions ordered from paired devices
After=user@%d.service network-online.target
Wants=network-online.target
StartLimitIntervalSec=0
[Service]
User=%d
Environment=XDG_RUNTIME_DIR=/run/user/%d
ExecStart=/usr/bin/python3 -I /opt/taos/session-start/taos-session-start.pyz
Restart=always
RestartSec=5
KillMode=process
[Install]
WantedBy=multi-user.target
""" % (uid, uid, uid)).encode())
for args in (("daemon-reload",), ("enable", UNIT), ("restart", UNIT)):
    if (got := ran(SYSTEMCTL, *args)) is None or got.returncode:
        stop("service")
time.sleep(1.5)
if (got := ran(SYSTEMCTL, "is-active", UNIT)) is None or got.returncode:
    stop("service")
write(DONE, (want["sha256"] + "\n").encode())
print(json.dumps({"ok": True}))
'''
# What it may answer; the controller knows the same words. Anything else is no answer.
_MISSING = frozenset({"systemd", "python3", "openssl", "person", "tuiui", "folders", "user-bus", "service", "transfer", "not-set-up"})


class Refused(Exception):
    pass


class Failed(Refused):
    """A command in the container ended with ``code``."""

    def __init__(self, text: str, code: int):
        super().__init__(text)
        self.code = code


def now() -> float:
    return time.time()


def log(line: str) -> None:
    syslog.openlog("taos-collector-helper")
    syslog.syslog(line)


def _trusted_parents(path: Path) -> None:
    try:
        for part in (path.parent.parent, path.parent, path):
            info = os.lstat(part)
            if stat.S_ISLNK(info.st_mode) or info.st_uid != os.geteuid() or info.st_mode & 0o022:
                raise Refused(f"{part} is not safely owned")
    except OSError as exc:
        raise Refused(f"cannot read {path}: {exc.strerror}") from None


def _trusted(path: Path) -> str:
    """One line from a file that only its owner (root) can have written."""
    try:
        _trusted_parents(path)
        return path.read_text(encoding="ascii").strip()
    except OSError as exc:
        raise Refused(f"cannot read {path}: {exc.strerror}") from None


def _signed(prefix: bytes, text, signature) -> dict:
    """The JSON object ``text``, if the hub key signed it."""
    if not isinstance(text, str) or not isinstance(signature, str) \
            or not re.fullmatch(r"[0-9a-f]{128}", signature):
        raise Refused("not a signed message")
    key = _trusted(KEY_FILE)
    if not re.fullmatch(r"[0-9a-f]{64}", key):
        raise Refused("the hub key file does not hold a key")
    STATE_DIR.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=STATE_DIR) as tmp:
        files = {
            # an Ed25519 public key in its standard wrapper
            "key": bytes.fromhex("302a300506032b6570032100" + key),
            "msg": prefix + text.encode(),
            "sig": bytes.fromhex(signature)}
        for name, data in files.items():
            Path(tmp, name).write_bytes(data)
        done = subprocess.run(
            [OPENSSL, "pkeyutl", "-verify", "-pubin", "-keyform", "DER", "-rawin",
             "-inkey", f"{tmp}/key", "-in", f"{tmp}/msg", "-sigfile", f"{tmp}/sig"],
            env=ENV, capture_output=True, timeout=TIMEOUT)
    if done.returncode != 0:
        raise Refused("the signature does not match the controller's key")
    try:
        value = json.loads(text)
    except ValueError:
        raise Refused("not JSON") from None
    if not isinstance(value, dict):
        raise Refused("not an object")
    return value


def _match(pattern: re.Pattern, value, what: str) -> str:
    if not isinstance(value, str) or not pattern.fullmatch(value):
        raise Refused(f"bad {what}")
    return value


def _number(value, what: str, limit: int = 2**32 - 1) -> int:
    if type(value) is not int or not 0 < value < limit:
        raise Refused(f"bad {what}")
    return value


def _current(message: dict) -> None:
    """For this worker, and not out of date."""
    if message.get("worker") != _trusted(WORKER_FILE):
        raise Refused("made for another worker")
    expires = message.get("expires")
    if type(expires) is not int or not now() < expires <= now() + MAX_LIFETIME:
        raise Refused("expired, or too long lived")


def _incus(args: list, data: bytes = b"", timeout: float | None = None) -> bytes:
    """Run incus. A container decides what comes out and how fast it reads, so both
    ways are bounded while they are used: this runs as root on the host and must
    not collect or wait without end."""
    deadline = time.monotonic() + (TIMEOUT if timeout is None else timeout)
    try:
        process = subprocess.Popen(
            [INCUS, *args], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL, env={**ENV, "HOME": str(STATE_DIR)},
            start_new_session=True)
    except OSError as exc:
        raise Refused(f"incus did not answer: {type(exc).__name__}") from None
    out, rest = bytearray(), memoryview(data)
    try:
        with selectors.DefaultSelector() as ready:
            os.set_blocking(process.stdin.fileno(), False)
            ready.register(process.stdout, selectors.EVENT_READ)
            if rest:
                ready.register(process.stdin, selectors.EVENT_WRITE)
            else:
                process.stdin.close()
            reading = True
            while reading:
                left = deadline - time.monotonic()
                if left <= 0:
                    raise Refused("incus did not answer in time")
                for key, _ in ready.select(left):
                    if key.fileobj is process.stdout:
                        chunk = os.read(process.stdout.fileno(), MAX_OUTPUT)
                        reading = bool(chunk)
                        out += chunk
                        if len(out) > MAX_OUTPUT:
                            raise Refused(f"incus {args[0]} returned too much")
                        continue
                    try:
                        rest = rest[os.write(process.stdin.fileno(), rest[:65536]):]
                    except BrokenPipeError:
                        rest = rest[:0]
                    if not rest:
                        ready.unregister(process.stdin)
                        process.stdin.close()
        try:
            process.wait(max(deadline - time.monotonic(), 0))
        except subprocess.TimeoutExpired:
            raise Refused("incus did not answer in time") from None
    finally:
        if process.poll() is None:
            try:
                os.killpg(process.pid, signal.SIGKILL)  # the group started here
            except ProcessLookupError:
                pass
            process.wait()
        process.stdout.close()
        process.stdin.close()
    if process.returncode != 0:
        raise Failed(f"incus {args[0]} failed with {process.returncode}", process.returncode)
    return bytes(out)


def instance_uuid(project: str, name: str) -> str:
    out = _incus(["config", "get", f"local:{name}", "volatile.uuid", "--project", project])
    return _match(_UUID, out.decode("ascii", "replace").strip(), "instance uuid")


def _inside(project: str, name: str, uid: int, gid: int, script: str, file: str,
            data: bytes = b"") -> bytes:
    return _incus(
        ["exec", f"local:{name}", "--project", project, "--user", str(uid),
         "--group", str(gid), "--cwd", "/", "-T", "--", "sh", "-c", script, "taos", file], data)


def _sync(folder: Path) -> None:
    fd = os.open(folder, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def _keep(path: Path, serial: int) -> None:
    """Write the serial so that it is still there after a power cut."""
    new = path.with_name(path.name + ".+new")  # no purpose has a plus in it
    with open(new, "w") as file:
        file.write(str(serial))
        file.flush()
        os.fsync(file.fileno())
    os.replace(new, path)
    _sync(path.parent)


def _newer(uuid: str, serial: int, kind: str = "") -> None:
    """Refuse an order not newer than the last one of its kind for this container."""
    folder = STATE_DIR / "serial"
    if not folder.is_dir():
        folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        _sync(STATE_DIR)
    path = folder / (uuid.lower() + kind)
    try:
        last = int(path.read_text())
    except FileNotFoundError:
        last = 0
    except ValueError:
        # What was last used is not known. No order that could still be in
        # date has a serial beyond this, and later ones will.
        _keep(path, int(now()) + MAX_LIFETIME)
        raise Refused("the serial record was damaged; started again, orders are taken in "
                      f"{MAX_LIFETIME} seconds") from None
    except OSError:
        raise Refused("the serial record cannot be read") from None
    if serial <= last:
        raise Refused(f"serial {serial} is not newer than {last}")
    _keep(path, serial)


def _lock(file) -> None:
    """One write at a time in a container, without waiting for ever behind a stuck one."""
    deadline = time.monotonic() + LOCK_WAIT
    while True:
        try:
            fcntl.flock(file, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return
        except BlockingIOError:
            if time.monotonic() >= deadline:
                raise Refused("another write is still going on") from None
            time.sleep(0.1)


def _purpose(value) -> tuple[str, re.Pattern, str]:
    """File name, what may be in it, and the ending of its serial record."""
    if value == "collector-list":
        return "collector-credential", _CONTENT, ""
    # "collector" would be the same file as "collector-list", under other rules
    if value == "collector":
        raise Refused("bad purpose")
    name = _match(_PURPOSE, value, "purpose")
    return f"{name}-credential", _MORE, f".{name}"


def _where(order: dict) -> tuple[str, str, str, int, int, int]:
    return (_match(_NAME, order["project"], "project"), _match(_NAME, order["container"], "container"),
            _match(_UUID, order["uuid"], "uuid"), _number(order["uid"], "uid"),
            _number(order["gid"], "gid"), _number(order["serial"], "serial", 2**63))


def _write_order(order: dict, kind: str, write) -> object:
    """Do ``write`` in the recorded container, if this order is still good there."""
    project, name, uuid, _uid, _gid, serial = _where(order)
    STATE_DIR.mkdir(mode=0o700, parents=True, exist_ok=True)
    # one for each container: a slow one holds up no other
    with open(STATE_DIR / f"lock.{uuid.lower()}", "w") as lock:
        _lock(lock)
        if instance_uuid(project, name) != uuid:
            raise Refused("this is not the recorded container")
        _current(order)  # it may have run out while waiting
        _newer(uuid, serial, kind)
        got = write()
        if instance_uuid(project, name) != uuid:
            raise Refused("the container was replaced during the write")
    return got


def put(request: dict) -> dict:
    order = _signed(ORDER_PREFIX, request.get("order"), request.get("signature"))
    if set(order) != _ORDER_KEYS:
        raise Refused("not an order for a credential")
    _current(order)
    file, pattern, kind = _purpose(order["purpose"])
    project, name, uuid, uid, gid, serial = _where(order)
    content = _match(pattern, request.get("content"), "content")
    if hashlib.sha256(content.encode()).hexdigest() != order["content_sha256"]:
        raise Refused("the content is not the signed one")
    _write_order(order, kind, lambda: _inside(project, name, uid, gid, _WRITE, file, content.encode()))
    log(f"put {file} project={project} container={name} uuid={uuid} uid={uid} serial={serial} ok")
    return {"ok": True, "serial": serial}


def _program() -> bytes:
    _trusted_parents(PROGRAM)
    with open(PROGRAM, "rb") as file:
        data = file.read(MAX_PROGRAM + 1)
    if not data or len(data) > MAX_PROGRAM:
        raise Refused("the program to install is not right")
    return data


def _as_root(request: dict, do: str, prefix: bytes) -> dict:
    """``setup`` and ``address``. What is missing in the container is an answer too."""
    began = time.monotonic()
    order = _signed(prefix, request.get("order"), request.get("signature"))
    if set(order) != _SETUP_KEYS:
        raise Refused(f"not an order for {do}")
    _current(order)
    project, name, uuid, uid, gid, serial = _where(order)
    values = {"do": do, "uid": uid, "gid": gid, "address": _match(_ADDRESS, order["address"], "address")}
    program = b""
    if do == "setup":
        program = _program()
        values |= {"hub": _trusted(KEY_FILE), "sha256": hashlib.sha256(program).hexdigest()}

    def write() -> dict:
        left = SETUP_TIMEOUT - TIMEOUT - (time.monotonic() - began)  # the look afterwards needs some too
        try:
            out = _incus(["exec", f"local:{name}", "--project", project, "--user", "0", "--group", "0",
                          "--cwd", "/", "-T", "--", "/usr/bin/python3", "-I", "-S", "-c", _INSIDE],
                         json.dumps(values).encode() + b"\n" + program, left)
        except Failed as exc:
            if exc.code in (126, 127):
                return {"missing": "python3"}
            raise
        try:
            got = json.loads(out)
        except (ValueError, RecursionError):
            got = None
        if got == {"ok": True}:
            return got
        if isinstance(got, dict) and set(got) == {"missing"} and isinstance(got["missing"], str) \
                and got["missing"] in _MISSING:
            return got
        raise Refused(f"{do} gave no answer that is known")

    got = _write_order(order, f".+{do}", write)
    log(f"{do} project={project} container={name} uuid={uuid} uid={uid} serial={serial} {got.get('missing') or 'ok'}")
    return {**got, "serial": serial}


def setup(request: dict) -> dict:
    return _as_root(request, "setup", SETUP_PREFIX)


def address(request: dict) -> dict:
    return _as_root(request, "address", ADDRESS_PREFIX)


def state(request: dict) -> dict:
    """What is in a listed container now, as its own user sees it: a claim of the
    container, good only for deciding whether something should be written again."""
    answer = request.get("answer")
    if not isinstance(answer, dict):
        raise Refused("no list")
    listed = _signed(ANSWER_PREFIX, answer.get("body"), answer.get("signature"))
    _current(listed)
    purpose = request.get("purpose", "collector-list")
    file, _pattern, kind = _purpose(purpose)
    entries = listed.get("files" if kind else "containers")
    entry = next((c for c in entries if isinstance(c, dict) and c.get("id") == request.get("id")),
                 None) if isinstance(entries, list) else None
    if entry is None or (kind and purpose not in (entry.get("purposes") or ())):
        raise Refused("not a listed container")
    project = _match(_NAME, entry.get("project"), "project")
    name = _match(_NAME, entry.get("name"), "container")
    uid, gid = _number(entry.get("uid"), "uid"), _number(entry.get("gid"), "gid")
    uuid = instance_uuid(project, name)
    out = _inside(project, name, uid, gid, _LOOK if kind else _HASH, file).decode("ascii", "replace")
    found = [part.strip()[:64] for part in out.split("--\n")] if kind else [out[:64]]
    sums = [s if re.fullmatch(r"[0-9a-f]{64}", s) else "" for s in (*found, "", "", "", "")[:4]]
    log(f"state {file} project={project} container={name} uuid={uuid} file={'yes' if sums[0] else 'no'}")
    result = {"instance_uuid": uuid, "file_sha256": sums[0]}
    if kind:
        result["helper_version"] = VERSION
    if purpose == "session-start":
        result |= {"program_sha256": sums[1], "address_sha256": sums[2], "installed_sha256": sums[3],
                   "program_wanted": hashlib.sha256(_program()).hexdigest()}
    return result


def main(argv: list) -> int:
    actions = {"state": state, "put": put, "setup": setup, "address": address}
    if len(argv) != 1 or argv[0] not in actions:
        print("usage: taos-collector-helper state|put|setup|address", file=sys.stderr)
        return 2
    try:
        data = sys.stdin.buffer.read(MAX_INPUT + 1)
        if len(data) > MAX_INPUT:
            raise Refused("input too large")
        try:
            request = json.loads(data)
        except ValueError:
            raise Refused("input is not JSON") from None
        if not isinstance(request, dict):
            raise Refused("input is not an object")
        result = actions[argv[0]](request)
    except Refused as exc:
        log(f"{argv[0]} refused: {exc}")
        print(f"refused: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(result))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
