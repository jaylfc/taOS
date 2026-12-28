#!/usr/bin/python3 -I
"""Put a coding sessions collector credential into a container, as root.

Installed by ``install-collector-helper.sh`` as a root-owned program that the
worker's user may run through sudo with exactly ``state`` or ``put``. That
user is not trusted: this program acts only on what the controller signed with
its hub key, whose public half only root can change. Input is JSON on stdin,
output JSON on stdout. It uses the standard library and ``openssl`` only.
"""
import fcntl
import hashlib
import json
import os
import re
import select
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
ENV = {"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "LANG": "C"}

ORDER_PREFIX = b"taos-collector-order-v1\n"
ANSWER_PREFIX = b"taos-collector-answer-v1\n"
MAX_INPUT = 64 * 1024
MAX_LIFETIME = 600  # an order or list claiming to live longer is not ours
TIMEOUT = 30
LOCK_WAIT = 30  # with four steps of TIMEOUT, less than the worker waits for us
MAX_OUTPUT = 4096  # a uuid or a checksum; anything longer is not an answer

_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9-]{0,62}")
_UUID = re.compile(r"[0-9A-Fa-f][0-9A-Fa-f-]{0,63}")
_CONTENT = re.compile(r"taoscol_[A-Za-z0-9_-]{1,200}\n[0-9A-Fa-f:]{64,95}\n[0-9]{1,5}\n")
_ORDER_KEYS = frozenset({
    "purpose", "worker", "pairing", "project", "container", "uuid", "uid", "gid",
    "content_sha256", "serial", "expires", "nonce"})

# Both run inside the container as the collector's own user, so a link planted
# there reaches nothing that user could not reach anyway.
_HOME = '''set -eu
h=$(getent passwd "$(id -u)" | cut -d: -f6)
case $h in /*) ;; *) exit 3 ;; esac
d=$h/.config/taos
f=$d/collector-credential
'''
_WRITE = _HOME + '''umask 077
mkdir -p -- "$d"
[ ! -d "$f" ] || [ -L "$f" ] || exit 4
t=$(mktemp "$d/.collector-credential.XXXXXX")
trap 'rm -f -- "$t"' EXIT
cat > "$t"
mv -T -f -- "$t" "$f"
'''
_HASH = _HOME + '''if [ -f "$f" ] && [ ! -L "$f" ]; then head -c 4096 -- "$f" | sha256sum; fi
'''


class Refused(Exception):
    pass


def now() -> float:
    return time.time()


def log(line: str) -> None:
    syslog.openlog("taos-collector-helper")
    syslog.syslog(line)


def _trusted(path: Path) -> str:
    """One line from a file that only its owner (root) can have written."""
    try:
        for part in (path.parent.parent, path.parent, path):
            info = os.lstat(part)
            if stat.S_ISLNK(info.st_mode) or info.st_uid != os.geteuid() or info.st_mode & 0o022:
                raise Refused(f"{part} is not safely owned")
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


def _incus(args: list, data: bytes = b"") -> bytes:
    """Run incus. A container decides what comes out, so it is bounded while it
    is read: this runs as root on the host and must not collect without end."""
    deadline = time.monotonic() + TIMEOUT
    try:
        process = subprocess.Popen(
            [INCUS, *args], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL, env={**ENV, "HOME": str(STATE_DIR)},
            start_new_session=True)
    except OSError as exc:
        raise Refused(f"incus did not answer: {type(exc).__name__}") from None
    out = bytearray()
    try:
        try:
            # at most a credential file, which fits in the pipe
            process.stdin.write(data)
            process.stdin.close()
        except BrokenPipeError:
            pass
        while True:
            left = deadline - time.monotonic()
            if left <= 0 or not select.select([process.stdout], [], [], left)[0]:
                raise Refused("incus did not answer in time")
            chunk = os.read(process.stdout.fileno(), MAX_OUTPUT)
            if not chunk:
                break
            out += chunk
            if len(out) > MAX_OUTPUT:
                raise Refused(f"incus {args[0]} returned too much")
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
    if process.returncode != 0:
        raise Refused(f"incus {args[0]} failed with {process.returncode}")
    return bytes(out)


def instance_uuid(project: str, name: str) -> str:
    out = _incus(["config", "get", f"local:{name}", "volatile.uuid", "--project", project])
    return _match(_UUID, out.decode("ascii", "replace").strip(), "instance uuid")


def _inside(project: str, name: str, uid: int, gid: int, script: str, data: bytes = b"") -> bytes:
    return _incus(
        ["exec", f"local:{name}", "--project", project, "--user", str(uid),
         "--group", str(gid), "--cwd", "/", "-T", "--", "sh", "-c", script], data)


def _sync(folder: Path) -> None:
    fd = os.open(folder, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def _keep(path: Path, serial: int) -> None:
    """Write the serial so that it is still there after a power cut."""
    new = path.with_suffix(".new")
    with open(new, "w") as file:
        file.write(str(serial))
        file.flush()
        os.fsync(file.fileno())
    os.replace(new, path)
    _sync(path.parent)


def _newer(uuid: str, serial: int) -> None:
    """Refuse an order not newer than the last one seen for this container."""
    folder = STATE_DIR / "serial"
    if not folder.is_dir():
        folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        _sync(STATE_DIR)
    path = folder / uuid.lower()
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
    """One ``put`` at a time, without waiting for ever behind a stuck one."""
    deadline = time.monotonic() + LOCK_WAIT
    while True:
        try:
            fcntl.flock(file, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return
        except BlockingIOError:
            if time.monotonic() >= deadline:
                raise Refused("another write is still going on") from None
            time.sleep(0.1)


def put(request: dict) -> dict:
    order = _signed(ORDER_PREFIX, request.get("order"), request.get("signature"))
    if set(order) != _ORDER_KEYS or order["purpose"] != "collector-list":
        raise Refused("not a collector order")
    _current(order)
    project = _match(_NAME, order["project"], "project")
    name = _match(_NAME, order["container"], "container")
    uuid = _match(_UUID, order["uuid"], "uuid")
    uid, gid = _number(order["uid"], "uid"), _number(order["gid"], "gid")
    serial = _number(order["serial"], "serial", 2**63)
    content = _match(_CONTENT, request.get("content"), "content")
    if hashlib.sha256(content.encode()).hexdigest() != order["content_sha256"]:
        raise Refused("the content is not the signed one")
    STATE_DIR.mkdir(mode=0o700, parents=True, exist_ok=True)
    with open(STATE_DIR / "lock", "w") as lock:
        _lock(lock)
        if instance_uuid(project, name) != uuid:
            raise Refused("this is not the recorded container")
        _current(order)  # it may have run out while waiting
        _newer(uuid, serial)
        _inside(project, name, uid, gid, _WRITE, content.encode())
        if instance_uuid(project, name) != uuid:
            raise Refused("the container was replaced during the write")
    log(f"put project={project} container={name} uuid={uuid} uid={uid} serial={serial} ok")
    return {"ok": True, "serial": serial}


def state(request: dict) -> dict:
    answer = request.get("answer")
    if not isinstance(answer, dict):
        raise Refused("no list")
    listed = _signed(ANSWER_PREFIX, answer.get("body"), answer.get("signature"))
    _current(listed)
    entries = listed.get("containers")
    entry = next((c for c in entries if isinstance(c, dict) and c.get("id") == request.get("id")),
                 None) if isinstance(entries, list) else None
    if entry is None:
        raise Refused("not a listed container")
    project = _match(_NAME, entry.get("project"), "project")
    name = _match(_NAME, entry.get("name"), "container")
    uid, gid = _number(entry.get("uid"), "uid"), _number(entry.get("gid"), "gid")
    uuid = instance_uuid(project, name)
    out = _inside(project, name, uid, gid, _HASH).decode("ascii", "replace")[:64]
    found = out if re.fullmatch(r"[0-9a-f]{64}", out) else ""
    log(f"state project={project} container={name} uuid={uuid} file={'yes' if found else 'no'}")
    return {"instance_uuid": uuid, "file_sha256": found}


def main(argv: list) -> int:
    actions = {"state": state, "put": put}
    if len(argv) != 1 or argv[0] not in actions:
        print("usage: taos-collector-helper state|put", file=sys.stderr)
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
