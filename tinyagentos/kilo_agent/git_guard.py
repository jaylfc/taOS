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
import tempfile

from tinyagentos.kilo_agent.env_file import KiloCredentialError, PushFn, RunFn

HOOKS_DIR = "/opt/taos/git-hooks"


def _make_hooks(owner_name: str, owner_email: str) -> tuple[str, str]:
    owner_ident = f"{owner_name} <{owner_email}>"
    pre_commit = f"""#!/bin/sh
# taOS kilo guard: commits in this container must be authored by the owner.
ident=$(git var GIT_AUTHOR_IDENT) || exit 1
case "$ident" in
  "{owner_ident} "*) ;;
  *) echo "commit refused: author must be {owner_ident} (taOS kilo guard)" >&2; exit 1 ;;
esac
cident=$(git var GIT_COMMITTER_IDENT) || exit 1
case "$cident" in
  "{owner_ident} "*) exit 0 ;;
esac
echo "commit refused: committer must be {owner_ident} (taOS kilo guard)" >&2
exit 1
"""
    pre_push = f"""#!/bin/sh
# taOS kilo guard: refuse to push any commit not authored by the owner.
zero=0000000000000000000000000000000000000000
while read -r local_ref local_sha remote_ref remote_sha; do
  [ "$local_sha" = "$zero" ] && continue
  if [ "$remote_sha" = "$zero" ]; then
    range="$local_sha --not --remotes"
  else
    range="$remote_sha..$local_sha"
  fi
  bad=$(git log --format='%an <%ae>' $range | grep -vxF '{owner_ident}' | head -n 1)
  if [ -n "$bad" ]; then
    echo "push refused: commit author '$bad' is not {owner_ident} (taOS kilo guard)" >&2
    exit 1
  fi
  bad=$(git log --format='%cn <%ce>' $range | grep -vxF '{owner_ident}' | head -n 1)
  if [ -n "$bad" ]; then
    echo "push refused: commit committer '$bad' is not {owner_ident} (taOS kilo guard)" >&2
    exit 1
  fi
done
exit 0
"""
    return pre_commit, pre_push


def hook_files(owner_name: str, owner_email: str) -> dict[str, str]:
    pre_commit, pre_push = _make_hooks(owner_name, owner_email)
    return {"pre-commit": pre_commit, "pre-push": pre_push}


async def install_git_guard(
    container: str, *, push: PushFn, run: RunFn, owner_name: str, owner_email: str
) -> None:
    """Install the hooks and point the system gitconfig at them."""
    rc, out = await run(container, ["install", "-d", "-m", "755", HOOKS_DIR])
    if rc != 0:
        raise KiloCredentialError(f"could not create {HOOKS_DIR}: {out[-200:]}")
    for name, text in hook_files(owner_name, owner_email).items():
        fd, tmp = tempfile.mkstemp(prefix="kilo-hook-")
        try:
            with os.fdopen(fd, "w") as fh:
                fh.write(text)
            rc, out = await push(container, tmp, f"{HOOKS_DIR}/{name}")
        finally:
            os.unlink(tmp)
        if rc != 0:
            raise KiloCredentialError(f"could not push hook {name}: {out[-200:]}")
        rc, out = await run(container, ["chmod", "755", f"{HOOKS_DIR}/{name}"])
        if rc != 0:
            raise KiloCredentialError(f"chmod hook {name} failed: {out[-200:]}")
    for cfg in (
        ["core.hooksPath", HOOKS_DIR],
        ["user.name", owner_name],
        ["user.email", owner_email],
    ):
        rc, out = await run(container, ["git", "config", "--system", *cfg])
        if rc != 0:
            raise KiloCredentialError(f"git config {cfg[0]} failed: {out[-200:]}")
