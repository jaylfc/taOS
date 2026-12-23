"""The Kilo / Grok Build git guard enforces the identity of the taOS person who
owns the agent (card tsk-fhpski).

The hooks and the system git config are captured from ``install_git_guard`` and
then run for real by git, in throwaway repositories with their own HOME and no
global or host git config.
"""
from __future__ import annotations

import asyncio
import hashlib
import os
import re
import subprocess
from pathlib import Path
from unittest.mock import AsyncMock, patch

import pytest

from tinyagentos.kilo_agent.env_file import KiloCredentialError
from tinyagentos.kilo_agent.git_guard import HOOKS_DIR, install_git_guard

PACKAGE = Path(__file__).resolve().parent.parent / "tinyagentos"
# sha256 of the maintainer's private address, so this file never spells it.
PRIVATE_EMAIL_SHA256 = "501bf0b61ad07431702bcdf82230142c19a76ecd904de7f64e5793bc6f60906c"


class Container:
    """Records what install_git_guard pushes and configures."""

    def __init__(self):
        self.files: dict[str, str] = {}
        self.config: list[list[str]] = []

    async def push(self, _container, src, dest):
        self.files[dest] = Path(src).read_text(encoding="utf-8")
        return 0, ""

    async def run(self, _container, argv, **_kw):
        if argv[:2] == ["git", "config"]:
            self.config.append(list(argv))
        return 0, ""


class Sandbox:
    """A repository whose only git configuration is what the guard installed."""

    def __init__(self, root: Path, container: Container):
        self.root = root
        hooks = root / "hooks"
        hooks.mkdir()
        for dest, text in container.files.items():
            path = hooks / Path(dest).name
            path.write_text(text, encoding="utf-8")
            path.chmod(0o755)
        self.system = root / "gitconfig-system"
        for argv in container.config:
            argv = [str(hooks) if a == HOOKS_DIR else a for a in argv]
            done = subprocess.run(argv, env=self.env(), capture_output=True, text=True)
            assert done.returncode == 0, done.stderr
        self.work = root / "work"
        self.bare = root / "remote.git"
        self.work.mkdir()
        self.git("init", "-q", "-b", "main")
        self.git("init", "-q", "--bare", str(self.bare))
        self.git("remote", "add", "origin", str(self.bare))

    def env(self, extra=None):
        return {"PATH": os.environ["PATH"], "HOME": str(self.root),
                "GIT_CONFIG_SYSTEM": str(self.system),
                "GIT_CONFIG_GLOBAL": "/dev/null", **(extra or {})}

    def git(self, *args, env=None, check=True):
        done = subprocess.run(["git", *args], cwd=self.work, env=self.env(env),
                              capture_output=True, text=True)
        if check:
            assert done.returncode == 0, done.stderr
        return done

    def commit(self, *args, env=None):
        (self.work / "f").write_text(str(len(list(self.work.iterdir()))) + str(args) + str(env))
        self.git("add", "f")
        return self.git("commit", "-qm", "c", *args, env=env, check=False)

    def push(self):
        return self.git("push", "origin", "main", check=False)


def _install(name: str, email: str) -> Container:
    container = Container()
    asyncio.run(install_git_guard("c1", push=container.push, run=container.run,
                                  name=name, email=email))
    return container


OWNERS = [
    ("Alice O'Connor", "Alice O'Connor"),
    ("  Alice O'Connor  ", "Alice O'Connor"),
    ("A$(touch PWN1)", "A$(touch PWN1)"),
    ("x'; touch PWN2; '", "x'; touch PWN2"),
    ("B`touch PWN3`", "B`touch PWN3`"),
    ("-Dash", "-Dash"),
    ("Jo \\ %s *", "Jo \\ %s *"),
    ("Sam Jr.", "Sam Jr"),
    ("Zoë Ångström", "Zoë Ångström"),
]


@pytest.mark.parametrize("given,stored", OWNERS)
def test_owner_commits_and_pushes_with_nothing_run(tmp_path, given, stored):
    box = Sandbox(tmp_path, _install(given, " alice@example.invalid "))
    done = box.commit()
    assert done.returncode == 0, done.stderr
    pushed = box.push()
    assert pushed.returncode == 0, pushed.stderr
    author = box.git("log", "-1", "--format=%an <%ae>|%cn <%ce>").stdout.strip()
    ident = f"{stored} <alice@example.invalid>"
    assert author == f"{ident}|{ident}"
    assert not list(tmp_path.rglob("PWN*"))


@pytest.mark.parametrize("given,_stored", OWNERS)
def test_somebody_else_is_refused_at_commit_and_push(tmp_path, given, _stored):
    box = Sandbox(tmp_path, _install(given, "alice@example.invalid"))
    for var in ("GIT_AUTHOR_NAME", "GIT_AUTHOR_EMAIL",
                "GIT_COMMITTER_NAME", "GIT_COMMITTER_EMAIL"):
        refused = box.commit(env={var: "model@example.invalid"})
        assert refused.returncode != 0 and "commit refused" in refused.stderr, var
    skipped = box.commit("--no-verify", env={"GIT_AUTHOR_NAME": "model"})
    assert skipped.returncode == 0, skipped.stderr
    refused = box.push()
    assert refused.returncode != 0 and "push refused" in refused.stderr
    assert not list(tmp_path.rglob("PWN*"))


@pytest.mark.parametrize("bad", [
    "a\nb", "a\rb", "a\x00b", "a\tb", "a\x1b[0m", "a\u2028b", "a<b", "a>b", "", "  ", "';.",
])
@pytest.mark.parametrize("field", ["name", "email"])
def test_unusable_identity_is_refused_before_anything_is_written(field, bad):
    container = Container()
    values = {"name": "Alice", "email": "alice@example.invalid", field: bad}
    with pytest.raises(KiloCredentialError):
        asyncio.run(install_git_guard("c1", push=container.push, run=container.run, **values))
    assert not container.files and not container.config


@pytest.mark.parametrize("account,expected", [
    (("Alice O'Connor", "alice", "a@example.invalid", "u1"),
     ("Alice O'Connor", "a@example.invalid")),
    (("", "alice", "", "u1"), ("alice", "user-u1@taos.invalid")),
    (("a\nb", "alice", "not an address", "-u_2"), ("alice", "user--u_2@taos.invalid")),
    (("<x>", "", "a<b@example.invalid", "u3"), ("taOS user", "user-u3@taos.invalid")),
    (("", "", "", ""), ("taOS user", "owner@taos.invalid")),
    ((".\u00a0.", "alice", "", "u4"), ("alice", "user-u4@taos.invalid")),
    ((".\u00a0Alice\u00a0.", "alice", "", "u5"), ("Alice", "user-u5@taos.invalid")),
    ((42, "alice", ["a@example.invalid"], "u6"), ("alice", "user-u6@taos.invalid")),
])
def test_account_becomes_an_identity_that_git_accepts(tmp_path, account, expected):
    from tinyagentos.kilo_agent.owner_identity import git_owner

    owner = git_owner(*account)
    assert (owner.name, owner.email) == expected
    box = Sandbox(tmp_path, _install(owner.name, owner.email))
    done = box.commit()
    assert done.returncode == 0, done.stderr


@pytest.mark.parametrize("framework", ["kilo", "grok-build"])
def test_deploy_agent_hands_the_owner_to_the_guard(tmp_path, framework):
    """DeployRequest -> deploy_agent step 4a -> provision -> install_git_guard."""
    from tinyagentos.deployer import DeployRequest, deploy_agent
    from tinyagentos.kilo_agent.owner_identity import GitOwner

    req = DeployRequest(name="a-1", framework=framework, model=None, data_dir=tmp_path,
                        extra_config={"agent_controller_port": 6972},
                        git_owner=GitOwner("Alice", "alice@example.invalid"))
    guard = AsyncMock()
    module = "grok_build_agent" if framework == "grok-build" else "kilo_agent"

    async def fake_exec(_name, cmd, **_kw):
        return (0, "10.0.0.5") if "hostname -I" in " ".join(cmd) else (0, "ok")

    with patch("tinyagentos.deployer.create_container", new_callable=AsyncMock,
               return_value={"success": True, "name": "taos-agent-a-1"}), \
         patch("tinyagentos.deployer.exec_in_container", side_effect=fake_exec), \
         patch("tinyagentos.deployer.push_file", new_callable=AsyncMock, return_value=(0, "")), \
         patch("tinyagentos.deployer.add_proxy_device", new_callable=AsyncMock,
               return_value={"success": True, "output": ""}), \
         patch(f"tinyagentos.{module}.provision.install_git_guard", guard):
        result = asyncio.run(deploy_agent(req))
    assert result["success"] is True, result
    assert guard.await_args.kwargs["name"] == "Alice"
    assert guard.await_args.kwargs["email"] == "alice@example.invalid"


def _capturing_deploy(seen: list):
    async def fake(req):
        seen.append(req)
        return {"success": False, "error": "captured"}

    return fake


async def _until(seen: list):
    for _ in range(500):
        if seen:
            return seen[0]
        await asyncio.sleep(0.01)
    raise AssertionError("deploy_agent was never called")


def _name_the_admin(app) -> dict:
    record = app.state.auth.find_user("admin")
    assert record, "the client fixture is expected to create the admin account"
    app.state.auth.update_profile("admin", "Alice O'Connor", "alice@example.invalid")
    return record


@pytest.mark.asyncio
async def test_deploy_route_passes_the_registered_owner(client, app):
    _name_the_admin(app)
    if app.state.agent_registry._db is None:
        await app.state.agent_registry.init()
    seen: list = []
    with patch("tinyagentos.deployer.deploy_agent", _capturing_deploy(seen)):
        resp = await client.post("/api/agents/deploy", json={
            "name": "Owned Agent", "framework": "none", "memory_mode": "framework"})
        assert resp.status_code == 200, resp.text
        req = await _until(seen)
    assert (req.git_owner.name, req.git_owner.email) == (
        "Alice O'Connor", "alice@example.invalid")


@pytest.mark.asyncio
async def test_import_route_passes_the_importing_person(client, app):
    import io
    import tarfile

    _name_the_admin(app)
    bundle = io.BytesIO()
    with tarfile.open(fileobj=bundle, mode="w:gz") as tar:
        info = tarfile.TarInfo("SOUL.md")
        info.size = 1
        tar.addfile(info, io.BytesIO(b"x"))
    seen: list = []
    with patch("tinyagentos.deployer.deploy_agent", _capturing_deploy(seen)):
        resp = await client.post(
            "/api/agents/import",
            data={"name": "Imported Owned", "framework": "hermes"},
            files={"bundle": ("p.tar.gz", bundle.getvalue(), "application/gzip")},
        )
        assert resp.status_code == 202, resp.text
        req = await _until(seen)
    assert (req.git_owner.name, req.git_owner.email) == (
        "Alice O'Connor", "alice@example.invalid")


@pytest.mark.asyncio
async def test_convert_to_lxc_passes_the_owner_of_each_agent(tmp_path):
    """The redeploy uses the registry's owner, never whoever runs the command."""
    from tinyagentos.agent_registry_store import AgentRegistryStore
    from tinyagentos.auth import AuthManager
    from tinyagentos.cluster.convert_to_lxc import redeploy_agents

    auth = AuthManager(tmp_path)
    auth.setup_user("admin", "The Operator", "operator@example.invalid", "password123")
    code = auth.add_user_invite("bea", "admin")
    bea = auth.complete_invite("bea", code, "Bea Owner", "", "password123")
    registry = AgentRegistryStore(tmp_path / "agent_registry.db")
    await registry.init()
    record = await registry.register(framework="kilo", display_name="Beas", user_id=bea["id"])
    await registry.close()

    seen: list = []
    with patch("tinyagentos.deployer.deploy_agent", _capturing_deploy(seen)):
        await redeploy_agents([
            {"name": "beas", "framework": "kilo", "model": None, "data_dir": tmp_path,
             "registry_canonical_id": record["canonical_id"]},
            {"name": "orphan", "framework": "kilo", "model": None, "data_dir": tmp_path},
        ])
    assert [(r.git_owner.name, r.git_owner.email) for r in seen] == [
        ("Bea Owner", f"user-{bea['id']}@taos.invalid"),
        ("taOS user", "owner@taos.invalid"),
    ]


def test_convert_command_reads_owners_from_the_controller_data_dir(monkeypatch, tmp_path):
    """Through ``_convert_to_lxc``: the CLI's own data dir holds the stores,
    whatever the agent's row says. A revoked identity has no owner."""
    import sqlite3
    import types

    from tinyagentos.agent_registry_store import AgentRegistryStore
    from tinyagentos.auth import AuthManager
    from tinyagentos.cli import worker

    auth = AuthManager(tmp_path)
    auth.setup_user("admin", "Alice Owner", "alice@example.invalid", "password123")
    admin = auth.find_user("admin")["id"]

    async def register():
        registry = AgentRegistryStore(tmp_path / "agent_registry.db")
        await registry.init()
        ids = [(await registry.register(framework="kilo", display_name=n, user_id=admin))
               ["canonical_id"] for n in ("live", "gone")]
        await registry.close()
        return ids

    live, gone = asyncio.run(register())
    db = sqlite3.connect(tmp_path / "agent_registry.db")
    with db:
        db.execute("UPDATE agent_registry SET status = 'revoked' WHERE canonical_id = ?", (gone,))
    db.close()

    async def port():
        return 7838

    async def nothing(_agents):
        return None

    monkeypatch.chdir(tmp_path)
    (tmp_path / "scripts").mkdir()
    (tmp_path / "scripts" / "install-worker.sh").write_text("")
    monkeypatch.setattr(worker, "_get_verified_gateway_port", port)
    monkeypatch.setattr(worker, "_get_agent_controller_port", port)
    monkeypatch.setattr(worker, "resolve_data_dir", lambda: tmp_path)
    monkeypatch.setattr(worker, "load_config",
                        lambda _p: types.SimpleNamespace(server={}))
    monkeypatch.setattr(worker, "list_flat_mode_agents", lambda: [])
    monkeypatch.setattr(worker, "drain_and_delete_agents", nothing)
    monkeypatch.setattr(worker.subprocess, "run",
                        lambda *a, **k: types.SimpleNamespace(returncode=0))
    monkeypatch.setattr(worker, "_load_agents_json", lambda _p: [
        {"name": n, "framework": "kilo", "model": None, "data_dir": tmp_path / "elsewhere",
         "registry_canonical_id": i} for n, i in (("live", live), ("gone", gone))])
    seen: list = []
    with patch("tinyagentos.deployer.deploy_agent", _capturing_deploy(seen)):
        asyncio.run(worker._convert_to_lxc(
            types.SimpleNamespace(controller_url="http://controller.invalid", yes=True)))
    assert [(r.git_owner.name, r.git_owner.email) for r in seen] == [
        ("Alice Owner", "alice@example.invalid"),
        ("taOS user", "owner@taos.invalid"),
    ]


def test_private_address_is_nowhere_in_the_package():
    found = []
    for path in PACKAGE.rglob("*"):
        if not path.is_file() or "__pycache__" in path.parts:
            continue
        text = path.read_text(encoding="utf-8", errors="ignore")
        for address in re.findall(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+\.[A-Za-z]{2,}", text):
            if hashlib.sha256(address.lower().encode()).hexdigest() == PRIVATE_EMAIL_SHA256:
                found.append(str(path.relative_to(PACKAGE)))
    assert not found


def test_the_guard_code_names_no_person():
    """Repository URLs elsewhere carry the account name; the guard must not."""
    files = [PACKAGE / "cli_agent_provision.py",
             *(PACKAGE / "kilo_agent").glob("*.py"),
             *(PACKAGE / "grok_build_agent").glob("*.py")]
    for path in files:
        text = path.read_text(encoding="utf-8")
        assert "jaylfc" not in text.lower(), path.name
        assert not re.search(r"@(gmail|outlook|hotmail|proton)\b", text), path.name
