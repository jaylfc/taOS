"""An installer-made worker has only the packages install-worker.sh lists."""
from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
from importlib import metadata
from pathlib import Path

from packaging.requirements import Requirement

REPO = Path(__file__).resolve().parents[2]
_SPEC = importlib.util.spec_from_file_location(
    "venv_deps", REPO / "tests" / "test_install_worker_venv_deps.py")
_DEPS = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(_DEPS)
installer_packages = _DEPS._installer_packages

# Runs in a fresh interpreter in which only the allowed packages can be imported.
_CHILD = '''
import asyncio, json, logging, sys, time
from importlib.abc import MetaPathFinder

blocked = set(json.loads(sys.argv[1]))

class Block(MetaPathFinder):
    def find_spec(self, name, path=None, target=None):
        if name.split(".")[0] in blocked:
            raise ModuleNotFoundError(f"No module named {name!r}", name=name.split(".")[0])

sys.meta_path.insert(0, Block())

import httpx
from tinyagentos.worker import agent, collector_provision as cp, pairing

def controller(request):
    body = json.loads(request.content)
    if request.url.path == cp.LIST_PATH:
        listed = json.dumps({"worker": "box", "nonce": body["nonce"], "expires": time.time() + 60,
                             "server_cert_fingerprint": "a" * 64, "tls_port": 6443,
                             "containers": [{"id": "ac-1", "name": "leads"}]})
        return httpx.Response(200, json={"body": listed, "signature": "s"})
    if request.url.path == cp.GET_PATH:
        return httpx.Response(200, json={"order": "o", "signature": "s", "content": "c"})
    return httpx.Response(200, json={"signing_pubkey": "00" * 32, "signature": "00" * 64})

async def helper(action, payload):
    return {"instance_uuid": "u", "file_sha256": ""}

async def main():
    logging.basicConfig(stream=sys.stdout)
    transport = httpx.MockTransport(controller)
    written = await cp.provision_once("http://c:1", "box", b"k" * 32,
                                      helper=helper, transport=transport)
    async with httpx.AsyncClient(transport=transport) as client:
        pin = await pairing.pin_controller_after_pairing(client, "http://c:1", sys.argv[2])
    print(json.dumps({"written": written, "pin": pin,
                      "cryptography": cp._have_cryptography()}))

asyncio.run(main())
'''


def _name(text: str) -> str:
    return text.lower().replace("_", "-").replace(".", "-")


def _closure(names) -> set[str]:
    """The named distributions and everything they require."""
    seen: set[str] = set()
    queue = [(_name(n), frozenset()) for n in names]
    while queue:
        name, extras = queue.pop()
        if name in seen:
            continue
        seen.add(name)
        try:
            requires = metadata.requires(name) or []
        except metadata.PackageNotFoundError:
            continue
        for text in requires:
            need = Requirement(text)
            if need.marker is None or any(
                    need.marker.evaluate({"extra": e}) for e in extras or {""}):
                queue.append((_name(need.name), frozenset(need.extras)))
    return seen


def _run(tmp_path, packages) -> tuple[dict, str]:
    allowed = _closure(packages)
    blocked = [module for module, owners in metadata.packages_distributions().items()
               if module != "tinyagentos" and not {_name(o) for o in owners} & allowed]
    done = subprocess.run(
        [sys.executable, "-c", _CHILD, json.dumps(blocked), str(tmp_path)],
        cwd=REPO, capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout.splitlines()[-1]), done.stdout + done.stderr


def test_an_installer_made_worker_has_what_the_loop_and_the_pin_need(tmp_path):
    result, _ = _run(tmp_path, installer_packages())
    assert result["written"] == 1 and result["cryptography"] is True


def test_a_worker_without_cryptography_is_supplied_and_says_why_it_has_no_pin(tmp_path):
    result, output = _run(tmp_path, installer_packages() - {"cryptography"})
    assert result == {"written": 1, "pin": None, "cryptography": False}
    assert "WARNING" in output and "not pinned" in output and "cryptography" in output
