# tinyagentos/routes/model_download.py
#
# The background-download endpoints for models, split out of routes/models.py
# to keep that router module under its file-size baseline (pure code move; no
# behaviour change). The route decorators live here; routes/models.py keeps the
# thin endpoint shells that delegate to the helpers below so the public module
# surface is unchanged.
from __future__ import annotations

import asyncio
import logging

from fastapi import Request
from fastapi.responses import JSONResponse

from tinyagentos import license_gate
from tinyagentos.installers.model_paths import models_root
from tinyagentos.storage import connected

logger = logging.getLogger(__name__)


def _estimated_vram_mb(variant: dict) -> int:
    """VRAM floor for the pull TOCTOU gate (#1706 / #1766).

    Every rkllm variant in the catalog has variant-level ``min_ram_mb: 0``;
    the real requirement (e.g. 2048) lives under
    ``requires.backends[].min_ram_mb``. Take the max across required
    backends, falling back to the variant-level key.
    """
    backend_reqs = (variant.get("requires") or {}).get("backends") or []
    candidates = [
        int(b.get("min_ram_mb", 0) or 0)
        for b in backend_reqs
        if isinstance(b, dict)
    ]
    candidates.append(int(variant.get("min_ram_mb", 0) or 0))
    return max(candidates) if candidates else 0


async def start_download(
    request: Request,
    body,
    *,
    registry,
    download_manager,
):
    """Start a background download for one model variant.

    Returns a JSON response dict. The caller (routes/models.py) owns the HTTP
    layer; this helper owns the variant resolution, the licence gate, the VRAM
    reservation and the three install/download paths.
    """
    manifest = registry.get(body.app_id)
    if not manifest or manifest.type != "model":
        return JSONResponse({"error": f"Model '{body.app_id}' not found"}, status_code=404)

    variant = next((v for v in manifest.variants if v["id"] == body.variant_id), None)
    if not variant:
        return JSONResponse({"error": f"Variant '{body.variant_id}' not found"}, status_code=404)

    refused = await license_gate.enforce(
        request, manifest, {"accepted": body.accepted, "country": body.country},
    )
    if refused is not None:
        return refused

    url = variant.get("download_url", "")
    if not url:
        return JSONResponse({"error": "No download URL for variant"}, status_code=400)

    download_id = f"{body.app_id}-{body.variant_id}"
    dm = download_manager

    # Variants that declare requires.backends: [{id: rkllama, ...}] must be
    # installed through rkllama's own /api/pull so the weight is registered
    # with the running rkllama server (and shows up in its /api/tags). A raw
    # HTTP download to disk here would leave the file invisible to rkllama --
    # it never loads, so it can neither be selected as an agent model nor
    # deployed (see #1599 / #1600).
    backend_deps = (variant.get("requires") or {}).get("backends") or []
    backend_ids = {b.get("id") for b in backend_deps if isinstance(b, dict)}
    if "rkllama" in backend_ids:
        return await _start_rkllama(
            request, registry, dm, body, variant, download_id, download_manager,
        )

    # Variants that declare multi_file: true must be installed through
    # HFMultiInstaller so the full shard set is fetched from the HF repo.
    # Routing them through the generic single-file download path would only
    # pull the shard named in download_url and then fail the metadata hash
    # check (file_set_hash is not a content SHA256).
    if variant.get("multi_file") is True:
        from tinyagentos.installers.hf_multi_installer import HFMultiInstaller

        async def _install_and_record(on_progress):
            return await HFMultiInstaller().install(
                body.app_id, {}, variant=variant, on_progress=on_progress
            )

        dm.start_installer_task(download_id, _install_and_record)
        return {
            "status": "started",
            "download_id": download_id,
            "app_id": body.app_id,
            "variant_id": body.variant_id,
        }

    # A single-file download lands in the chosen home (models_root(), read
    # live), behind the same "drive is connected" check every other writer
    # uses -- not the legacy data/models folder that _models_dir() still
    # returns for LISTING. The old folder stays listed. A damaged
    # storage-homes file refuses writes rather than sending the download to
    # the silent system-disk fallback.
    from tinyagentos.storage import homes

    broken = homes.fault()
    if broken is not None:
        return JSONResponse({"error": broken}, status_code=409)
    dest_root = models_root()
    try:
        await asyncio.to_thread(connected.require, dest_root)
    except connected.DriveNotConnected as exc:
        return JSONResponse({"error": str(exc)}, status_code=409)
    fmt = variant.get("format", "bin")
    filename = f"{body.app_id}-{body.variant_id}.{fmt}"
    dest = dest_root / filename
    # Hybrid download: DownloadManager tries the torrent swarm first if the
    # variant declares a magnet URI and the catalog publisher has marked its
    # licence as allowing redistribution. Failures fall back transparently to
    # HTTP -- the user never has to know which transport ran.
    dm.start_download(
        download_id=download_id,
        url=url,
        dest=dest,
        expected_sha256=variant.get("sha256"),
        magnet=variant.get("magnet"),
        license_allows_redistribution=bool(
            variant.get("license_allows_redistribution", False)
        ),
    )

    return {
        "status": "started",
        "download_id": download_id,
        "app_id": body.app_id,
        "variant_id": body.variant_id,
    }


async def _start_rkllama(
    request: Request,
    registry,
    dm,
    body,
    variant: dict,
    download_id: str,
    download_manager,
):
    """Install an rkllama-backed variant through rkllama's own /api/pull.

    The atomic VRAM check-and-reserve (TOCTOU fix, taOS #1706) happens here:
    two concurrent pulls could otherwise both pass the VRAM check and OOM.
    """
    from tinyagentos.installers.rkllama_installer import (
        RkllamaInstaller,
        resolve_rkllama_url,
    )

    installer = RkllamaInstaller(rkllama_url=resolve_rkllama_url(None))
    catalog = getattr(request.app.state, "backend_catalog", None)

    # TODO(#1725): replace min_ram_mb heuristic with a real per-model VRAM
    # estimate.  On CUDA GGUF the host-RAM floor over-reserves and causes
    # occasional false 503s in multi-model setups.
    estimated_vram = _estimated_vram_mb(variant)
    vram_mgr = getattr(request.app.state, "vram_reservation", None)
    reservation = None
    if vram_mgr is not None and estimated_vram > 0:
        reservation = await vram_mgr.reserve(
            estimated_vram, caller=f"rkllama-pull:{body.app_id}",
        )
        if reservation is None:
            effective_free, _total = vram_mgr.available_vram()
            return JSONResponse(
                {
                    "error": (
                        f"Insufficient VRAM: need ~{estimated_vram} MiB, "
                        f"have {effective_free} MiB available. "
                        f"Try a smaller model or free VRAM first."
                    ),
                },
                status_code=503,
            )

    async def _install_and_record(on_progress):
        try:
            result = await installer.install(
                body.app_id, {}, variant=variant, on_progress=on_progress
            )
            if result.get("success"):
                # rkllama pulls the weight into its own model store, not
                # models_dir, so the disk scan in list_models() never sees it.
                # Record the install as a registry breadcrumb (corroborated by
                # live-backend evidence, see _model_to_dict) and force an
                # immediate catalog refresh so the newly pulled model shows up
                # in all_models() right away instead of waiting for the next
                # poll tick.
                try:
                    registry.mark_installed(
                        body.app_id, variant.get("id") or "latest", state="installed"
                    )
                except Exception:
                    logger.warning(
                        "Failed to record rkllama install for %s in registry",
                        body.app_id, exc_info=True,
                    )
                if catalog is not None:
                    try:
                        await catalog.refresh()
                    except Exception:
                        logger.warning(
                            "Backend catalog refresh after rkllama install failed for %s",
                            body.app_id, exc_info=True,
                        )
            return result
        finally:
            if vram_mgr is not None and reservation is not None:
                vram_mgr.release(reservation.reservation_id)

    dm.start_installer_task(download_id, _install_and_record)
    return {
        "status": "started",
        "download_id": download_id,
        "app_id": body.app_id,
        "variant_id": body.variant_id,
    }