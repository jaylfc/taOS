"""A fake Incus at ``containers._run`` whose container really uses the link.

The container's own fetch of /api/health is made from the container's address
to whatever ``/etc/taos/link.env`` names, so the tied socket and the sender
check are the real ones.
"""
from __future__ import annotations

import json
import re

import httpx

from agent_link_fakes import instance


class FakeContainerHost:
    def __init__(self, name="taos-agent-new", address="127.0.0.11"):
        self.name, self.address = name, address
        self.calls: list[list[str]] = []
        self.exists = False
        self.status = "Running"
        self.files: dict[str, str] = {}
        self.project = {"restricted": "true", "restricted.devices.proxy": ""}
        self.systemd = True
        self.filters_refused = False
        self.blocked = False  # a firewall between the card and the container
        self.ipv4_filtering = "true"
        self.filter_set_refused = False
        self.booting = 0  # execs of the retarget that fail while systemd comes up

    def of(self, *words) -> list[list[str]]:
        return [c for c in self.calls if all(w in c for w in words)]

    async def __call__(self, cmd, timeout=120):
        self.calls.append(cmd)
        verb = cmd[1]
        if verb == "list":
            if not self.exists:
                return 0, "[]"
            return 0, json.dumps([instance(self.name, self.address, status=self.status)])
        if verb == "profile":
            return 0, "devices:\n  eth0: {type: nic, network: lo, name: eth0}\n"
        if verb == "project":
            if cmd[2] == "get":
                return 0, self.project.get(cmd[4], "") + "\n"
            return 0, ""
        if verb == "launch":
            self.exists = True
            return 0, ""
        if verb == "delete":
            self.exists = False
            return 0, ""
        if cmd[1:4] == ["config", "device", "get"] and cmd[6] == "security.ipv4_filtering":
            return 0, self.ipv4_filtering + "\n"
        if cmd[1:4] == ["config", "device", "override"] and self.filters_refused:
            return 1, "Error: not allowed"
        if cmd[1:4] == ["config", "device", "add"] and "proxy" in cmd:
            if self.project["restricted"] == "true" and self.project["restricted.devices.proxy"] != "allow":
                return 1, 'Error: project "user-999" ... Proxy devices are forbidden'
        if cmd[1:4] == ["config", "device", "set"] and self.filter_set_refused:
            return 1, "Error: not allowed"
        if verb == "exec":
            return await self._exec(cmd[cmd.index("--") + 1:])
        return 0, ""

    async def _exec(self, argv):
        if argv[:2] == ["hostname", "-I"]:
            return 0, f"{self.address} \n"
        tag = argv[3] if len(argv) > 3 else ""
        if tag == "taos-link-install":
            if not self.systemd:
                return 1, "System has not been booted with systemd as init system"
            self.files["install"] = argv[2]
            self._keep_env(argv[2])
        elif tag == "taos-link-retarget":
            if self.booting:
                self.booting -= 1
                return 1, "Failed to connect system bus: No such file or directory"
            self.files["retarget"] = argv[2]
            self._keep_env(argv[2])
        elif tag == "taos-link-remove":
            self.files.pop("/etc/taos/link.env", None)
        elif tag == "taos-link-read":
            env = self.files.get("/etc/taos/link.env")
            return (0, env) if env else (1, "")
        elif tag == "taos-link-check":
            return await self._fetch(int(argv[4]))
        return 0, "ok"

    def _keep_env(self, script):
        self.files["/etc/taos/link.env"] = "\n".join(re.findall(r"TAOS_LINK_\w+=[\w.:]+", script)) + "\n"

    async def _fetch(self, port):
        env = dict(line.split("=", 1) for line in self.files["/etc/taos/link.env"].split())
        kind = "LLM" if str(port) == env["TAOS_LINK_LLM_LISTEN"] else "CTL"
        if self.blocked:
            return 124, ""
        transport = httpx.AsyncHTTPTransport(local_address=self.address)
        async with httpx.AsyncClient(transport=transport, timeout=10) as http:
            reply = await http.get(f"http://{env[f'TAOS_LINK_{kind}']}/api/health")
        head = "".join(f"{k}: {v}\r\n" for k, v in reply.headers.items())
        return 0, f"HTTP/1.1 {reply.status_code} x\r\n{head}\r\n"
