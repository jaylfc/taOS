#!/usr/bin/env python3
"""blender-ctl: the render engine of the graphics queue (same contract shape as comfy-ctl).

Python standard library only. It needs ``render_in_blender.py`` beside it, a
Blender folder and bubblewrap, and runs in its own container next to the card:

    python3 blender_ctl.py --blender <folder>/blender --jobs-dir <dir> --token-file <0600 file> \\
        [--bwrap <path>] [--listen-host 127.0.0.1] [--listen-port 30191] [--max-scene-bytes N]

A scene file is somebody else's and is treated as hostile. Blender only ever
runs inside bubblewrap: no network, a read-only system, one writable folder
(the job's own), an empty environment, scripts inside the file switched off.
Without bubblewrap no job is run; there is no way to run one outside it.

Endpoints (every one needs ``Authorization: Bearer <token>``):
  GET    /engine/status            state, holder, job, last_error
  GET    /engine/ready             200 when Blender and bubblewrap are there, else 503 with the reason
  POST   /engine/load   {holder}   200 (nothing stays loaded between jobs)
  POST   /engine/unload {holder}   stops the running job
  PUT    /jobs/<id>/scene          the .blend as the raw body
  POST   /jobs/<id>/start {holder, first, last, skip, width, height, samples, format, stop_after_s}
  GET    /jobs/<id>                state (new, ready, running, done, failed, stopped), finished frames
  POST   /jobs/<id>/stop {holder}
  GET    /jobs/<id>/frames/<n>
  DELETE /jobs/<id>                removes this working copy
A render stops by itself after ``stop_after_s``, whether anybody asks or not.
"""
from __future__ import annotations

import argparse
import concurrent.futures
import glob
import hmac
import json
import os
import re
import shutil
import signal
import stat
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

DEFAULT_CTL_PORT = 30191
MAX_BODY = 1024 * 1024
MAX_SCENE = 2 * 1024 ** 3
MAX_TMP = 512 * 1024 * 1024
STOP_GRACE_S = 5.0
REFUSED = "REFUSED:"
SCRIPT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "render_in_blender.py")
# Linux ties bwrap's --die-with-parent to the THREAD that started it, not the
# process. A request thread ends with its answer and would take the render with
# it, so every render is started by this one thread, which lives as long as the service.
_SPAWNER = concurrent.futures.ThreadPoolExecutor(max_workers=1, thread_name_prefix="render-start")
_ROUTE = re.compile(r"^/jobs/(?P<id>[0-9a-f]{1,32})(?P<rest>/scene|/start|/stop|/frames/[0-9]{1,7})?$")


def read_token(path: str) -> str:
    """The Bearer token; refuses a missing, empty, or group/world-accessible file."""
    if os.stat(path).st_mode & (stat.S_IRWXG | stat.S_IRWXO):
        raise SystemExit(f"blender-ctl: token file {path} must be mode 0600")
    with open(path, encoding="utf-8") as f:
        token = f.read().strip()
    if not token:
        raise SystemExit(f"blender-ctl: token file {path} is empty")
    return token


def sandbox_argv(bwrap: str, blender: str, script: str, job_dir: str, *, device: str | None = None) -> list[str]:
    """The bubblewrap command line up to "--". Only *job_dir* is writable."""
    argv = [bwrap, "--unshare-all", "--die-with-parent", "--new-session", "--clearenv",
            "--setenv", "HOME", "/tmp", "--setenv", "PATH", "/usr/bin:/bin", "--ro-bind", "/usr", "/usr"]
    for top in ("/bin", "/sbin", "/lib", "/lib64"):
        argv += ["--symlink", os.readlink(top), top] if os.path.islink(top) else (["--ro-bind", top, top] if os.path.isdir(top) else [])
    for extra in ("/etc/ld.so.cache", "/etc/fonts", "/etc/alternatives", "/sys"):
        argv += ["--ro-bind-try", extra, extra]
    argv += ["--proc", "/proc", "--dev", "/dev"]
    gpu_vars = ("CUDA_VISIBLE_DEVICES", "HIP_VISIBLE_DEVICES", "ROCR_VISIBLE_DEVICES")
    if device == "cpu":
        for var in gpu_vars:
            argv += ["--setenv", var, ""]
    else:
        if device:
            for var in gpu_vars:
                argv += ["--setenv", var, device]
        nvidia = [p for p in sorted(glob.glob("/dev/nvidia*"))
                  if not (device and device.isdigit() and re.fullmatch(r"/dev/nvidia[0-9]+", p) and p != f"/dev/nvidia{device}")]
        for dev in ["/dev/dri", "/dev/kfd", *nvidia]:
            if os.path.exists(dev):
                argv += ["--dev-bind", dev, dev]
    argv += ["--size", str(MAX_TMP), "--tmpfs", "/tmp", "--ro-bind", os.path.dirname(blender), os.path.dirname(blender),
             "--ro-bind", script, script, "--bind", job_dir, job_dir, "--chdir", job_dir, "--"]
    return argv


class Engine:
    """One render at a time. One lock serialises the operations."""

    def __init__(self, blender: str, bwrap: str | None, jobs_dir: str, max_scene: int):
        self.blender, self.bwrap, self.jobs_dir, self.max_scene = blender, bwrap, jobs_dir, max_scene
        self.lock = threading.RLock()
        self.proc: subprocess.Popen | None = None
        self.job: str | None = None
        self.holder: str | None = None
        self.last_error: str | None = None
        self.results: dict[str, tuple[str, str | None]] = {}  # job -> (state, error) once it has ended
        self.started: dict[str, float] = {}
        self.formats: dict[str, str] = {}
        self.timer: threading.Timer | None = None
        self.stopping = False

    def job_dir(self, job: str) -> str:
        return os.path.join(self.jobs_dir, job)

    def missing(self) -> str | None:
        """Why no job can be run here, or None."""
        if not self.bwrap or not os.path.isfile(self.bwrap) or not os.access(self.bwrap, os.X_OK):
            return "no sandbox: bwrap (bubblewrap) is missing, so no scene is run"
        if not os.path.isfile(self.blender) or not os.access(self.blender, os.X_OK):
            return f"Blender is missing at {self.blender}"
        return None

    def _reap(self) -> None:
        """Turn an ended process into the job's result."""
        if self.proc is None or self.proc.poll() is None:
            return
        rc, job = self.proc.returncode, self.job
        if self.stopping:
            self.results[job] = ("stopped", None)
        elif rc == 0:
            self.results[job] = ("done", None)
        else:
            self.last_error = self._why(job, rc)
            self.results[job] = ("failed", self.last_error)
        if self.timer:
            self.timer.cancel()
        self.proc = self.job = self.holder = self.timer = None

    def _why(self, job: str, rc: int) -> str:
        try:
            with open(self.job_dir(job) + ".log", "rb") as f:
                f.seek(max(0, os.fstat(f.fileno()).st_size - 8192))
                lines = [x.strip() for x in f.read().decode(errors="replace").splitlines() if x.strip()]
        except OSError:
            lines = []
        for line in reversed(lines):
            if line.startswith(REFUSED):
                return f"refused:{line[len(REFUSED):]}"[:400]
        if rc < 0 or rc > 128:
            return f"Blender crashed (signal {-rc if rc < 0 else rc - 128})"
        return f"Blender failed (exit {rc}): {' / '.join(lines[-3:])}"[:400]

    def status(self) -> dict:
        with self.lock:
            self._reap()
            return {"state": "running" if self.proc else "unloaded", "held": self.holder is not None,
                    "holder": self.holder, "job": self.job, "last_error": self.last_error,
                    "pid": self.proc.pid if self.proc else None}

    def put_scene(self, job: str, stream, size: int) -> tuple[int, dict]:
        with self.lock:
            self._reap()
            if self.job == job:
                return 409, {"error": "this job is running"}
        tmp = os.path.join(self.jobs_dir, f".{job}.{threading.get_ident()}.{time.monotonic_ns()}.part")
        path = os.path.join(self.job_dir(job), "scene.blend")
        try:
            os.makedirs(self.jobs_dir, mode=0o700, exist_ok=True)
            fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
            with os.fdopen(fd, "wb") as out:
                while size > 0:
                    block = stream.read(min(size, 1024 * 1024))
                    if not block:
                        raise OSError("the upload stopped early")
                    out.write(block)
                    size -= len(block)
                out.flush()
                os.fsync(out.fileno())
            with self.lock:
                self._reap()
                if self.job == job:
                    os.unlink(tmp)
                    return 409, {"error": "this job is running"}
                os.makedirs(self.job_dir(job), mode=0o700, exist_ok=True)
                if os.path.lexists(path):
                    os.unlink(path)  # never write through a link a job may have left
                os.replace(tmp, path)  # atomic-io-exempt: standalone stdlib-only controller; fsyncs file and dir
                dfd = os.open(self.job_dir(job), os.O_RDONLY)
                try: os.fsync(dfd)
                finally: os.close(dfd)
                self.results.pop(job, None)
            return 200, {"state": "ready"}
        except OSError as exc:
            if os.path.lexists(tmp):
                os.unlink(tmp)
            return 507, {"error": f"the scene could not be kept: {exc}"}

    def start(self, job: str, body: dict) -> tuple[int, dict]:
        with self.lock:
            self._reap()
            why = self.missing()
            if why:
                self.last_error = why
                return 503, {"error": why}
            holder = body.get("holder")
            if self.proc is not None:
                if self.job != job or holder != self.holder:
                    return 409, {"error": "another render is running", "holder": self.holder}
                self._kill()
            try:
                first, last = int(body["first"]), int(body["last"])
                width, height, samples = (int(body[k]) for k in ("width", "height", "samples"))
                skip = {int(n) for n in body.get("skip") or []}
                stop_after = float(body["stop_after_s"])
                fmt = body["format"]
                device = body.get("device")
                if device is not None and not isinstance(device, str):
                    raise ValueError
                if fmt not in ("png", "exr") or not 0 <= first <= last < first + 100_000 or not stop_after > 0:
                    raise ValueError
            except (KeyError, TypeError, ValueError):
                return 400, {"error": "start needs first, last, width, height, samples, format and stop_after_s"}
            job_dir = self.job_dir(job)
            scene, out = os.path.join(job_dir, "scene.blend"), os.path.join(job_dir, "out")
            if os.path.islink(scene) or not os.path.isfile(scene):
                return 409, {"error": "no scene was sent for this job"}
            frames = [n for n in range(first, last + 1) if n not in skip]
            try:
                if os.path.islink(out):
                    os.unlink(out)
                elif os.path.isdir(out):
                    shutil.rmtree(out)
                elif os.path.lexists(out):
                    os.unlink(out)
                os.mkdir(out, 0o700)
                argv = sandbox_argv(self.bwrap, self.blender, SCRIPT, job_dir, device=device) + [
                    self.blender, "--background", "--factory-startup", "--disable-autoexec", "--offline-mode",
                    "--python-exit-code", "1", scene, "--python", SCRIPT, "--", "--job", job_dir,
                    "--width", str(width), "--height", str(height), "--samples", str(samples), "--format", fmt,
                    "--device", "cpu" if device == "cpu" else "gpu"]
                # the frame list goes in on stdin: a long film is more than one argument may hold.
                # It and the log lie beside the job's folder, where the job cannot swap them.
                with open(job_dir + ".frames", "w") as f:
                    f.write(",".join(map(str, frames)))
                with open(job_dir + ".log", "wb") as log, open(job_dir + ".frames", "rb") as wanted:
                    self.proc = _SPAWNER.submit(subprocess.Popen, argv, stdin=wanted, stdout=log,
                                                stderr=log, start_new_session=True).result()
            except OSError as exc:
                self.last_error = f"could not start the render: {exc}"
                return 500, {"error": self.last_error}
            self.job, self.holder, self.last_error, self.stopping = job, holder, None, False
            self.results.pop(job, None)
            self.started[job], self.formats[job] = time.time(), fmt
            self.timer = threading.Timer(stop_after, self._time_up, args=(self.proc,))
            self.timer.daemon = True
            self.timer.start()
            return 200, {"state": "running"}

    def _time_up(self, proc) -> None:
        with self.lock:
            if self.proc is proc:
                self._kill()

    def _kill(self) -> None:
        """End the render: the sandbox dies with its parent, and everything in it with the sandbox."""
        if self.proc is None:
            return
        self.stopping = self.proc.poll() is None
        for sig in (signal.SIGTERM, signal.SIGKILL):
            try:
                os.killpg(self.proc.pid, sig)
            except ProcessLookupError:
                pass
            try:
                self.proc.wait(timeout=STOP_GRACE_S)
                break
            except subprocess.TimeoutExpired:
                continue
        self._reap()

    def stop(self, job: str | None, holder: str | None) -> tuple[int, dict]:
        with self.lock:
            self._reap()
            if self.proc is not None and (job is None or self.job == job):
                if holder and self.holder and holder != self.holder:
                    return 409, {"error": "held by another holder", "holder": self.holder}
                self._kill()
            return 200, self.status()

    def state(self, job: str) -> dict:
        with self.lock:
            self._reap()
            frames, first_s = self._frames(job)
            if self.job == job:
                state, error = "running", None
            elif job in self.results:
                state, error = self.results[job]
            else:
                state, error = ("ready" if os.path.isfile(os.path.join(self.job_dir(job), "scene.blend"))
                                else "new"), None
            return {"state": state, "error": error, "frames": frames, "first_frame_s": first_s}

    def _frames(self, job: str) -> tuple[list[int], float | None]:
        out, fmt = os.path.join(self.job_dir(job), "out"), self.formats.get(job)
        if fmt is None or os.path.islink(out) or not os.path.isdir(out):
            return [], None
        found = []
        with os.scandir(out) as entries:
            for entry in entries:
                m = re.fullmatch(rf"frame_([0-9]{{4,7}})\.{fmt}", entry.name)
                if m and entry.is_file(follow_symlinks=False):
                    found.append((int(m[1]), entry.stat(follow_symlinks=False).st_mtime))
        first = min((t for _, t in found), default=None)
        return sorted(n for n, _ in found), None if first is None else round(max(0.0, first - self.started[job]), 2)

    def open_frame(self, job: str, number: int):
        """The frame as an open file, or None. Links are never followed: the job wrote this folder."""
        fmt = self.formats.get(job)
        if fmt is None:
            return None
        try:
            folder = os.open(os.path.join(self.job_dir(job), "out"), os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
            try:
                fd = os.open(f"frame_{number:04d}.{fmt}", os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK,
                             dir_fd=folder)
            finally:
                os.close(folder)
        except OSError:
            return None
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            os.close(fd)
            return None
        return os.fdopen(fd, "rb")

    def delete(self, job: str) -> tuple[int, dict]:
        with self.lock:
            self._reap()
            if self.job == job:
                self._kill()
            shutil.rmtree(self.job_dir(job), ignore_errors=True)  # does not follow links
            for beside in (".log", ".frames"):
                if os.path.lexists(self.job_dir(job) + beside):
                    os.unlink(self.job_dir(job) + beside)
            for table in (self.results, self.started, self.formats):
                table.pop(job, None)
            return 200, {"state": "new"}


def make_handler(engine: Engine, token: str):
    class Handler(BaseHTTPRequestHandler):
        server_version = "blender-ctl"

        def log_message(self, fmt, *args):
            sys.stderr.write("blender-ctl: %s %s\n" % (self.command, self.path.split("?")[0]))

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

        def _length(self) -> int:
            try:
                return max(0, int(self.headers.get("Content-Length") or 0))
            except ValueError:
                return 0

        def _body(self) -> dict | None:
            n = self._length()
            try:
                body = json.loads(self.rfile.read(n) or b"{}") if n <= MAX_BODY else None
            except ValueError:
                body = None
            if not isinstance(body, dict):
                self._send(400, {"error": "body must be a small JSON object"})
                return None
            return body

        def do_GET(self):  # noqa: N802
            if not self._authed():
                return
            if self.path == "/engine/status":
                return self._send(200, engine.status())
            if self.path == "/engine/ready":
                why = engine.missing()
                return self._send(503 if why else 200, {"ready": not why, "reason": why})
            m = _ROUTE.match(self.path)
            if m and m["rest"] is None:
                return self._send(200, engine.state(m["id"]))
            if m and m["rest"].startswith("/frames/"):
                f = engine.open_frame(m["id"], int(m["rest"].rsplit("/", 1)[1]))
                if f is None:
                    return self._send(404, {"error": "no such frame"})
                with f:
                    self.send_response(200)
                    self.send_header("Content-Type", "application/octet-stream")
                    self.send_header("Content-Length", str(os.fstat(f.fileno()).st_size))
                    self.end_headers()
                    shutil.copyfileobj(f, self.wfile)
                return
            self._send(404, {"error": "not found"})

        def do_PUT(self):  # noqa: N802
            if not self._authed():
                return
            m = _ROUTE.match(self.path)
            if not m or m["rest"] != "/scene":
                return self._send(404, {"error": "not found"})
            size = self._length()
            if size > engine.max_scene:
                self.rfile.read(min(size, MAX_BODY))  # let a small sender finish before the answer
                self.close_connection = True
                return self._send(413, {"error": f"the scene is larger than {engine.max_scene} bytes"})
            self._send(*engine.put_scene(m["id"], self.rfile, size))

        def do_POST(self):  # noqa: N802
            if not self._authed():
                return
            body = self._body()
            if body is None:
                return
            holder = body.get("holder")
            m = _ROUTE.match(self.path)
            if self.path == "/engine/load":
                return self._send(200, engine.status())
            if self.path == "/engine/unload":
                return self._send(*engine.stop(None, holder))
            if m and m["rest"] == "/start":
                return self._send(*engine.start(m["id"], body))
            if m and m["rest"] == "/stop":
                return self._send(*engine.stop(m["id"], holder))
            self._send(404, {"error": "not found"})

        def do_DELETE(self):  # noqa: N802
            if not self._authed():
                return
            m = _ROUTE.match(self.path)
            if not m or m["rest"] is not None:
                return self._send(404, {"error": "not found"})
            self._send(*engine.delete(m["id"]))

    return Handler


def parse_args(argv=None) -> argparse.Namespace:
    env = os.environ.get
    p = argparse.ArgumentParser(description="blender-ctl: sandboxed renders for the GPU broker")
    p.add_argument("--blender", default=env("BLENDER_CTL_BLENDER"), help="the blender program")
    p.add_argument("--jobs-dir", default=env("BLENDER_CTL_JOBS_DIR"), help="working folders of the jobs")
    p.add_argument("--bwrap", default=env("BLENDER_CTL_BWRAP") or shutil.which("bwrap"), help="bubblewrap")
    p.add_argument("--listen-host", default=env("BLENDER_CTL_LISTEN_HOST", "127.0.0.1"))
    p.add_argument("--listen-port", type=int, default=int(env("BLENDER_CTL_LISTEN_PORT", DEFAULT_CTL_PORT)))
    p.add_argument("--token-file", default=env("BLENDER_CTL_TOKEN_FILE"), help="Bearer token, mode 0600")
    p.add_argument("--max-scene-bytes", type=int, default=int(env("BLENDER_CTL_MAX_SCENE_BYTES", MAX_SCENE)))
    a = p.parse_args(argv)
    for name in ("blender", "jobs_dir", "token_file"):
        if not getattr(a, name):
            p.error(f"--{name.replace('_', '-')} is required")
    a.blender, a.jobs_dir = os.path.abspath(a.blender), os.path.abspath(a.jobs_dir)
    shared = os.path.dirname(a.blender) + os.sep  # the job can read all of this
    for private in (os.path.abspath(a.token_file), a.jobs_dir):
        if (private + os.sep).startswith(shared):
            p.error("Blender needs a folder of its own: the token and the jobs must not be inside it")
    return a


def main(argv=None) -> int:
    a = parse_args(argv)
    token = read_token(a.token_file)
    os.makedirs(a.jobs_dir, mode=0o700, exist_ok=True)
    engine = Engine(a.blender, a.bwrap, a.jobs_dir, a.max_scene_bytes)
    srv = ThreadingHTTPServer((a.listen_host, a.listen_port), make_handler(engine, token))
    srv.daemon_threads = True

    def _term(*_):
        threading.Thread(target=srv.shutdown, daemon=True).start()

    signal.signal(signal.SIGTERM, _term)
    print(f"blender-ctl listening on {a.listen_host}:{srv.server_address[1]}", file=sys.stderr, flush=True)
    try:
        srv.serve_forever()
    finally:
        engine.stop(None, None)  # never leave a render (and the card) behind
        srv.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
