"""taOS port audit — reserved and popular default port audit endpoint."""
from __future__ import annotations

import json
import logging
import socket
import subprocess

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from tinyagentos.installers.port_allocator import RESERVED_PORTS, _POOL_START, _POOL_END, POPULAR_DEFAULT_PORTS

logger = logging.getLogger(__name__)

router = APIRouter()


def _find_suggested_pool_port(excluded_port: int) -> int | None:
    """Find the lowest free port in the pool 30000-32767 that is not reserved."""
    pool_start = _POOL_START
    pool_end = _POOL_END  # 32768, so valid ports are 30000..32767
    for candidate in range(pool_start, pool_end):
        if candidate in RESERVED_PORTS:
            continue
        if candidate == excluded_port:
            continue
        # Quick bind check
        s = None
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            s.bind(("0.0.0.0", candidate))
            return candidate
        except OSError:
            pass
        finally:
            if s:
                s.close()
    return None


def _get_host_listeners() -> list[dict]:
    """Parse ss -tlnp output for listening TCP sockets."""
    findings: list[dict] = []
    try:
        result = subprocess.run(
            ["ss", "-tlnp"], capture_output=True, text=True, timeout=10
        )
        ss_output = result.stdout
    except Exception:
        ss_output = ""

    if not ss_output:
        try:
            result = subprocess.run(
                ["netstat", "-tlnp"], capture_output=True, text=True, timeout=10
            )
            ss_output = result.stdout
        except Exception:
            ss_output = ""

    if ss_output:
        for line in ss_output.splitlines():
            parts = line.split()
            if len(parts) < 4:
                continue
            local_addr = parts[3]
            if ":" not in local_addr:
                continue
            try:
                port = int(local_addr.split(":")[-1])
            except ValueError:
                continue

            is_reserved = port in RESERVED_PORTS
            is_popular = port in POPULAR_DEFAULT_PORTS
            if not is_reserved and not is_popular:
                continue

            owner = ""
            for part in parts[4:]:
                if part.startswith("users:("):
                    inner = part[7:-1]
                    if "," in inner:
                        owner = inner.split(",")[0].strip('"')
                    else:
                        owner = inner.strip('"')
                    break

            suggested_port = _find_suggested_pool_port(port)
            findings.append(
                {
                    "port": port,
                    "is_reserved": is_reserved,
                    "is_popular_default": is_popular,
                    "owner": owner,
                    "suggested_pool_port": suggested_port,
                }
            )
    return findings


def _get_incus_listeners() -> list[dict]:
    """Best-effort: parse incus exec ss -tlnp for containers."""
    findings: list[dict] = []
    try:
        result = subprocess.run(
            ["incus", "list", "--format", "json"],
            capture_output=True,
            text=True,
            timeout=10,
        )
        containers = json.loads(result.stdout) if result.stdout else []
        for container in containers.get("objects", []):
            state = container.get("state", {})
            if state.get("status") not in ("Running", "Started"):
                continue
            try:
                c_result = subprocess.run(
                    ["incus", "exec", container.get("name", ""), "--", "ss", "-tlnp"],
                    capture_output=True,
                    text=True,
                    timeout=10,
                )
            except Exception:
                continue
            if c_result.returncode != 0:
                continue
            for line in c_result.stdout.splitlines():
                parts = line.split()
                if len(parts) < 4:
                    continue
                local_addr = parts[3]
                if ":" not in local_addr:
                    continue
                try:
                    port = int(local_addr.split(":")[-1])
                except ValueError:
                    continue
                is_reserved = port in RESERVED_PORTS
                is_popular = port in POPULAR_DEFAULT_PORTS
                if not is_reserved and not is_popular:
                    continue
                owner = ""
                for part in parts[4:]:
                    if part.startswith("users:("):
                        inner = part[7:-1]
                        if "," in inner:
                            owner = inner.split(",")[0].strip('"')
                        else:
                            owner = inner.strip('"')
                        break
                suggested_port = _find_suggested_pool_port(port)
                findings.append(
                    {
                        "port": port,
                        "is_reserved": is_reserved,
                        "is_popular_default": is_popular,
                        "owner": owner,
                        "suggested_pool_port": suggested_port,
                        "container": container.get("name", ""),
                    }
                )
    except Exception:
        pass
    return findings


@router.get("/api/ports/audit")
async def ports_audit(request: Request):
    """Audit listening sockets on reserved or popular default ports.

    Returns every listening socket on the host and in containers (via incus)
    that sits on a reserved or popular default port, with its owner and a
    suggested pool port from 30000-32767.
    """
    host_findings = _get_host_listeners()
    incus_findings = _get_incus_listeners()
    all_findings = host_findings + incus_findings
    return {"findings": all_findings}