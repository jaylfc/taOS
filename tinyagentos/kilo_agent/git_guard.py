"""Git author guard for Kilo agent workspaces: the model cannot set its own author.

Two root-owned hooks, wired in through the system gitconfig
(``core.hooksPath``), so a repo the model creates inherits them:

* pre-commit refuses unless the effective author and committer (``git var GIT_AUTHOR_IDENT`` / ``GIT_COMMITTER_IDENT``,
  which already folds in env vars, ``--author`` and any repo/user config) is
  the owner. This stops the ordinary mistake and the casual override.
* pre-push re-checks every outgoing commit, so a commit made with
  ``--no-verify`` still cannot leave the container.

Honest limit: the agent runs as root inside its own container, so a model that
deliberately edits the hooks or the system config can bypass them. The push
check is the enforcement point that matters, and the PR gate on the receiving
side (author must be the owner) is the backstop; see docs/agent-manual.
"""
from __future__ import annotations

import os
import shlex
import tempfile

from tinyagentos.kilo_agent.env_file import KiloCredentialError, PushFn, RunFn
from tinyagentos.kilo_agent.owner_identity import clean_ident

HOOKS_DIR = "/opt/taos/git-hooks"

# The identity reaches the hook text once, shell-quoted, as $owner.
_PRE_COMMIT = """#!/bin/sh
# taOS kilo guard: commits in this container must be authored by the owner.
owner=@OWNER@
ident=$(git var GIT_AUTHOR_IDENT) || exit 1
case "$ident" in
  "$owner "*) ;;
  *) printf '%s\\n' "commit refused: author must be $owner (taOS kilo guard)" >&2; exit 1 ;;
esac
cident=$(git var GIT_COMMITTER_IDENT) || exit 1
case "$cident" in
  "$owner "*) exit 0 ;;
esac
printf '%s\\n' "commit refused: committer must be $owner (taOS kilo guard)" >&2
exit 1
"""

_PRE_PUSH = """#!/bin/sh
# taOS kilo guard: refuse to push any commit not authored by the owner.
owner=@OWNER@
zero=0000000000000000000000000000000000000000
while read -r local_ref local_sha remote_ref remote_sha; do
  [ "$local_sha" = "$zero" ] && continue
  if [ "$remote_sha" = "$zero" ]; then
    range="$local_sha --not --remotes"
  else
    range="$remote_sha..$local_sha"
  fi
  bad=$(git log --format='%an <%ae>' $range | grep -vxF -e "$owner" | head -n 1)
  if [ -n "$bad" ]; then
    printf '%s\\n' "push refused: commit author '$bad' is not $owner (taOS kilo guard)" >&2
    exit 1
  fi
  bad=$(git log --format='%cn <%ce>' $range | grep -vxF -e "$owner" | head -n 1)
  if [ -n "$bad" ]; then
    printf '%s\\n' "push refused: commit committer '$bad' is not $owner (taOS kilo guard)" >&2
    exit 1
  fi
done
exit 0
"""


def hook_files(name: str, email: str) -> dict[str, str]:
    owner = shlex.quote(f"{name} <{email}>")
    return {"pre-commit": _PRE_COMMIT.replace("@OWNER@", owner),
            "pre-push": _PRE_PUSH.replace("@OWNER@", owner)}


async def install_git_guard(
    container: str, *, push: PushFn, run: RunFn, name: str, email: str
) -> None:
    """Install the hooks and point the system gitconfig at them. *name* and
    *email* are the agent's owner; both hooks and git config are built from them."""
    name, email = clean_ident(name), clean_ident(email)
    if not name or not email:
        raise KiloCredentialError(
            "owner name or email is empty or has characters not allowed in a git identity"
        )
    rc, out = await run(container, ["install", "-d", "-m", "755", HOOKS_DIR])
    if rc != 0:
        raise KiloCredentialError(f"could not create {HOOKS_DIR}: {out[-200:]}")
    for hook, text in hook_files(name, email).items():
        fd, tmp = tempfile.mkstemp(prefix="kilo-hook-")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                fh.write(text)
            rc, out = await push(container, tmp, f"{HOOKS_DIR}/{hook}")
        finally:
            os.unlink(tmp)
        if rc != 0:
            raise KiloCredentialError(f"could not push hook {hook}: {out[-200:]}")
        rc, out = await run(container, ["chmod", "755", f"{HOOKS_DIR}/{hook}"])
        if rc != 0:
            raise KiloCredentialError(f"chmod hook {hook} failed: {out[-200:]}")
    for cfg in (
        ["core.hooksPath", HOOKS_DIR],
        ["user.name", name],
        ["user.email", email],
    ):
        rc, out = await run(container, ["git", "config", "--system", *cfg])
        if rc != 0:
            raise KiloCredentialError(f"git config {cfg[0]} failed: {out[-200:]}")
