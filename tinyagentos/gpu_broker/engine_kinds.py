"""The kinds of engine the graphics queue can drive: one entry per kind.

A new kind is one entry here plus its adapter. ``registry.py``,
``queue_config.py``, ``subjects.py`` and ``service.py`` read this table and name
no kind themselves. ``gpu_placement.KINDS`` is something else: what a placement
can be set on (app, engine, model).
"""
from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from tinyagentos.gpu_broker.registry import EngineSpec

# (secret name, what it is for) -> the token; raises when the secret is not set
TokenReader = Callable[[str | None, str], Awaitable[str]]


@dataclass(frozen=True)
class EngineKind:
    name: str
    runs_images: bool  # can run an image job
    url_is_ctl: bool   # its url IS an engine-ctl sidecar (unload, load, status)
    build: Callable[[EngineSpec, TokenReader], Awaitable[Any]]  # the adapter for one engine
    runs_renders: bool = False  # can run a render job; it holds nothing between jobs


# The adapters are imported inside the builders: adapters.py imports registry.py, which imports this module.


async def _build_strata(spec: EngineSpec, token: TokenReader):
    from tinyagentos.gpu_broker.adapters import StrataCtlAdapter

    return StrataCtlAdapter(spec, await token(spec.token_secret, f"engine {spec.name}"))


async def _build_comfyui(spec: EngineSpec, token: TokenReader):
    from tinyagentos.gpu_broker.adapters import ComfyUIAdapter

    ctl_token = await token(spec.ctl_token_secret, f"comfy-ctl of {spec.name}") if spec.ctl_url else None
    return ComfyUIAdapter(spec, ctl_token=ctl_token)


async def _build_blender(spec: EngineSpec, token: TokenReader):
    from tinyagentos.gpu_broker.blender_adapter import BlenderCtlAdapter

    return BlenderCtlAdapter(spec, await token(spec.token_secret, f"engine {spec.name}"))


ENGINE_KINDS: dict[str, EngineKind] = {k.name: k for k in (
    EngineKind("strata-ctl", runs_images=False, url_is_ctl=True, build=_build_strata),
    EngineKind("comfyui", runs_images=True, url_is_ctl=False, build=_build_comfyui),
    EngineKind("blender", runs_images=False, url_is_ctl=False, build=_build_blender, runs_renders=True),
)}


def runs_images(kind: str) -> bool:
    """Can an engine of this kind run an image job? False for a kind the table does not know."""
    entry = ENGINE_KINDS.get(kind)
    return entry is not None and entry.runs_images


def url_is_ctl(kind: str) -> bool:
    """Is the url of an engine of this kind its engine-ctl? False for a kind the table does not know."""
    entry = ENGINE_KINDS.get(kind)
    return entry is not None and entry.url_is_ctl


def runs_renders(kind: str) -> bool:
    """Can an engine of this kind run a render job? False for a kind the table does not know."""
    entry = ENGINE_KINDS.get(kind)
    return entry is not None and entry.runs_renders
