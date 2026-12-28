#!/usr/bin/env python3
"""Fail if anything in the repo starts the vite dev or preview server on a
non-loopback host.

Vite dev-server advisories such as GHSA-p4f5-76q4-ffq7 are only exploitable
when the dev or preview server is reachable from the network. taOS serves the
built desktop from its own server and never needs the dev server exposed, so
this check keeps it that way.

Scanned (tracked files by default, or every file under --root with
--all-files):
- package.json "scripts" entries
- vite.config.{js,mjs,cjs,ts,mts,cts}: server.host / preview.host
- shell scripts (*.sh, *.bash), systemd units (*.service), Dockerfile* and
  Containerfile*: command lines that launch vite or an npm/pnpm/yarn dev or
  preview script

A launch is exposed when it passes --host with no value or a value other
than a loopback address, or when a config sets host to anything other than
a loopback string literal (true, "0.0.0.0", "::", an env lookup ...).

Usage:
    python scripts/vite_dev_server_exposure_guard.py [--root PATH] [--all-files]
Exit 0 when clean, 1 when an exposed launch is found.
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

LOOPBACK = {"127.0.0.1", "localhost", "::1", "[::1]"}
CONFIG_RE = re.compile(r"^vite\.config\.(?:js|mjs|cjs|ts|mts|cts)$")
HOST_KEY_RE = re.compile(r"\bhost\s*:\s*([^,}\n]+)")
DEV_SCRIPTS = {"dev", "preview", "serve"}
SKIP_DIRS = {"node_modules", ".git", "dist", ".venv"}


@dataclass(frozen=True)
class Finding:
    path: str
    line: int
    text: str


def _is_command_file(name: str) -> bool:
    return (
        name.endswith((".sh", ".bash", ".service"))
        or name.startswith(("Dockerfile", "Containerfile"))
    )


def _launches_vite(tokens: list[str]) -> bool:
    for i, tok in enumerate(tokens):
        # "ExecStart=/usr/bin/npm" and "./node_modules/.bin/vite" count too.
        base = tok.rsplit("=", 1)[-1].rsplit("/", 1)[-1]
        if base in {"vite", "vite.js"}:
            return True
        if base in {"npm", "pnpm", "yarn"}:
            rest = tokens[i + 1 : i + 3]
            if rest[:1] == ["run"]:
                rest = rest[1:]
            if rest and rest[0] in DEV_SCRIPTS:
                return True
    return False


def command_exposes(line: str) -> bool:
    """True when a command line launches vite with a non-loopback --host."""
    tokens = re.sub(r"[\"'\[\],]", " ", line).split()
    if not _launches_vite(tokens):
        return False
    for i, tok in enumerate(tokens):
        if tok == "--host":
            value = tokens[i + 1] if i + 1 < len(tokens) else ""
            if not value or value.startswith("-") or value in {"&&", "||", ";", "\\"}:
                return True  # bare --host listens on every interface
            if value not in LOOPBACK:
                return True
        elif tok.startswith("--host="):
            if tok.split("=", 1)[1] not in LOOPBACK:
                return True
    return False


def config_exposes(text: str) -> list[tuple[int, str]]:
    hits = []
    for n, line in enumerate(text.splitlines(), 1):
        for m in HOST_KEY_RE.finditer(line):
            value = m.group(1).strip().strip("\"'`")
            if value not in LOOPBACK:
                hits.append((n, line.strip()))
    return hits


def _scan_file(root: Path, rel: str) -> list[Finding]:
    name = rel.rsplit("/", 1)[-1]
    path = root / rel
    if name == "package.json":
        try:
            scripts = json.loads(path.read_text()).get("scripts") or {}
        except (OSError, ValueError, AttributeError):
            return []
        return [
            Finding(rel, 0, f'"{key}": "{cmd}"')
            for key, cmd in scripts.items()
            if isinstance(cmd, str) and command_exposes(cmd)
        ]
    if CONFIG_RE.match(name):
        return [Finding(rel, n, t) for n, t in config_exposes(path.read_text())]
    if _is_command_file(name):
        try:
            text = path.read_text()
        except (OSError, UnicodeDecodeError):
            return []
        return [
            Finding(rel, n, line.strip())
            for n, line in enumerate(text.splitlines(), 1)
            if command_exposes(line)
        ]
    return []


def scan(root: Path, files: list[str]) -> list[Finding]:
    found: list[Finding] = []
    for rel in files:
        if (root / rel).is_file():
            found.extend(_scan_file(root, rel))
    return found


def _tracked(root: Path) -> list[str]:
    out = subprocess.run(
        ["git", "-C", str(root), "ls-files", "-z"],
        capture_output=True, text=True, check=True,
    ).stdout
    return [f for f in out.split("\0") if f]


def _walk(root: Path) -> list[str]:
    files = []
    for p in root.rglob("*"):
        if p.is_file() and not SKIP_DIRS.intersection(p.relative_to(root).parts):
            files.append(p.relative_to(root).as_posix())
    return files


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    ap.add_argument("--root", default=str(Path(__file__).resolve().parent.parent))
    ap.add_argument("--all-files", action="store_true", help="scan every file, not only git-tracked ones")
    args = ap.parse_args(argv)
    root = Path(args.root)
    files = _walk(root) if args.all_files else _tracked(root)
    findings = scan(root, files)
    for f in findings:
        print(f"{f.path}:{f.line}: vite dev/preview server bound to a non-loopback host: {f.text}")
    if findings:
        print(f"{len(findings)} exposed vite dev/preview launch(es). Bind to 127.0.0.1 or drop --host.")
        return 1
    print("vite dev/preview server: no non-loopback launches found")
    return 0


if __name__ == "__main__":
    sys.exit(main())
