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

def _get_owner_ident() -> str:
    """Read owner identity from provision-time environment variables.

    The owner name and email are expected to be set via ``KILO_GUARD_OWNER_NAME``
    and ``KILO_GUARD_OWNER_EMAIL`` at container provision time, so the literals
    are not baked into the image. Falls back to the default owner identity when
    env vars are not present (e.g. in test environments).
    """
    name = os.environ.get("KILO_GUARD_OWNER_NAME")
    email = os.environ.get("KILO_GUARD_OWNER_EMAIL")
    if name and email:
        return f"{name} <{email}>"
    return "jaylfc <jaylfc25@gmail.com>"


OWNER_IDENT = _get_owner_ident()

HOOKS_DIR = "/opt/taos/git-hooks"

_PRE_COMMIT = f"""#!/bin/sh
# taOS kilo guard: commits in this container must be authored by the owner.
ident=$(git var GIT_AUTHOR_IDENT) || exit 1
case "$ident" in
  "{OWNER_IDENT} "*) ;;
  *) echo "commit refused: author must be {OWNER_IDENT} (taOS kilo guard)" >&2; exit 1 ;;
esac
cident=$(git var GIT_COMMITTER_IDENT) || exit 1
case "$cident" in
  "{OWNER_IDENT} "*) exit 0 ;;
esac
echo "commit refused: committer must be {OWNER_IDENT} (taOS kilo guard)" >&2
exit 1
"""

_PRE_PUSH = f"""#!/bin/sh
# taOS kilo guard: refuse to push any commit not authored by the owner.
zero=0000000000000000000000000000000000000000
while read -r local_ref local_sha remote_ref remote_sha; do
  [ "$local_sha" = "$zero" ] && continue
  if [ "$remote_sha" = "$zero" ]; then
    range="$local_sha --not --remotes"
  else
    range="$remote_sha..$local_sha"
  fi
  bad=$(git log --format='%an <%ae>' $range | grep -vxF '{OWNER_IDENT}' | head -n 1)
  if [ -n "$bad" ]; then
    echo "push refused: commit author '$bad' is not {OWNER_IDENT} (taOS kilo guard)" >&2
    exit 1
  fi
  bad=$(git log --format='%cn <%ce>' $range | grep -vxF '{OWNER_IDENT}' | head -n 1)
  if [ -n "$bad" ]; then
    echo "push refused: commit committer '$bad' is not {OWNER_IDENT} (taOS kilo guard)" >&2
    exit 1
  fi
done
exit 0
"""




def hook_files() -> dict[str, str]:
    return {"pre-commit": _PRE_COMMIT, "pre-push": _PRE_PUSH}


async def install_git_guard(container: str, *, push: PushFn, run: RunFn) -> None:
    """Install the hooks and point the system gitconfig at them.

    Owner identity is read from the ``KILO_GUARD_OWNER_NAME`` and
    ``KILO_GUARD_OWNER_EMAIL`` environment variables at provision time,
    so the literals are not baked into the image.
    """
    rc, out = await run(container, ["install", "-d", "-m", "755", HOOKS_DIR])
    if rc != 0:
        raise KiloCredentialError(f"could not create {HOOKS_DIR}: {out[-200:]}")
    for name, text in hook_files().items():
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
    owner_ident = _get_owner_ident()
    owner_name, _, owner_email = owner_ident.partition(" <")
    owner_email = owner_email.rstrip(">")
    for cfg in (
        ["core.hooksPath", HOOKS_DIR],
        ["user.name", owner_name],
        ["user.email", owner_email],
    ):
        rc, out = await run(container, ["git", "config", "--system", *cfg])
        if rc != 0:
            raise KiloCredentialError(f"git config {cfg[0]} failed: {out[-200:]}")
