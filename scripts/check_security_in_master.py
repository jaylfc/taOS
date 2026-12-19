#!/usr/bin/env python3
"""Refuse a master release while a security fix sits only on dev.

A commit on the dev line counts as security-tagged when EITHER
  * its message has a `Security:` trailer (any non-empty value), OR
  * it adds a changelog.d fragment that has a `### Security` heading.

Every security-tagged commit in `master..dev` (the commits master does not
have yet) must be present on master, meaning one of:
  * reachable from master (the normal dev -> master promotion), or
  * a patch-equivalent commit is on master (`git cherry`, a clean cherry-pick), or
  * a master commit says `cherry picked from commit <sha>` or carries a
    `Backport-Of: <sha>` trailer (an adapted backport), or
  * the sha (full) is listed in the waiver file with a non-empty reason, e.g.
    a fix deliberately held back from a hotfix:  `<40-hex-sha> reason text`.

Exit 0 when nothing is missing, 1 when something is, 2 on a usage or git error.

    check_security_in_master.py [--master origin/master] [--dev origin/dev]
                                [--waivers .github/security-release-waivers.txt]
"""
from __future__ import annotations

import argparse
import re
import subprocess
import sys

SHA_RE = re.compile(r"^[0-9a-f]{40}$")


def git(repo: str, *args: str) -> str:
    r = subprocess.run(["git", "-C", repo, *args], capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)} failed: {r.stderr.strip()}")
    return r.stdout


def has_security_trailer(message: str) -> bool:
    for line in message.splitlines():
        k, sep, v = line.partition(":")
        if sep and k.strip().lower() == "security" and v.strip():
            return True
    return False


def adds_security_fragment(repo: str, sha: str) -> bool:
    names = git(repo, "diff-tree", "--no-commit-id", "--name-only", "-r",
                "--diff-filter=AM", sha, "--", "changelog.d").split()
    for name in names:
        if not name.endswith(".md"):
            continue
        body = git(repo, "show", f"{sha}:{name}")
        if any(ln.strip() == "### Security" for ln in body.splitlines()):
            return True
    return False


def load_waivers(path: str | None) -> dict[str, str]:
    out: dict[str, str] = {}
    if not path:
        return out
    try:
        text = open(path, encoding="utf-8").read()
    except FileNotFoundError:
        return out
    for ln in text.splitlines():
        ln = ln.strip()
        if not ln or ln.startswith("#"):
            continue
        sha, _, reason = ln.partition(" ")
        if SHA_RE.match(sha) and reason.strip():
            out[sha] = reason.strip()
    return out


def missing_security_commits(repo: str, master: str, dev: str, waivers: dict[str, str]):
    shas = git(repo, "rev-list", "--no-merges", "--reverse", f"{master}..{dev}").split()
    # patch-equivalent commits: git cherry marks them '-' (already upstream)
    equivalent = set()
    for ln in git(repo, "cherry", master, dev).splitlines():
        mark, _, sha = ln.partition(" ")
        if mark == "-":
            equivalent.add(sha)
    master_bodies = git(repo, "log", "--format=%B%x00", f"{dev}..{master}")
    out = []
    for sha in shas:
        msg = git(repo, "show", "-s", "--format=%B", sha)
        if not (has_security_trailer(msg) or adds_security_fragment(repo, sha)):
            continue
        if sha in equivalent or sha in waivers or sha in master_bodies:
            continue
        subject = msg.splitlines()[0] if msg.strip() else ""
        out.append((sha, subject))
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--repo", default=".")
    ap.add_argument("--master", default="origin/master")
    ap.add_argument("--dev", default="origin/dev")
    ap.add_argument("--waivers", default=".github/security-release-waivers.txt")
    a = ap.parse_args(argv)
    try:
        bad = missing_security_commits(a.repo, a.master, a.dev, load_waivers(a.waivers))
    except RuntimeError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    if not bad:
        print("ok: every security-tagged dev commit is on master")
        return 0
    print("refusing release: security-tagged commits on dev are not on master:")
    for sha, subject in bad:
        print(f"  {sha[:12]} {subject}")
    print("Promote or backport them, or list the full sha with a reason in the waiver file.")
    return 1


if __name__ == "__main__":
    sys.exit(main())
