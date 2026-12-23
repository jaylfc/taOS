"""Pinned model weights: download, resume, verify.

The service runs exactly one pinned artifact per model. The URL and
sha256 in the pin are the contract: weights download to a `.part`
file (resumed with an HTTP Range request when a partial download
exists) and the sha256 is verified before the file is moved into
place, so a truncated or substituted download is never loaded.
"""

from __future__ import annotations

import hashlib
import urllib.request
from dataclasses import dataclass
from pathlib import Path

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


# LaMa (big-lama) ONNX export by Carve. The licence was re-checked
# against the model card (cardData.license = apache-2.0) on
# 2026-12-23, when this pin was written; the sha256 is the Hugging
# Face LFS object id for lama_fp32.onnx at that date.
LAMA = WeightsFile(
    filename="lama_fp32.onnx",
    url="https://huggingface.co/Carve/LaMa-ONNX/resolve/main/lama_fp32.onnx",
    sha256="1faef5301d78db7dda502fe59966957ec4b79dd64e16f03ed96913c7a4eb68d6",
    size=208_044_816,
    license="Apache-2.0",
    license_class="permissive",
)

_CHUNK = 1024 * 1024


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
    return path.is_file() and path.stat().st_size == weights.size


def _download(url: str, part_path: Path) -> None:
    existing = part_path.stat().st_size if part_path.exists() else 0
    request = urllib.request.Request(url)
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


def ensure_weights(settings: Settings, weights: WeightsFile | None = None) -> Path:
    """Return the verified local weights file, downloading if needed.

    The sha256 is always checked before this returns, so a caller can
    load whatever path it gets back.
    """
    weights = LAMA if weights is None else weights
    target = weights_path(settings, weights)
    if target.is_file():
        if verify_file(target, weights.sha256):
            return target
        target.unlink()  # Corrupt or substituted: fetch a fresh copy.
    settings.model_dir.mkdir(parents=True, exist_ok=True)
    part = target.with_name(target.name + ".part")
    try:
        _download(weights.url, part)
    except OSError as exc:
        raise WeightsError(f"could not download {weights.filename}: {exc}") from exc
    if not verify_file(part, weights.sha256):
        part.unlink(missing_ok=True)
        raise WeightsError(f"sha256 mismatch for {weights.filename} after download; refusing to load it")
    part.replace(target)
    return target
