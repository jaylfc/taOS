# tinyagentos/display_gpu.py
"""Display GPU resolver — which GPU drives the primary display.

Reads DRM sysfs (overridable via ``TAOS_DISPLAY_SYSFS_ROOT`` for tests) and
resolves the display GPU: ``auto`` = the card whose connector is active,
else the PCI id saved in ``/etc/taos/gpu.conf`` (DISPLAY_GPU).

The setting is stored by stable PCI id (not by renderD number, which can
change across boots), so ``set <pci-id>`` survives renderD renumbering.

The AI reservation (NVIDIA cards reserved for AI on the owner's machine) is a
separate per-GPU policy: a reserved GPU is not offered for the desktop unless
the person overrides it.  That policy lives in the stream engine config
(``/etc/taos/stream.json``, ``reserved_gpus``) and is read here only to flag
reserved GPUs in the settings list — it never changes the display resolution.
"""

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass, field
from pathlib import Path

_VENDOR_NAMES = {"0x8086": "Intel", "0x1002": "AMD", "0x10de": "NVIDIA"}
_DISPLAY_CLASS_RE = re.compile(r"^0x03")
_AMD_INTEGRATED_PCI_RE = re.compile(r"....:00:")


@dataclass
class Gpu:
    """One GPU as seen from DRM/sysfs."""

    pci: str
    vendor: str
    driver: str
    kind: str  # "integrated" | "discrete"
    boot_vga: bool
    connectors: list[str] = field(default_factory=list)  # connected connector names
    card: str | None = None  # "cardN" or None
    render_node: str | None = None  # /dev/dri/renderD*N or None
    vram_mb: int = 0

    @property
    def reserved(self) -> bool:
        """True when this GPU is reserved for AI (per-GPU stream policy)."""
        return is_reserved(self.pci)

    def as_dict(self) -> dict:
        return {
            "pci": self.pci,
            "vendor": self.vendor,
            "driver": self.driver,
            "kind": self.kind,
            "boot_vga": self.boot_vga,
            "connected": list(self.connectors),
            "card": self.card,
            "render_node": self.render_node,
            "vram_mb": self.vram_mb,
            "reserved": self.reserved,
        }


def _sysfs_root() -> Path:
    return Path(os.environ.get("TAOS_DISPLAY_SYSFS_ROOT", "/sys"))


def _etc_root() -> Path:
    return Path(os.environ.get("TAOS_DISPLAY_ETC_ROOT", "/etc"))


def _conf_path() -> Path:
    return _etc_root() / "taos" / "gpu.conf"


def _read_text(path: Path) -> str:
    try:
        return path.read_text(errors="replace").strip()
    except OSError:
        return ""


def _driver_of(dev: Path) -> str:
    link = dev / "driver"
    if link.is_symlink():
        try:
            return link.resolve().name
        except OSError:
            pass
    return "none"


def _same_device(a: Path, b: Path) -> bool:
    try:
        return a.resolve() == b.resolve()
    except OSError:
        return False


def _render_node_for_card(sysfs_root: Path, card_name: str, dev: Path) -> str | None:
    """Find the renderD node on the same PCI device as *card*."""
    drm = sysfs_root / "class" / "drm"
    if not drm.exists():
        return None
    for r in sorted(drm.glob("renderD*")):
        try:
            if int(r.name[7:]):
                pass
        except ValueError:
            continue
        if _same_device(r / "device", dev):
            return f"/dev/dri/{r.name}"
    return None


def _connectors_for_card(sysfs_root: Path, card_name: str) -> list[str]:
    """Connected connector names for *card* (cardN-<connector>)."""
    drm = sysfs_root / "class" / "drm"
    if not drm.exists():
        return []
    prefix = card_name + "-"
    out: list[str] = []
    for c in sorted(drm.glob(prefix + "*")):
        if _read_text(c / "status") == "connected":
            out.append(c.name[len(prefix):])
    return out


def _vendor_name(vid: str) -> str:
    return _VENDOR_NAMES.get(vid, vid)


def _kind_for(vendor: str, boot_vga: bool, pci: str) -> str:
    if vendor == "Intel":
        return "integrated"
    if vendor == "AMD" and boot_vga and _AMD_INTEGRATED_PCI_RE.match(pci):
        return "integrated"
    return "discrete"


def detect_gpus(sysfs_root: Path | None = None) -> list[Gpu]:
    """Detect all GPUs from sysfs, ordered by PCI address.

    Pass 1 walks PCI display-class devices (class 0x03xxxx), so a card with no
    driver bound (and so no class/drm node) is still listed.  Pass 2 adds
    non-PCI GPUs (ARM/platform boards) found only through class/drm.
    """
    root = sysfs_root or _sysfs_root()
    gpus: list[Gpu] = []
    seen: set[str] = set()

    def add(pci: str, vendor: str, driver: str, kind: str, boot: bool,
            connectors: list[str], card: str | None,
            render_node: str | None, vram_mb: int = 0) -> None:
        if pci in seen:
            return
        seen.add(pci)
        gpus.append(Gpu(pci=pci, vendor=vendor, driver=driver, kind=kind,
                        boot_vga=boot, connectors=connectors, card=card,
                        render_node=render_node, vram_mb=vram_mb))

    # Pass 1: PCI display-class devices.
    bus = root / "bus" / "pci" / "devices"
    if bus.exists():
        for dev in sorted(bus.iterdir(), key=lambda p: p.name):
            pci = dev.name
            cls = _read_text(dev / "class")
            if not _DISPLAY_CLASS_RE.match(cls):
                continue
            vid = _read_text(dev / "vendor")
            vendor = _vendor_name(vid)
            driver = _driver_of(dev)
            boot = _read_text(dev / "boot_vga") == "1"
            kind = _kind_for(vendor, boot, pci)
            connectors: list[str] = []
            card_name: str | None = None
            render_node: str | None = None
            drm_dir = dev / "drm"
            if drm_dir.exists():
                for card in sorted(drm_dir.glob("card[0-9]*")):
                    name = card.name
                    if "-" in name:
                        continue
                    card_name = name
                    connectors = _connectors_for_card(root, name)
                    render_node = _render_node_for_card(root, name, dev)
                    break
            add(pci, vendor, driver, kind, boot, connectors, card_name, render_node)

    # Pass 2: non-PCI DRM cards (platform / ARM boards).
    drm = root / "class" / "drm"
    if drm.exists():
        for card in sorted(drm.glob("card[0-9]*")):
            name = card.name
            if "-" in name:
                continue
            dev = card / "device"
            if not dev.exists():
                continue
            try:
                pci = dev.resolve().name
            except OSError:
                pci = "platform"
            if pci in seen:
                continue
            vendor = "platform"
            driver = _driver_of(dev)
            connectors = _connectors_for_card(root, name)
            render_node = _render_node_for_card(root, name, dev)
            add(pci, vendor, driver, "integrated", False, connectors, name, render_node)

    gpus.sort(key=lambda g: g.pci)
    return gpus


def read_policy() -> str:
    """Read DISPLAY_GPU from gpu.conf, defaulting to ``auto``."""
    path = _conf_path()
    if not path.is_file():
        return "auto"
    for line in _read_text(path).splitlines():
        if line.startswith("DISPLAY_GPU="):
            value = line.split("=", 1)[1].strip()
            return value or "auto"
    return "auto"


def write_policy(value: str) -> None:
    """Write DISPLAY_GPU to gpu.conf, preserving any other keys.

    An empty value removes the key (falls back to auto).
    """
    path = _conf_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = _read_text(path).splitlines() if path.is_file() else []
    out: list[str] = []
    found = False
    for line in lines:
        if line.startswith("DISPLAY_GPU="):
            if value:
                out.append(f"DISPLAY_GPU={value}")
            found = True
        else:
            out.append(line)
    if not found and value:
        out.append(f"DISPLAY_GPU={value}")
    path.write_text("\n".join(out) + ("\n" if out else ""))


def resolve(sysfs_root: Path | None = None, policy: str | None = None) -> Gpu | None:
    """Resolve the display GPU.

    *policy* defaults to the saved DISPLAY_GPU (or ``auto``).  When not
    ``auto``, the GPU with that PCI id is returned (None when not found).
    When ``auto``, the first integrated GPU with a connected connector wins,
    falling back to any integrated, then boot_vga, then the first GPU with a
    driver bound.  Never a GPU with no driver (it cannot drive a screen).
    """
    root = sysfs_root or _sysfs_root()
    gpus = detect_gpus(root)
    if not gpus:
        return None
    pol = policy if policy is not None else read_policy()
    if pol != "auto":
        for g in gpus:
            if g.pci == pol:
                return g
        return None
    # auto: (1) integrated with a connected connector, (2) any integrated,
    # (3) boot_vga GPU, (4) first GPU with a driver.
    for rule in ("conn", "integrated", "boot", "first"):
        for g in gpus:
            if g.driver == "none":
                continue
            if rule == "conn" and g.kind == "integrated" and g.connectors:
                return g
            if rule == "integrated" and g.kind == "integrated":
                return g
            if rule == "boot" and g.boot_vga:
                return g
            if rule == "first":
                return g
    return None


def render_node(sysfs_root: Path | None = None, policy: str | None = None) -> str | None:
    """Return the render node (/dev/dri/renderD*N) of the display GPU, or None."""
    g = resolve(sysfs_root, policy)
    return g.render_node if g else None


def list_gpus(sysfs_root: Path | None = None, policy: str | None = None) -> list[dict]:
    """Return every GPU as a dict, with ``display`` True for the resolved one."""
    root = sysfs_root or _sysfs_root()
    gpus = detect_gpus(root)
    chosen = resolve(root, policy)
    chosen_pci = chosen.pci if chosen else None
    return [
        {**g.as_dict(), "display": g.pci == chosen_pci} for g in gpus
    ]


_STREAM_CONFIG = Path(os.environ.get("TAOS_STREAM_CONFIG", "/etc/taos/stream.json"))


def is_reserved(pci: str) -> bool:
    """True when *pci* is reserved for AI (per-GPU stream policy).

    Reads ``reserved_gpus`` from the stream engine config.  Entries are PCI
    addresses or renderD node paths; a PCI matches by exact string.  A missing
    or unreadable config means nothing is reserved — fail open, never hide a
    GPU silently.
    """
    if not _STREAM_CONFIG.is_file():
        return False
    try:
        data = json.loads(_STREAM_CONFIG.read_text())
    except (OSError, ValueError):
        return False
    reserved = data.get("reserved_gpus", []) if isinstance(data, dict) else []
    return any(isinstance(r, str) and r == pci for r in reserved)
