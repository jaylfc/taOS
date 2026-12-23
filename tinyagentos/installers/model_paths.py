"""Shared on-disk layout for installed models.

All backend installers write into one tree:

    ~/models/<backend>/<family>/<manifest_id>/<filename>

Examples:
    ~/models/rk-llama.cpp/gemma/gemma-4-e2b-gguf/gemma-4-E2B-it-Q4_K_M.gguf
    ~/models/llama-cpp/qwen3.5/qwen3.5-9b/qwen3.5-9b-Q4_K_M.gguf

Why a single tree:
- The user can browse one place and see everything they have.
- Workers can rsync a manifest dir directly across the cluster and the
  receiving end mounts the exact same path layout.
- The Models app can group by family and surface size/cleanup actions
  uniformly without each backend reinventing its layout.

Ollama is intentionally not migrated here — it manages its own blob
store (~/.ollama/models) and reading from a foreign tree is a separate
discoverability concern handled in routes/models.py.
"""
from __future__ import annotations

import os
import re
from pathlib import Path
from urllib.parse import urlparse


def _default_models_root() -> Path:
    # tinyagentos/installers/model_paths.py -> parents[2] is the install root
    return Path(__file__).parents[2] / "models"


def models_root() -> Path:
    """The home root: where NEW model downloads land.

    Precedence: ``TAOS_MODELS_ROOT`` (tests, alternate filesystems), then the
    stored home set through the storage API (re-read live, no restart), then
    the install-relative default.

    The default is derived from where this file is installed (not
    $HOME) so it works regardless of install location — /opt/tinyagentos,
    /opt/taos, or anywhere else — and doesn't break if the service
    account's HOME points somewhere unexpected.
    """
    override = os.environ.get("TAOS_MODELS_ROOT")
    if override:
        return Path(override)
    from tinyagentos.storage import homes

    # A damaged storage-homes file must not stop the controller from starting or
    # break reads: this is a READ path, so fall back to the install default instead
    # of raising. Writes refuse separately via ``homes.fault()`` (set-home,
    # downloads), so nothing lands on the system disk silently while the file is
    # damaged.
    try:
        return homes.home_for("models") or _default_models_root()
    except homes.HomesFileError:
        return _default_models_root()


def model_roots() -> list[Path]:
    """Every root that may hold installed models, home first.

    READ sites use this (or ``resolve_backend_model_dir``) so models installed
    before the home moved still resolve; WRITE sites keep using
    ``models_root()`` / ``backend_model_dir()``.

    Like ``models_root()``, a damaged storage-homes file must not stop reads:
    the extra roots come from the stored file, so when it cannot be read the
    listing falls back to the install default instead of raising.
    """
    from tinyagentos.storage import homes

    try:
        extra_roots = homes.roots_for("models")
    except homes.HomesFileError:
        extra_roots = []
    roots = [models_root(), *extra_roots]
    seen: set[str] = set()
    return [r for r in roots if not (str(r) in seen or seen.add(str(r)))]


_FAMILY_FALLBACK = "uncategorised"


def family_from_manifest(manifest_or_id: object) -> str:
    """Pick the family directory name for a manifest.

    Resolution order:

    1. Explicit ``family`` field on the manifest (preferred — gives
       maintainers full control for cases like ``paligemma-2`` that
       should arguably nest under ``gemma``).
    2. First dash-separated token of the manifest id, lowercased. We
       deliberately keep version numbers as part of the family token
       (``qwen3.5-9b`` -> ``qwen3.5``, ``llama-3.2-1b`` -> ``llama``)
       because the literal first token is deterministic and easy to
       reason about — set ``family:`` explicitly when you want to merge
       e.g. qwen / qwen2 / qwen3 under one bucket.
    3. ``uncategorised`` if everything else falls through (defensive —
       shouldn't happen with well-formed manifest ids).
    """
    explicit = None
    manifest_id = ""
    if isinstance(manifest_or_id, str):
        manifest_id = manifest_or_id
    else:
        explicit = getattr(manifest_or_id, "family", None) or (
            manifest_or_id.get("family") if isinstance(manifest_or_id, dict) else None
        )
        manifest_id = (
            getattr(manifest_or_id, "id", None)
            or (manifest_or_id.get("id") if isinstance(manifest_or_id, dict) else "")
            or ""
        )
    if explicit:
        return str(explicit).lower()
    first_token = (manifest_id or "").split("-", 1)[0].strip().lower()
    return first_token or _FAMILY_FALLBACK


def existing_subdir(name: str) -> Path:
    """``<root>/<name>`` for the first models root that already has that folder,
    else under the home. Keeps a folder with its data after the home moves."""
    for root in model_roots():
        if (root / name).is_dir():
            return root / name
    return models_root() / name


def scan_roots(primary: Path, snapshot: object | None = None) -> list[Path]:
    """Roots a listing walks: the legacy ``primary`` dir, the startup snapshot
    of the layout root if it differs, then every live models root (deduped)."""
    roots = [primary]
    for extra in (snapshot, *model_roots()):
        if extra is not None and Path(extra) not in roots:
            roots.append(Path(extra))
    return roots


def backend_model_dir(backend_id: str, manifest_or_id: object) -> Path:
    """Resolved directory for a specific (backend, manifest) install.

    Caller is responsible for mkdir-ing this — the helper is a pure path
    builder so tests don't need a real filesystem.
    """
    family = family_from_manifest(manifest_or_id)
    manifest_id = (
        manifest_or_id
        if isinstance(manifest_or_id, str)
        else (
            getattr(manifest_or_id, "id", None)
            or (manifest_or_id.get("id") if isinstance(manifest_or_id, dict) else "")
            or ""
        )
    )
    if not manifest_id:
        raise ValueError("backend_model_dir: manifest_or_id has no id")
    return models_root() / backend_id / family / manifest_id


def resolve_backend_model_dir(backend_id: str, manifest_or_id: object) -> Path:
    """Where an installed (backend, manifest) lives: the first root that has it,
    else the path a new install would use (under the home root)."""
    wanted = backend_model_dir(backend_id, manifest_or_id)
    rel = wanted.relative_to(models_root())
    for root in model_roots():
        if (root / rel).exists():
            return root / rel
    return wanted


def find_installed(backend_id: str, manifest_or_id: object, filename: str) -> Path | None:
    """This exact file in any models root (home first), else None."""
    rel = backend_model_dir(backend_id, manifest_or_id).relative_to(models_root()) / filename
    return next((root / rel for root in model_roots() if (root / rel).exists()), None)


_FILENAME_BAD = re.compile(r"[^A-Za-z0-9._+\-]")


def filename_from_url(url: str, fallback: str) -> str:
    """Pull the basename from a download URL, falling back when the URL
    is opaque (query strings, redirects to opaque CDN paths, etc.).
    """
    if url:
        try:
            path = urlparse(url).path
            base = path.rsplit("/", 1)[-1]
            base = _FILENAME_BAD.sub("_", base)
            if base and "." in base:
                return base
        except Exception:  # noqa: BLE001 — pure best-effort parse
            pass
    return fallback
