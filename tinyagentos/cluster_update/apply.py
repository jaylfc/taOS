"""The controller's own update, done by the settings update that exists today,
and the locally hosted taOSmd that goes with it in the same step."""
from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

from tinyagentos.cluster_update import git


async def controller(app, commit: str, taosmd_commit: str | None) -> dict:
    """Install exactly *commit* (and that taOSmd) and restart. ``{"error"}`` when it did not."""
    from tinyagentos.routes.settings import run_update

    result = await run_update(SimpleNamespace(app=app), commit=commit, taosmd_commit=taosmd_commit)
    if isinstance(result, dict):
        return result
    said = json.loads(bytes(result.body))
    detail = "; ".join(str(p.get("message", p) if isinstance(p, dict) else p) for p in said.get("preflight_errors") or [])
    return {"error": f"{said.get('error', 'unknown error')} {detail}".strip()}


def _memory_dir(config) -> Path | None:
    from tinyagentos.routes.settings import _is_local_url

    folder = (getattr(config, "taosmd_dir", "") or "").strip()
    if not folder or not _is_local_url(config.memory_url) or not (Path(folder) / ".git").exists():
        return None
    return Path(folder)


async def memory_target(config) -> str | None:
    """The newest taOSmd commit, or None when taOSmd is not updated from here."""
    folder = _memory_dir(config)
    if folder is None:
        return None
    rc, out = await git.run(folder, "fetch", "--quiet")
    if rc != 0:
        raise git.GitError(f"The newest taOSmd version could not be fetched: {out[-300:]}")
    rc, out = await git.run(folder, "rev-parse", "@{u}")
    if rc != 0 or not git.COMMIT.match(out):
        raise git.GitError("The newest taOSmd version could not be read: its folder follows no branch.")
    return out


async def memory_is_behind(config, target: str | None) -> bool:
    folder = _memory_dir(config) if target else None
    if folder is None:
        return False
    own = await git.head(folder)
    if own is None or own == target:
        return False
    rc, _ = await git.run(folder, "merge-base", "--is-ancestor", own, target)
    return rc == 0


async def controller_health(app, taosmd_target: str | None) -> str | None:
    """None when this controller is up and answers; else what is wrong."""
    if not getattr(app.state, "_startup_complete", False):
        return "taOS is still starting."
    if taosmd_target:
        from tinyagentos.routes.settings import _verify_taosmd_running

        wrong = await _verify_taosmd_running(SimpleNamespace(app=app))
        if wrong:
            return f"taOSmd does not answer: {wrong}"
        if await memory_is_behind(app.state.config, taosmd_target):
            return "taOSmd is still on its earlier version."
    return None
