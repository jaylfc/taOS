"""Pinned model weights: download, resume, verify.

The service runs exactly one pinned artifact per model. The URL and
sha256 in the pin are the contract: weights download to a `.part`
file (resumed with an HTTP Range request when a partial download
exists) and the sha256 is verified before the file is moved into
place, so a truncated or substituted download is never loaded.
"""

from __future__ import annotations

import hashlib
import os
import urllib.error
import urllib.request
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

try:
    import fcntl
except ImportError:  # pragma: no cover - the service targets Linux
    fcntl = None  # type: ignore[assignment]

from .config import Settings


class WeightsError(RuntimeError):
    """Raised when weights cannot be fetched or fail verification."""


@dataclass(frozen=True)
class WeightsFile:
    filename: str
    url: str
    sha256: str
    size: int
    license: str
    license_class: str
    # Bundled weights ship inside the service package (the upscale
    # model, part 3 of #4491): ensure_weights copies them out of the
    # package after the same sha256 check a download gets, and never
    # touches the network. For a bundled pin, `url` records where the
    # artifact came from (provenance), not a download source.
    bundled: bool = False


# LaMa (big-lama) ONNX export by Carve. The licence was re-checked
# against the model card (cardData.license = apache-2.0) on
# 2026-12-23, when this pin was written; the sha256 is the Hugging
# Face LFS object id for lama_fp32.onnx at that date. The URL pins
# the model repo's commit id (not resolve/main), so an upstream file
# change cannot break new installs via a hash refusal.
LAMA = WeightsFile(
    filename="lama_fp32.onnx",
    url=(
        "https://huggingface.co/Carve/LaMa-ONNX/resolve/"
        "c3c0c9e468934d62e79c329e35d82dd09ff8c444/lama_fp32.onnx"
    ),
    sha256="1faef5301d78db7dda502fe59966957ec4b79dd64e16f03ed96913c7a4eb68d6",
    size=208_044_816,
    license="Apache-2.0",
    license_class="permissive",
)

# U2-Net (background removal), part 3 of #4491. The trained weights are
# the U-2-Net project's own release (the project's LICENSE is Apache-2.0,
# re-checked on 2026-12-30); the ONNX artifact is the one the rembg
# project distributes from its v0.0.0 release, the canonical ONNX form
# of those weights. The URL pins that release tag and the sha256 below
# is the contract: it was computed from the downloaded artifact on
# 2026-12-30 and cross-checked against the md5 the ecosystem publishes
# for this file (60024c5c889badc19c04ad937298a77b).
U2NET = WeightsFile(
    filename="u2net.onnx",
    url=(
        "https://github.com/danielgatis/rembg/releases/download/"
        "v0.0.0/u2net.onnx"
    ),
    sha256="8d10d2f3bb75ae3b6d527c77944fc5e7dcd94b29809d47a739a7a728a912b491",
    size=175_997_641,
    license="Apache-2.0",
    license_class="permissive",
)

# realesr-general-x4v3 (upscale), part 3 of #4491. Real-ESRGAN is
# BSD-3-Clause (LICENSE in the project repo, re-checked 2026-12-30).
# Per the 2026-12-09 engine decision for this issue, the ONNX was
# exported from the official release weights by the pinned build step
# in tools/export_realesr_onnx.py (torch 2.16.0+cpu; the input .pth is
# sha256 8dc7edb9ac80...e96292, 4,885,111 bytes, from the v0.2.5.0
# release URL recorded in that script) -- not taken from a community
# upload. The export was verified against the torch model (max abs
# diff < 5e-6) and is bundled with the service: it is 4.9 MB, and
# bundling keeps installs offline-capable. The sha256 below is the
# export's own, computed 2026-12-30; moving the artifact to a
# taOS-controlled model repo later is a URL change with the same
# sha256.
REALESR = WeightsFile(
    filename="realesr-general-x4v3.onnx",
    url=(
        "https://github.com/xinntao/Real-ESRGAN/releases/download/"
        "v0.2.5.0/realesr-general-x4v3.pth"
    ),
    sha256="ef73faefb8aa8c2ed0e07d3f087fc6270e153acaa3df7df2eb81d4cec628d257",
    size=4_866_418,
    license="BSD-3-Clause",
    license_class="permissive",
    bundled=True,
)

_CHUNK = 1024 * 1024

_BUNDLED_DIR = Path(__file__).resolve().parent / "bundled"


def bundled_weights_path(weights: WeightsFile) -> Path:
    """Where a bundled weights file ships inside the package."""
    return _BUNDLED_DIR / weights.filename


def weights_path(settings: Settings, weights: WeightsFile | None = None) -> Path:
    weights = LAMA if weights is None else weights
    return settings.model_dir / weights.filename


def verify_file(path: Path, sha256: str) -> bool:
    """True only if the file exists and hashes to the pinned sha256."""
    if not path.is_file():
        return False
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(_CHUNK), b""):
            digest.update(chunk)
    return digest.hexdigest() == sha256


def weights_present(settings: Settings, weights: WeightsFile | None = None) -> bool:
    """Cheap presence check (exists, right size) for /health and /v1/models.

    Full sha256 verification happens in ensure_weights() before a
    session is created; hashing 208 MB on every health probe would be
    wasteful.
    """
    weights = LAMA if weights is None else weights
    path = weights_path(settings, weights)
    if path.is_file() and path.stat().st_size == weights.size:
        return True
    if weights.bundled:
        # Bundled weights are really there if the package carries
        # them: ensure_weights materialises the local copy offline,
        # so the model is servable without a download.
        bundled = bundled_weights_path(weights)
        return bundled.is_file() and bundled.stat().st_size == weights.size
    return False


@contextmanager
def _weights_lock(settings: Settings, weights: WeightsFile):
    """Serialise publication of one weights file across processes.

    Two processes fetching the same artifact would otherwise write
    the same .part file concurrently and could publish bytes the
    other writer then changes. The lock is per file: the startup
    background fetch of one model must not block another model whose
    weights are already cached (an erase cannot wait minutes behind
    an unrelated download). The lock file lives beside the weights;
    on platforms without fcntl this degrades to the in-process lock
    the engine already holds.
    """
    if fcntl is None:
        yield
        return
    lock_path = settings.model_dir / f".weights-{weights.filename}.lock"
    with lock_path.open("a+b") as lock_file:
        fcntl.flock(lock_file, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(lock_file, fcntl.LOCK_UN)


def _download_once(weights: WeightsFile, part_path: Path, existing: int) -> None:
    request = urllib.request.Request(weights.url)
    if existing:
        request.add_header("Range", f"bytes={existing}-")
    with urllib.request.urlopen(request, timeout=120) as response:
        status = getattr(response, "status", 200)
        if existing and status != 206:
            # The server ignored the Range request; start over.
            existing = 0
        with part_path.open("ab" if existing else "wb") as fh:
            while chunk := response.read(_CHUNK):
                fh.write(chunk)


def _download(weights: WeightsFile, part_path: Path) -> None:
    existing = part_path.stat().st_size if part_path.exists() else 0
    if existing == weights.size:
        # A previous process finished the download but stopped before
        # publication; ensure_weights verifies and promotes this file
        # instead of asking the server for bytes past its end.
        return
    if existing > weights.size:
        # Longer than the pinned artifact: it can never verify.
        part_path.unlink()
        existing = 0
    try:
        _download_once(weights, part_path, existing)
    except urllib.error.HTTPError as exc:
        if exc.code != 416:
            raise
        # The range was refused (typically a stale .part). If the
        # partial is not exactly the pinned size, drop it and restart
        # the download from the beginning, once.
        if part_path.exists() and part_path.stat().st_size == weights.size:
            return
        part_path.unlink(missing_ok=True)
        _download_once(weights, part_path, 0)


def _publish(part: Path, target: Path) -> None:
    """Move a verified .part into place, durably.

    Flush the file before the rename and the directory after it, so a
    power loss cannot leave a same-size but damaged file at the
    published path.
    """
    with part.open("r+b") as fh:
        os.fsync(fh.fileno())
    part.replace(target)
    dir_fd = os.open(target.parent, os.O_RDONLY)
    try:
        os.fsync(dir_fd)
    finally:
        os.close(dir_fd)


def ensure_weights(settings: Settings, weights: WeightsFile | None = None) -> Path:
    """Return the verified local weights file, downloading if needed.

    The sha256 is always checked before this returns, so a caller can
    load whatever path it gets back.
    """
    weights = LAMA if weights is None else weights
    target = weights_path(settings, weights)
    settings.model_dir.mkdir(parents=True, exist_ok=True)
    with _weights_lock(settings, weights):
        if target.is_file():
            if verify_file(target, weights.sha256):
                return target
            target.unlink()  # Corrupt or substituted: fetch a fresh copy.
        part = target.with_name(target.name + ".part")
        if weights.bundled:
            bundled = bundled_weights_path(weights)
            if not bundled.is_file():
                raise WeightsError(
                    f"bundled weights {weights.filename} are missing from the "
                    "service package; the install is incomplete"
                )
            part.write_bytes(bundled.read_bytes())
            if not verify_file(part, weights.sha256):
                part.unlink(missing_ok=True)
                raise WeightsError(
                    f"sha256 mismatch for bundled {weights.filename}; "
                    "refusing to load it"
                )
            _publish(part, target)
            return target
        if part.is_file() and part.stat().st_size == weights.size:
            # Recover a completed download left behind by a process
            # that stopped before publication: verify and promote it
            # without touching the network.
            if verify_file(part, weights.sha256):
                _publish(part, target)
                return target
            part.unlink()  # Complete size, wrong bytes: fetch fresh.
        try:
            _download(weights, part)
        except OSError as exc:
            raise WeightsError(f"could not download {weights.filename}: {exc}") from exc
        if not verify_file(part, weights.sha256):
            part.unlink(missing_ok=True)
            raise WeightsError(
                f"sha256 mismatch for {weights.filename} after download; refusing to load it"
            )
        _publish(part, target)
        return target
