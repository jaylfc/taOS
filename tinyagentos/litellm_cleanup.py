"""LiteLLM leftover cleanup for installs that upgraded from before #3313.

LiteLLM was removed in stage 2b-2a (#3313), but pip never prunes what an
earlier install put in the venv, so an upgraded device keeps three leftovers
(measured on the taOSmobile handset, checkout 915ef572):

* the ``litellm`` / ``litellm-proxy-extras`` packages in the taOS venv;
* ``data/litellm/`` (litellm_config.yaml, taos_auth.py, taos_callback.py,
  litellm.stderr.log);
* the ``litellm_port`` key in ``data/config.yaml``.

Jay ruled 2026-10-02: clean these through the update/install path so it applies
to every device, not by hand.  This module is the migration; it is wired into
the controller startup hook (``create_app``'s lifespan, alongside the other
``ensure_*``/backfill migrations) so it runs on EVERY start, and an update
restarts the controller, which is the post-update path.  Each step is idempotent
and a no-op on a clean device, logs what it removed, and never raises.

The card's import claim (``import litellm`` in deployer.py and the other named
modules) was stale on origin/dev: every one of them imports cleanly with the
package absent, so there is no load-time import to make lazy or guarded here.
The import smoke test in tests/test_litellm_leftovers_cleanup.py guards it.
"""
from __future__ import annotations

import datetime as _dt
import logging
import shutil
import subprocess
from pathlib import Path
from typing import Optional

logger = logging.getLogger(__name__)

# Distributions an earlier litellm[proxy] install left in the taOS venv.
LITELLM_DISTRIBUTIONS = ("litellm", "litellm-proxy-extras")

# The generated files LiteLLM used to drop under data/litellm/.  Anything else
# in there is unknown content: the directory is renamed aside instead of
# deleted so nothing is lost.
KNOWN_GENERATED_FILES = frozenset(
    {
        "litellm_config.yaml",
        "taos_auth.py",
        "taos_callback.py",
        "litellm.stderr.log",
    }
)

# The config key an earlier install recorded for the (now dead) LiteLLM proxy.
LITELLM_PORT_KEY = "litellm_port"


def _dist_present(venv_python: Path, name: str) -> bool:
    """Probe a distribution the way pip itself does (importlib.metadata).

    The probe and the uninstall it gates consult the same thing, so they can no
    longer disagree about whether the package is there (the pattern the
    litellm-enterprise removal in scripts/install-server.sh uses).
    """
    code = (
        "import importlib.metadata as m, sys\n"
        f"try:\n    m.distribution({name!r})\n"
        "except m.PackageNotFoundError:\n    sys.exit(1)\n"
        "sys.exit(0)\n"
    )
    try:
        r = subprocess.run(
            [str(venv_python), "-c", code], capture_output=True, text=True, timeout=60
        )
    except (OSError, subprocess.SubprocessError) as exc:
        logger.warning("litellm cleanup: probing %r failed: %s", name, type(exc).__name__)
        return False
    return r.returncode == 0


def _uninstall_distribution(venv_python: Path, name: str) -> bool:
    """``pip uninstall -y <name>`` in the venv; returns whether pip acted.

    pip's non-zero exit is not trusted alone (the installer re-probes instead);
    here the caller re-probes after, so a pip quirk cannot leave the package
    silently behind without a log line.
    """
    try:
        r = subprocess.run(
            [str(venv_python), "-m", "pip", "uninstall", "--quiet", "--yes", name],
            capture_output=True,
            text=True,
            timeout=300,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        logger.warning("litellm cleanup: uninstall of %r raised: %s", name, type(exc).__name__)
        return False
    if r.returncode != 0:
        logger.warning(
            "litellm cleanup: pip uninstall %r exited %d: %s",
            name,
            r.returncode,
            (r.stderr or r.stdout or "").strip()[:200],
        )
        return False
    return True


def _remove_venv_packages(venv_python: Optional[Path]) -> list[str]:
    """Uninstall the litellm distributions from the taOS venv, if present.

    No-op when there is no venv or nothing to remove.  Returns the distribution
    names actually removed (for the log line).
    """
    if venv_python is None or not Path(venv_python).exists():
        return []
    removed: list[str] = []
    for name in LITELLM_DISTRIBUTIONS:
        if not _dist_present(venv_python, name):
            continue
        _uninstall_distribution(venv_python, name)
        if _dist_present(venv_python, name):
            logger.warning(
                "litellm cleanup: %r still present after uninstall -- remove it by "
                "hand: %s -m pip uninstall -y %s",
                name,
                venv_python,
                name,
            )
            continue
        removed.append(name)
        logger.info("litellm cleanup: removed %s from the taOS venv", name)
    return removed


def _remove_data_dir(data_dir: Path, today: _dt.date) -> bool:
    """Remove ``data/litellm/``; rename it aside when it holds unknown files.

    Known generated files are deleted with the directory.  Any other entry is
    unknown content: the whole directory is renamed to
    ``data/litellm.removed-<date>/`` so nothing is lost.  Returns whether the
    directory is gone afterwards.
    """
    ll_dir = data_dir / "litellm"
    if not ll_dir.is_dir():
        return True
    entries = list(ll_dir.iterdir())
    unknown = [e.name for e in entries if e.name not in KNOWN_GENERATED_FILES]
    if unknown:
        dest = data_dir / f"litellm.removed-{today.strftime('%Y%m%d')}"
        try:
            shutil.move(str(ll_dir), str(dest))
        except OSError as exc:
            logger.warning(
                "litellm cleanup: could not rename %s aside: %s", ll_dir, type(exc).__name__
            )
            return False
        logger.info(
            "litellm cleanup: %s held unknown content %s; renamed to %s (kept for review)",
            ll_dir,
            unknown,
            dest.name,
        )
        return True
    try:
        shutil.rmtree(ll_dir)
    except OSError as exc:
        logger.warning("litellm cleanup: could not remove %s: %s", ll_dir, type(exc).__name__)
        return False
    logger.info("litellm cleanup: removed %s (known generated files only)", ll_dir)
    return True


def _remove_config_key(data_dir: Path) -> bool:
    """Drop ``litellm_port`` from ``data/config.yaml``; no-op when absent.

    Uses a plain YAML round-trip (the repo has no comment-preserving serializer,
    and config.yaml is machine-managed: save_config rewrites it wholesale).  A
    malformed config is reported and left untouched rather than rewritten.
    """
    import yaml

    cfg_path = data_dir / "config.yaml"
    if not cfg_path.exists():
        return True
    try:
        data = yaml.safe_load(cfg_path.read_text())
    except yaml.YAMLError as exc:
        logger.warning("litellm cleanup: %s is not readable YAML, left untouched: %s", cfg_path, exc)
        return False
    if not isinstance(data, dict):
        logger.warning("litellm cleanup: %s is not a mapping, left untouched", cfg_path)
        return False
    server = data.get("server")
    if not isinstance(server, dict) or LITELLM_PORT_KEY not in server:
        return True
    server.pop(LITELLM_PORT_KEY)
    try:
        cfg_path.write_text(yaml.dump(data, default_flow_style=False, sort_keys=False))
    except OSError as exc:
        logger.warning("litellm cleanup: could not write %s: %s", cfg_path, type(exc).__name__)
        return False
    logger.info("litellm cleanup: dropped %r from %s", LITELLM_PORT_KEY, cfg_path)
    return True


def remove_litellm_leftovers(
    data_dir: Path,
    venv_python: Optional[Path] = None,
    *,
    today: Optional[_dt.date] = None,
) -> dict:
    """Remove the three LiteLLM leftovers from a device; idempotent, never fatal.

    * uninstall ``litellm`` / ``litellm-proxy-extras`` from *venv_python* (when
      given and present);
    * remove ``data_dir/litellm/`` (renamed to ``litellm.removed-<date>/`` when
      it holds anything that is not a known generated file);
    * drop the ``litellm_port`` key from ``data_dir/config.yaml``.

    Each step is a no-op on a clean device and logs what it removed.  Returns a
    report dict (``venv``, ``data_dir``, ``config``) saying whether each step is
    clean afterwards, so the startup caller can log one line.
    """
    day = today or _dt.date.today()
    data_dir = Path(data_dir)
    venv_removed = _remove_venv_packages(venv_python)
    data_clean = _remove_data_dir(data_dir, day)
    config_clean = _remove_config_key(data_dir)
    report = {
        "venv": venv_removed,
        "data_dir": data_clean,
        "config": config_clean,
    }
    if venv_removed or not data_clean or not config_clean:
        logger.info("litellm cleanup done: %s", report)
    return report
