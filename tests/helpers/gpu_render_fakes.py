"""A stand-in blender-ctl for the render queue tests, sharing the GPU queue's fake world."""
from __future__ import annotations

import json
import re

import httpx

from helpers.gpu_queue_fakes import COMFY, GPU0, STRATA, World, install

BLENDER = "https://blender.test:30191"
TOKEN = "tok-blender"
_JOB = re.compile(r"^/jobs/(?P<id>[0-9a-f]+)(?P<rest>.*)$")


class RenderWorld(World):
    """``per_poll`` frames appear on each state read; a turn ends after ``per_turn`` frames."""

    def __init__(self, *, per_poll=1, per_turn=None, end=None, error=None, start_status=200, **kw):
        super().__init__(**kw)
        self.per_poll, self.per_turn, self.end, self.error = per_poll, per_turn, end, error
        self.start_status = start_status
        self.scenes: dict[str, bytes] = {}
        self.starts: list[dict] = []
        self.rendering = False
        self.job: dict | None = None
        self.frames: list[int] = []
        self.on_poll = None  # called on every state read, to act in the middle of a render
        self.silent = 0  # this many state reads get no answer at all (-1: every one from now on)
        self.silent_frames = 0  # the same for frame downloads
        self.status_error = 0  # state reads answer this HTTP status
        self.timeouts: dict[str, float] = {}  # the read timeout the controller asked for, by kind of call
        self.frame_bytes: bytes | None = None  # what every frame download answers
        self.stuck = False  # a render that makes no progress until it is stopped

    def used_mb(self) -> int:
        return super().used_mb() + (5000 if self.rendering else 0)

    def blender_handler(self, req: httpx.Request) -> httpx.Response:
        if req.headers.get("authorization") != f"Bearer {TOKEN}":
            return httpx.Response(401, json={"error": "bad token"})
        path = req.url.path
        if path == "/engine/status":
            return httpx.Response(200, json={"state": "running" if self.rendering else "unloaded"})
        m = _JOB.match(path)
        if not m:
            return httpx.Response(404)
        job_id, rest = m["id"], m["rest"]
        if rest == "/scene":
            self.scenes[job_id] = req.read()
            self.note("blender", "scene", job_id)
            return httpx.Response(200, json={})
        if rest == "/start":
            body = json.loads(req.content)
            if self.start_status != 200:
                return httpx.Response(self.start_status, json={"error": self.error or "refused"})
            self.starts.append(body)
            self.note("blender", "start", job_id)
            self.job, self.frames, self.rendering = body, [], True
            return httpx.Response(200, json={})
        if rest == "/stop":
            self.note("blender", "stop", job_id)
            self.rendering = False
            return httpx.Response(200, json={})
        if rest.startswith("/frames/"):
            self.timeouts["frame"] = req.extensions["timeout"]["read"]
            if self.silent_frames:
                self.silent_frames -= 1
                raise httpx.ConnectError("connection reset", request=req)
            n = int(rest.rsplit("/", 1)[1])
            return httpx.Response(200, content=self.frame_bytes or b"frame %d" % n)
        if rest == "" and req.method == "DELETE":
            self.scenes.pop(job_id, None)
            return httpx.Response(200, json={})
        if rest == "":
            self.timeouts["state"] = req.extensions["timeout"]["read"]
            if self.job is not None and self.silent:
                self.silent -= 1
                raise httpx.ConnectError("connection refused", request=req)
            if self.job is not None and self.status_error:
                return httpx.Response(self.status_error, json={"error": "broken"})
            if self.job is None:
                state = "new" if job_id not in self.scenes else "ready"
                return httpx.Response(200, json={"state": state, "frames": []})
            if self.on_poll:
                self.on_poll(self)
            if self.job is None:  # it restarted during this very read
                return httpx.Response(200, json={"state": "ready", "frames": []})
            return httpx.Response(200, json=self._advance())
        return httpx.Response(404)

    def _advance(self) -> dict:
        wanted = [n for n in range(self.job["first"], self.job["last"] + 1) if n not in self.job["skip"]]
        state, error = "running" if self.rendering else "stopped", None
        if self.rendering and not self.stuck:
            limit = self.per_turn or len(wanted)
            upto = min(len(self.frames) + self.per_poll, limit, len(wanted))
            self.frames = wanted[:upto]
            if self.end and len(self.frames) >= 1:
                state, error, self.rendering = self.end, self.error, False
            elif len(self.frames) == len(wanted):
                state, self.rendering = "done", False
                self.note("blender", "done", None)
            elif len(self.frames) == limit:
                state, self.rendering = "stopped", False
        return {"state": state, "frames": self.frames, "error": error, "first_frame_s": 2.0}

    def router(self, req: httpx.Request) -> httpx.Response:
        if req.url.host == "blender.test":
            return self.blender_handler(req)
        return super().router(req)


__all__ = ["BLENDER", "COMFY", "GPU0", "STRATA", "TOKEN", "RenderWorld", "install"]
