"""Tiny stdlib JSON client used by the gate (swapped for a fake in tests)."""
from __future__ import annotations

import json
import urllib.error
import urllib.request


def request(method: str, url: str, headers: dict, body: dict | None):
    """Return (status, json_dict). Network errors propagate as OSError."""
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method, headers={
        "Content-Type": "application/json", **headers})
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            return resp.status, json.loads(resp.read() or b"{}")
    except urllib.error.HTTPError as exc:
        try:
            payload = json.loads(exc.read() or b"{}")
        except ValueError:
            payload = {}
        return exc.code, payload
