"""The two forwarders inside an agent container.

``127.0.0.1:4000`` and ``127.0.0.1:<taos port>`` keep answering inside the
container, now through ``systemd-socket-proxyd`` to the controller's tied
sockets. The units name no address: the target is only in
``/etc/taos/link.env``.
"""
from __future__ import annotations

import asyncio
import shlex

from tinyagentos import containers

ENV_FILE = "/etc/taos/link.env"
UNIT_DIR = "/etc/systemd/system"
PROXYD = "/usr/lib/systemd/systemd-socket-proxyd"
# (unit name, what it reaches, listen key, target key)
FORWARDS = (
    ("taos-link-llm", "model gateway", "TAOS_LINK_LLM_LISTEN", "TAOS_LINK_LLM"),
    ("taos-link-ctl", "controller", "TAOS_LINK_CTL_LISTEN", "TAOS_LINK_CTL"),
)
KEYS = tuple(k for f in FORWARDS for k in (f[3], f[2]))
CHECK_ATTEMPTS = 20
CHECK_DELAY = 1.0

_SOCKETS = " ".join(f"{f[0]}.socket" for f in FORWARDS)
_SERVICES = " ".join(f"{f[0]}.service" for f in FORWARDS)
_RESTART = f"systemctl stop {_SERVICES} && systemctl restart {_SOCKETS}"

_SOCKET_UNIT = """[Unit]
Description=taOS link to the {what} (socket)

[Socket]
ListenStream=127.0.0.1:{listen}

[Install]
WantedBy=sockets.target
"""

_SERVICE_UNIT = """[Unit]
Description=taOS link to the {what}
Requires={name}.socket
After={name}.socket network.target

[Service]
EnvironmentFile={env_file}
ExecStart={proxyd} ${{{target}}}
User=nobody
"""


class ForwarderError(RuntimeError):
    pass


def env_text(env: dict) -> str:
    return "".join(f"{key}={env[key]}\n" for key in KEYS)


def parse_env(text: str) -> dict:
    pairs = (line.split("=", 1) for line in (text or "").splitlines() if "=" in line)
    return {k.strip(): v.strip() for k, v in pairs if k.strip() in KEYS}


def _write(path: str, content: str) -> str:
    return f"printf %s {shlex.quote(content)} > {path}.new && mv {path}.new {path}"


def _write_env(env: dict) -> str:
    return f"mkdir -p {ENV_FILE.rsplit('/', 1)[0]} && {_write(ENV_FILE, env_text(env))}"


def install_script(env: dict) -> str:
    steps = [f"test -x {PROXYD}", _write_env(env)]
    for name, what, listen, target in FORWARDS:
        steps.append(_write(f"{UNIT_DIR}/{name}.socket",
                            _SOCKET_UNIT.format(what=what, listen=env[listen])))
        steps.append(_write(f"{UNIT_DIR}/{name}.service", _SERVICE_UNIT.format(
            what=what, name=name, env_file=ENV_FILE, proxyd=PROXYD, target=target)))
    steps += ["systemctl daemon-reload", f"systemctl enable {_SOCKETS}", _RESTART]
    return " && ".join(steps)


async def _exec(container: str, script: str, tag: str, *args: str, timeout: int = 60):
    try:
        return await containers.exec_in_container(
            container, ["bash", "-c", script, tag, *args], timeout=timeout)
    except (OSError, asyncio.TimeoutError) as exc:
        return 1, type(exc).__name__


async def install(container: str, env: dict) -> None:
    """Write, enable and (re)start both forwarders. Safe to repeat."""
    code, output = await _exec(container, install_script(env), "taos-link-install")
    if code != 0:
        raise ForwarderError(output.strip()[-200:] or f"exit {code}")


async def read_env(container: str) -> dict:
    code, output = await _exec(container, f"cat {ENV_FILE}", "taos-link-read", timeout=30)
    return parse_env(output) if code == 0 else {}


async def retarget(container: str, env: dict) -> None:
    """A new target: write it, renew the lease, restart the forwarders."""
    script = f"{_write_env(env)} && networkctl reconfigure eth0 && {_RESTART}"
    code, output = await _exec(container, script, "taos-link-retarget")
    if code != 0:
        raise ForwarderError(output.strip()[-200:] or f"exit {code}")


async def remove(container: str) -> None:
    """Free the loopback ports again (proxy devices need them)."""
    files = [ENV_FILE] + [f"{UNIT_DIR}/{f[0]}.{kind}" for f in FORWARDS
                          for kind in ("socket", "service")]
    script = (f"systemctl disable --now {_SOCKETS}; systemctl stop {_SERVICES}; "
              f"rm -f {' '.join(files)}; systemctl daemon-reload")
    await _exec(container, script, "taos-link-remove")


_FETCH = (
    'timeout 8 bash -c \'exec 3<>"/dev/tcp/127.0.0.1/$0" && '
    'printf "GET /api/health HTTP/1.0\\r\\nHost: taos\\r\\nConnection: close\\r\\n\\r\\n" >&3 && '
    'head -c 2000 <&3\' "$1"'
)


def _answer(output: str) -> tuple[str, dict]:
    lines = output.replace("\r", "").split("\n\n", 1)[0].split("\n")
    headers = dict(line.split(": ", 1) for line in lines[1:] if ": " in line)
    status = lines[0].split(" ")[1] if lines[0].startswith("HTTP/") else ""
    return status, {k.lower(): v for k, v in headers.items()}


async def check_from_inside(container: str, expected: list[tuple[str, str, str]]) -> str | None:
    """The container fetches /api/health on each loopback port and must see
    this start's own listener. ``expected`` is ``(port, header, value)``;
    returns None, or what was seen instead."""
    for port, header, value in expected:
        seen = "no answer"
        for attempt in range(CHECK_ATTEMPTS):
            if attempt:
                await asyncio.sleep(CHECK_DELAY)
            code, output = await _exec(container, _FETCH, "taos-link-check", str(port), timeout=30)
            status, headers = _answer(output) if code == 0 else ("", {})
            if value and headers.get(header) == value:
                break
            if status:
                seen = f"HTTP {status} from something else"
        else:
            return f"127.0.0.1:{port} inside the container gave {seen}"
    return None
