"""Controller side of the project-limited enrolment (tsk-qpo2al). incus stubbed."""
from __future__ import annotations

import json
from unittest.mock import patch

import pytest

from tinyagentos import containers
from tinyagentos.llm_gateway import cutover
from test_routes_cluster import pair_worker, sign_worker_request

NAME, URL = "box-worker", "https://10.0.0.5:30900"
PATH = f"/api/cluster/workers/{NAME}/incus-enroll"
TOKEN = "one-time-token-abc123"


class Incus:
    """The controller's ``incus``: remotes, and what its key sees on each."""

    def __init__(self, sees=("taos",), remotes=None):
        self.sees = list(sees)
        self.remotes = dict(remotes or {})
        self.calls: list[list[str]] = []
        self.stdin: list[str] = []

    async def run(self, cmd, timeout=120):
        self.calls.append(cmd)
        if cmd[1:3] == ["remote", "list"]:
            if cmd[3] == "--format=csv":
                return 0, "".join(f"{n},{r['Addr']},incus,tls,NO,NO,NO\n" for n, r in self.remotes.items())
            return 0, json.dumps(self.remotes)
        if cmd[1:3] == ["remote", "remove"]:
            self.remotes.pop(cmd[3], None)
            return 0, ""
        if cmd[1:3] == ["project", "list"]:
            return 0, json.dumps([{"name": n} for n in self.sees])
        return 1, f"unexpected {cmd}"

    async def run_stdin(self, cmd, data, timeout=90):
        self.calls.append(cmd)
        self.stdin.append(data)
        self.remotes[cmd[3]] = {"Addr": cmd[4], "Project": cmd[cmd.index("--project") + 1]}
        return 0, "Client certificate now trusted"


@pytest.fixture
def incus():
    fake = Incus()
    with patch.object(containers, "_run", fake.run), \
         patch("tinyagentos.containers.remote_scoped._run_stdin", fake.run_stdin):
        yield fake


async def _registered(client, app):
    key = await pair_worker(client, app, NAME, "http://10.0.0.5")
    path, body = "/api/cluster/workers", json.dumps({"name": NAME, "url": "http://10.0.0.5"}).encode()
    headers = {**sign_worker_request(key, NAME, "POST", path, body), "content-type": "application/json"}
    assert (await client.post(path, content=body, headers=headers)).status_code == 200
    return key


async def _post(client, key, **payload):
    body = json.dumps({"incus_url": URL, **payload}).encode()
    headers = {**sign_worker_request(key, NAME, "POST", PATH, body), "content-type": "application/json"}
    return await client.post(PATH, content=body, headers=headers)


@pytest.mark.asyncio
async def test_token_goes_over_stdin_and_the_remote_uses_the_project(client, app, incus):
    key = await _registered(client, app)
    resp = await _post(client, key, token=TOKEN, incus_project="taos")
    assert resp.status_code == 200, resp.text
    add = next(c for c in incus.calls if c[1:3] == ["remote", "add"])
    assert add[add.index("--project") + 1] == "taos"
    assert incus.stdin == [TOKEN + "\n"]
    assert TOKEN not in json.dumps(incus.calls)


@pytest.mark.asyncio
async def test_key_that_sees_default_is_not_accepted(client, app, incus):
    key = await _registered(client, app)
    incus.sees = ["default", "taos"]
    resp = await _post(client, key, token=TOKEN, incus_project="taos")
    assert resp.status_code == 500
    assert "not limited" in resp.json()["error"]
    assert NAME not in incus.remotes


@pytest.mark.asyncio
async def test_old_unrestricted_remote_is_replaced_not_reported_enrolled(client, app, incus):
    key = await _registered(client, app)
    incus.remotes[NAME] = {"Addr": URL, "Project": "taos"}
    seen = iter([["default", "taos"], ["taos"]])

    async def visible(name):
        return next(seen)

    with patch("tinyagentos.containers.remote_scoped.visible_projects", visible):
        resp = await _post(client, key, token=TOKEN, incus_project="taos")
    assert resp.status_code == 200, resp.text
    verbs = [c[2] for c in incus.calls if c[1] == "remote" and c[2] in ("remove", "add")]
    assert verbs == ["remove", "add"]


@pytest.mark.asyncio
async def test_remote_with_another_selected_project_is_not_enrolled(client, app, incus):
    """A limited key is not enough: calls go to the remote's stored project."""
    key = await _registered(client, app)
    incus.remotes[NAME] = {"Addr": URL, "Project": ""}
    assert (await _post(client, key, incus_project="taos", check_only=True)).json()["enrolled"] is False
    resp = await _post(client, key, token=TOKEN, incus_project="taos")
    assert resp.status_code == 200, resp.text
    assert incus.remotes[NAME]["Project"] == "taos"


@pytest.mark.asyncio
async def test_check_only_reports_and_writes_nothing(client, app, incus):
    key = await _registered(client, app)
    resp = await _post(client, key, incus_project="taos", check_only=True)
    assert resp.json()["enrolled"] is False
    incus.remotes[NAME] = {"Addr": URL, "Project": "taos"}
    assert (await _post(client, key, incus_project="taos", check_only=True)).json()["enrolled"] is True
    incus.sees = ["default", "taos"]
    assert (await _post(client, key, incus_project="taos", check_only=True)).json()["enrolled"] is False
    assert not [c for c in incus.calls if c[1:3] in (["remote", "add"], ["remote", "remove"])]


@pytest.mark.asyncio
@pytest.mark.parametrize("project", ["default", "", "-x", "a b"])
async def test_project_name_is_checked(client, app, incus, project):
    key = await _registered(client, app)
    resp = await _post(client, key, token=TOKEN, incus_project=project)
    assert resp.status_code == 400
    assert not [c for c in incus.calls if c[1:3] == ["remote", "add"]]


@pytest.mark.asyncio
async def test_agent_access_says_yes_or_why_not(client, app, incus):
    await _registered(client, app)
    url = f"/api/cluster/workers/{NAME}/agent-access"
    body = (await client.get(url)).json()
    assert body["ready"] is False and "TAOS_INCUS_ENROLL=1" in body["reason"]
    incus.remotes[NAME] = {"Addr": URL, "Project": "taos"}
    # Today the deployer refuses every remote agent; say that, not "ready".
    assert (await client.get(url)).json() == {"ready": False, "reason": cutover.REMOTE_NO_GATEWAY_REASON}
    with patch.object(cutover, "REMOTE_NO_GATEWAY_REASON", ""):
        assert (await client.get(url)).json() == {"ready": True, "reason": ""}
    assert (await client.get("/api/cluster/workers/nobody/agent-access")).status_code == 404


@pytest.mark.asyncio
async def test_instance_list_of_a_limited_remote_stays_in_its_project():
    from tinyagentos.containers.remote_instances import remote_list_instances

    calls = []

    async def run(cmd, timeout=120):
        calls.append(cmd)
        if "--all-projects" in cmd:
            return 1, "Error: Certificate is restricted"
        return 0, json.dumps([{"name": "a1", "project": "taos"}])

    with patch.object(containers, "_run", run):
        rows = await remote_list_instances(NAME)
    assert [r["name"] for r in rows] == ["a1"]
    assert calls[-1] == ["incus", "list", f"{NAME}:", "--format=json"]
