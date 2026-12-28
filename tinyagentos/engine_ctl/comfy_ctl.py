#!/usr/bin/env python3
"""comfy-ctl: engine-control sidecar for a ComfyUI server (same contract shape as strata-ctl).

Python standard library only and a single file, so it runs with ComfyUI's own
venv python inside an app-group container that has no system python:

    <venv>/bin/python comfy_ctl.py --comfy-dir <ComfyUI dir> --token-file <0600 file> \\
        [--python <venv python>] [--comfy-port 30188] [--listen-host 127.0.0.1] [--listen-port 30189]

Why it exists: ComfyUI cannot start while another engine holds the card, and
its /free call leaves the CUDA context (about 390 MiB) behind. Only stopping
the server returns the card, so the broker starts and stops the server here.

Endpoints (every one needs ``Authorization: Bearer <token>``; no token, no answer):
  GET  /engine/status            state, holder, pid, last_error, load_estimate_s
  GET  /engine/ready             200 when ComfyUI answers /system_stats, else 503
  POST /engine/load   {holder, memory_max_mib?}
                                   202, then starts the server (200 if already running).
                                   memory_max_mib (MiB) puts the server in a cgroup with that
                                   memory.max, so the cap is enforced instead of trusted; a cap
                                   it cannot apply refuses the load instead of running uncapped.
  POST /engine/unload {holder, wait_s}
                                 SIGTERM to the server's process group, SIGKILL after wait_s
A different holder than the one that loaded gets 409; leaving holder out is an override.
"""
from __future__ import annotations

import argparse
import hmac
import json
import os
import shlex
import signal
import stat
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

DEFAULT_COMFY_PORT = 30188
DEFAULT_CTL_PORT = 30189
LOAD_ESTIMATE_S = 15
MAX_BODY = 64 * 1024
CGROUP_ROOT = os.environ.get("COMFY_CTL_CGROUP_ROOT", "/sys/fs/cgroup")


def _systemd_run() -> str | None:
    if os.environ.get("COMFY_CTL_DISABLE_SYSTEMD_RUN"):
        return None
    return _which("systemd-run")


def _memory_cap_available() -> bool:
    """True when this process can put a child in a cgroup with a memory.max: a systemd
    scope or a writable cgroup v2 tree. False means a cap must not be silently dropped."""
    if _systemd_run():
        return True
    try:
        if os.path.isfile(f"{CGROUP_ROOT}/cgroup.controllers"):
            with open(f"{CGROUP_ROOT}/cgroup.controllers", encoding="utf-8") as fh:
                if "memory" in fh.read():
                    return os.access(CGROUP_ROOT, os.W_OK)
    except OSError:
        pass
    return False


def _which(name: str) -> str | None:
    for d in os.environ.get("PATH", "").split(os.pathsep):
        p = os.path.join(d, name)
        if os.access(p, os.X_OK):
            return p
    return None


class MemoryCapUnavailable(RuntimeError):
    """The requested memory cap cannot be applied; the caller must refuse, not run uncapped."""


def _cgroup_dir(label: str) -> str:
    """A private cgroup v2 directory under the ctl's own, named after the holder."""
    root = os.path.join(CGROUP_ROOT, "comfy-ctl", label.replace("/", "_"))
    os.makedirs(root, exist_ok=True)
    # enable the memory controller on our subtree if the parent allows it
    for prop in ("cgroup.subtree_control",):
        try:
            with open(os.path.join(CGROUP_ROOT, prop), "a", encoding="utf-8") as fh:
                fh.write("+memory")
        except OSError:
            pass
    return root


def _apply_memory_limit(memory_max_mib: int, argv: list[str], cwd: str | None) -> subprocess.Popen:
    """Start *argv* under a cgroup whose memory.max is *memory_max_mib* MiB.

    Uses a systemd scope when present (so the cap is enforced by the kernel for the
    whole scope) and otherwise a private cgroup v2 directory the server joins before
    exec. Either way the process ends up inside the capped cgroup; if neither can be
    applied it raises MemoryCapUnavailable rather than starting the server uncapped.
    """
    if _systemd_run():
        cmd = ["systemd-run", "--scope", "--user", "-p", f"MemoryMax={memory_max_mib}M",
               "--", *argv]
        try:
            proc = subprocess.Popen(cmd, cwd=cwd, start_new_session=True, stdin=subprocess.DEVNULL)
        except OSError:
            pass  # no user manager: fall through to the plain cgroup
        else:
            _verify_cgroup_cap(proc, memory_max_mib)
            return proc
    root = _cgroup_dir(os.urandom(8).hex())
    # a launcher writes this process into the capped cgroup and then execs argv
    launcher = (f'echo $$ > {root}/cgroup.procs; exec "$@"')
    wrapped = ["/bin/sh", "-c", launcher, "sh", *argv]
    with open(os.path.join(root, "memory.max"), "w", encoding="utf-8") as fh:
        fh.write(str(memory_max_mib * 1024 * 1024))
    try:
        proc = subprocess.Popen(wrapped, cwd=cwd, start_new_session=True, stdin=subprocess.DEVNULL)
    except OSError as exc:
        raise MemoryCapUnavailable(f"could not start the server in a memory-limited cgroup: {exc}") from exc
    _verify_cgroup_cap(proc, memory_max_mib)
    return proc


def _cgroup_of(pid: int) -> str | None:
    try:
        for line in open(f"/proc/{pid}/cgroup", encoding="utf-8"):
            parts = line.strip().split(":", 2)
            if len(parts) == 3 and parts[2]:
                return parts[2]
    except OSError:
        pass
    return None


def _verify_cgroup_cap(proc: subprocess.Popen, memory_max_mib: int) -> None:
    """The server must really be inside a cgroup whose memory.max is the cap; if not, stop it
    and refuse. Without this a fallback that failed to move the process would run the server
    uncapped and only look capped from the outside, which is exactly the silent failure to avoid."""
    expected = memory_max_mib * 1024 * 1024
    deadline = time.monotonic() + 5.0
    while time.monotonic() < deadline:
        if proc.poll() is not None:
            raise MemoryCapUnavailable("the server exited before its memory cap could be applied")
        path = _cgroup_of(proc.pid)
        if path:
            try:
                used = int(open(os.path.join(CGROUP_ROOT, path.lstrip("/"), "memory.max"),
                                encoding="utf-8").read().strip())
            except (OSError, ValueError):
                used = None
            if used == expected:
                return
        time.sleep(0.05)
    try:
        proc.terminate()
    except OSError:
        pass
    raise MemoryCapUnavailable(
        f"could not apply a memory cap of {memory_max_mib} MiB: the server did not start inside "
        f"a cgroup with memory.max={expected}")


def read_token(path: str) -> str:
    """The Bearer token; refuses a missing, empty, or group/world-accessible file."""
    st = os.stat(path)
    if st.st_mode & (stat.S_IRWXG | stat.S_IRWXO):
        raise SystemExit(f"comfy-ctl: token file {path} must be mode 0600")
    token = open(path, encoding="utf-8").read().strip()
    if not token:
        raise SystemExit(f"comfy-ctl: token file {path} is empty")
    return token


class Engine:
    """The ComfyUI server process and its lifecycle. One lock serialises operations."""

    def __init__(self, argv: list[str], cwd: str | None, comfy_host: str, comfy_port: int):
        self.argv, self.cwd = argv, cwd
        self.url = f"http://{comfy_host}:{comfy_port}/system_stats"
        self.lock = threading.Lock()
        self.proc: subprocess.Popen | None = None
        self.state, self.holder, self.last_error = "unloaded", None, None
        self.started_at: float | None = None

    def _alive(self) -> bool:
        if self.proc is None:
            return False
        if self.proc.poll() is None:
            return True
        if self.state in ("loading", "ready"):
            self.state, self.last_error = "failed", f"server exited with code {self.proc.returncode}"
        return False

    def probe(self) -> bool:
        if not self._alive():
            return False
        try:
            with urllib.request.urlopen(self.url, timeout=3) as r:
                ok = r.status == 200
        except (urllib.error.URLError, OSError, ValueError):
            return False
        if ok and self.state == "loading":
            self.state = "ready"
        return ok

    def status(self) -> dict:
        self._alive()
        return {"state": self.state, "held": self.holder is not None, "holder": self.holder,
                "pid": self.proc.pid if self._alive() else None, "last_error": self.last_error,
                "load_estimate_s": LOAD_ESTIMATE_S}

    def load(self, holder: str | None, memory_max_mib: int | None = None) -> tuple[int, dict]:
        if not self.lock.acquire(blocking=False):
            return 409, {"error": "another operation is running"}
        try:
            if self.holder and holder and holder != self.holder:
                return 409, {"error": "held by another holder", "holder": self.holder}
            if self._alive():
                return 200, self.status()
            if memory_max_mib is not None:
                if not isinstance(memory_max_mib, int) or memory_max_mib <= 0:
                    return 400, {"error": "memory_max_mib must be a positive integer MiB"}
                if not _memory_cap_available():
                    # a cap that cannot be applied is an error, never a silent uncapped start
                    self.state, self.last_error = "failed", (f"cannot apply a memory cap of "
                                                             f"{memory_max_mib} MiB: no systemd or "
                                                             f"writable cgroup v2 memory controller")
                    return 500, {"error": self.last_error}
                try:
                    self.proc = _apply_memory_limit(memory_max_mib, self.argv, self.cwd)
                except MemoryCapUnavailable as exc:
                    self.state, self.last_error = "failed", str(exc)
                    return 500, {"error": str(exc)}
            else:
                try:
                    self.proc = subprocess.Popen(self.argv, cwd=self.cwd, start_new_session=True,
                                                 stdin=subprocess.DEVNULL)
                except OSError as exc:
                    self.state, self.last_error = "failed", f"could not start the server: {exc}"
                    return 500, {"error": self.last_error}
            self.state, self.holder, self.last_error = "loading", holder, None
            self.started_at = time.monotonic()
            return 202, {"state": "loading", "load_estimate_s": LOAD_ESTIMATE_S}
        finally:
            self.lock.release()

    def unload(self, holder: str | None, wait_s: float) -> tuple[int, dict]:
        if not self.lock.acquire(blocking=False):
            return 409, {"error": "another operation is running"}
        try:
            if self.holder and holder and holder != self.holder:
                return 409, {"error": "held by another holder", "holder": self.holder}
            t0, killed = time.monotonic(), False
            if self._alive():
                self.state = "unloading"
                killed = self._stop(max(0.0, wait_s))
            self.proc, self.holder, self.state = None, None, "unloaded"
            return 200, {"state": "unloaded", "stop_s": round(time.monotonic() - t0, 2), "killed": killed}
        finally:
            self.lock.release()

    def _stop(self, wait_s: float) -> bool:
        """SIGTERM the process group, SIGKILL after wait_s. True if it had to be killed."""
        pgid = os.getpgid(self.proc.pid)
        os.killpg(pgid, signal.SIGTERM)
        try:
            self.proc.wait(timeout=wait_s)
            killed = False
        except subprocess.TimeoutExpired:
            os.killpg(pgid, signal.SIGKILL)
            self.proc.wait()
            killed = True
        try:  # a child that outlived the leader
            os.killpg(pgid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        return killed


def make_handler(engine: Engine, token: str):
    class Handler(BaseHTTPRequestHandler):
        server_version = "comfy-ctl"

        def log_message(self, fmt, *args):  # never log paths with credentials; keep stderr quiet
            sys.stderr.write("comfy-ctl: %s %s\n" % (self.command, self.path.split("?")[0]))

        def _send(self, status: int, body: dict) -> None:
            data = json.dumps(body).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def _authed(self) -> bool:
            got = self.headers.get("Authorization", "")
            if hmac.compare_digest(got.encode(), f"Bearer {token}".encode()):
                return True
            self._send(401, {"error": "missing or bad token"})
            return False

        def do_GET(self):  # noqa: N802
            if not self._authed():
                return
            if self.path == "/engine/status":
                self._send(200, engine.status())
            elif self.path == "/engine/ready":
                ok = engine.probe()
                self._send(200 if ok else 503, {"ready": ok})
            else:
                self._send(404, {"error": "not found"})

        def do_POST(self):  # noqa: N802
            if not self._authed():
                return
            try:
                n = int(self.headers.get("Content-Length") or 0)
                if not 0 <= n <= MAX_BODY:
                    raise ValueError
                body = json.loads(self.rfile.read(n) or b"{}")
                if not isinstance(body, dict):
                    raise ValueError
            except ValueError:
                return self._send(400, {"error": "body must be a small JSON object"})
            holder = body.get("holder")
            if self.path == "/engine/load":
                memory_max_mib = body.get("memory_max_mib")
                if memory_max_mib is not None:
                    try:
                        memory_max_mib = int(memory_max_mib)
                    except (TypeError, ValueError):
                        return self._send(400, {"error": "memory_max_mib must be an integer MiB"})
                self._send(*engine.load(holder, memory_max_mib))
            elif self.path == "/engine/unload":
                try:
                    wait_s = float(body.get("wait_s", 30))
                except (TypeError, ValueError):
                    return self._send(400, {"error": "wait_s must be a number"})
                self._send(*engine.unload(holder, wait_s))
            else:
                self._send(404, {"error": "not found"})

    return Handler


def build_argv(a: argparse.Namespace) -> list[str]:
    if a.server_cmd:
        return [p.format(host=a.comfy_host, port=a.comfy_port) for p in shlex.split(a.server_cmd)]
    return [a.python, "main.py", "--listen", a.comfy_host, "--port", str(a.comfy_port), *a.extra_arg]


def parse_args(argv=None) -> argparse.Namespace:
    env = os.environ.get
    p = argparse.ArgumentParser(description="comfy-ctl: start/stop a ComfyUI server for the GPU broker")
    p.add_argument("--comfy-dir", default=env("COMFY_CTL_COMFY_DIR"), help="ComfyUI checkout (server cwd)")
    p.add_argument("--python", default=env("COMFY_CTL_PYTHON", sys.executable), help="the venv python")
    p.add_argument("--comfy-host", default=env("COMFY_CTL_COMFY_HOST", "127.0.0.1"))
    p.add_argument("--comfy-port", type=int, default=int(env("COMFY_CTL_COMFY_PORT", DEFAULT_COMFY_PORT)))
    p.add_argument("--listen-host", default=env("COMFY_CTL_LISTEN_HOST", "127.0.0.1"))
    p.add_argument("--listen-port", type=int, default=int(env("COMFY_CTL_LISTEN_PORT", DEFAULT_CTL_PORT)))
    p.add_argument("--token-file", default=env("COMFY_CTL_TOKEN_FILE"), help="Bearer token, mode 0600")
    p.add_argument("--extra-arg", action="append", default=[], help="extra ComfyUI argument (repeatable)")
    p.add_argument("--server-cmd", default=env("COMFY_CTL_SERVER_CMD"),
                   help="replace the ComfyUI command ({host} and {port} are filled in); for tests")
    a = p.parse_args(argv)
    if not a.token_file:
        p.error("--token-file (or COMFY_CTL_TOKEN_FILE) is required")
    if not a.server_cmd and not a.comfy_dir:
        p.error("--comfy-dir (or COMFY_CTL_COMFY_DIR) is required")
    return a


def main(argv=None) -> int:
    a = parse_args(argv)
    token = read_token(a.token_file)
    engine = Engine(build_argv(a), a.comfy_dir, a.comfy_host, a.comfy_port)
    srv = ThreadingHTTPServer((a.listen_host, a.listen_port), make_handler(engine, token))
    srv.daemon_threads = True

    def _term(*_):
        threading.Thread(target=srv.shutdown, daemon=True).start()

    signal.signal(signal.SIGTERM, _term)
    print(f"comfy-ctl listening on {a.listen_host}:{srv.server_address[1]}", file=sys.stderr, flush=True)
    try:
        srv.serve_forever()
    finally:
        engine.unload(None, 10)  # never leave the server (and the card) behind
        srv.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
