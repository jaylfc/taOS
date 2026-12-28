"""Guard: nothing in the repo may start the vite dev or preview server on a
non-loopback host.

GHSA-p4f5-76q4-ffq7 (vite 8.3.0 to 8.3.6) is only exploitable when the dev
server is reachable from the network. Bumping vite closes the known hole; this
guard makes sure taOS never ships a script, config, unit or image that exposes
the dev or preview server in the first place, so the next dev-server advisory
cannot reach an install either.

The fixtures below are written to a temp dir and must be flagged (RED); the
real tracked tree must come back clean (GREEN).
"""
from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent.parent
SCRIPT = REPO / "scripts" / "vite_dev_server_exposure_guard.py"


def _load():
    spec = importlib.util.spec_from_file_location("vite_dev_server_exposure_guard", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    sys.modules[spec.name] = mod  # dataclasses resolve their module by name
    spec.loader.exec_module(mod)
    return mod


def _pkg(scripts: dict) -> str:
    return json.dumps({"name": "x", "scripts": scripts}, indent=2)


EXPOSED = {
    "a/package.json": _pkg({"dev": "vite --host"}),
    "b/package.json": _pkg({"preview": "vite preview --host 0.0.0.0"}),
    "c/package.json": _pkg({"dev": "vite --host=::"}),
    "d/vite.config.ts": "export default { server: { host: true } }\n",
    "e/vite.config.mjs": "export default { preview: { host: '0.0.0.0' } }\n",
    "f/vite.config.js": 'export default { server: { host: "::" } }\n',
    "g/run.sh": "#!/bin/sh\nnpx vite --host 0.0.0.0 --port 30100\n",
    "h/web.service": "[Service]\nExecStart=/usr/bin/npm run dev -- --host\n",
    "i/Dockerfile": 'FROM node:22\nCMD ["npx", "vite", "preview", "--host", "0.0.0.0"]\n',
}

SAFE = {
    "s1/package.json": _pkg({"dev": "vite", "preview": "vite preview", "lan": "vite --host 127.0.0.1"}),
    "s2/vite.config.ts": (
        "export default { server: { host: '127.0.0.1', proxy: { '/api': 'http://localhost:6969' } } }\n"
    ),
    "s3/run.sh": "#!/bin/sh\nnpx vite --host localhost\n",
    "s4/Dockerfile": "FROM node:22\nRUN npm run build\n",
    # Not vite at all: another tool's --host flag must not be flagged.
    "s5/pair.sh": "#!/bin/sh\nnpm run pair -- 1234 --host pairing-box.local\n",
}


def _write(root: Path, files: dict) -> None:
    for rel, text in files.items():
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)


def test_flags_every_exposed_fixture(tmp_path):
    mod = _load()
    _write(tmp_path, EXPOSED)
    found = {f.path.split("/")[0] for f in mod.scan(tmp_path, list(EXPOSED))}
    assert found == {rel.split("/")[0] for rel in EXPOSED}


def test_safe_fixtures_are_not_flagged(tmp_path):
    mod = _load()
    _write(tmp_path, SAFE)
    assert mod.scan(tmp_path, list(SAFE)) == []


def test_cli_exits_nonzero_on_exposed_fixture(tmp_path):
    _write(tmp_path, {"a/package.json": EXPOSED["a/package.json"]})
    r = subprocess.run(
        [sys.executable, str(SCRIPT), "--root", str(tmp_path), "--all-files"],
        capture_output=True,
        text=True,
    )
    assert r.returncode == 1, r.stdout + r.stderr
    assert "a/package.json" in r.stdout


def test_repo_never_exposes_the_vite_dev_server():
    r = subprocess.run(
        [sys.executable, str(SCRIPT), "--root", str(REPO)],
        capture_output=True,
        text=True,
    )
    assert r.returncode == 0, r.stdout + r.stderr
