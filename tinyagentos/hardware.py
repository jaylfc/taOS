# tinyagentos/hardware.py
from __future__ import annotations

import json
import platform
import re
import shutil
import subprocess
from dataclasses import asdict, dataclass, field
from pathlib import Path


@dataclass
class CpuInfo:
    arch: str = ""
    model: str = ""
    cores: int = 0
    soc: str = ""


@dataclass
class NpuInfo:
    type: str = "none"      # rknpu | hailo | coral | qualcomm | none
    device: str = ""
    tops: int = 0
    cores: int = 0


@dataclass
class GpuInfo:
    type: str = "none"      # nvidia | amd | mali | intel | none
    model: str = ""
    vram_mb: int = 0
    vulkan: bool = False
    cuda: bool = False
    rocm: bool = False
    pci_address: str = ""


@dataclass
class DiskInfo:
    total_gb: int = 0
    free_gb: int = 0
    type: str = ""           # emmc | sd | nvme | ssd | hdd


@dataclass
class OsInfo:
    distro: str = ""
    version: str = ""
    kernel: str = ""


# Canonical RAM buckets covering the SBC / desktop / workstation range.
# Boards reserve a slice for kernel/GPU so kernel-reported ram_mb is always
# slightly below the marketed capacity (a "16 GB" Pi reports ~15.6 GB);
# floor-dividing produced an `arm-npu-15gb` tier that didn't match any
# catalog manifest using `arm-npu-16gb`. Snap to the closest bucket.
_CANONICAL_RAM_GB: tuple[int, ...] = (
    1, 2, 3, 4, 6, 8, 12, 16, 24, 32, 48, 64, 96, 128, 192, 256, 384, 512,
)


def _snap_ram_to_canonical_gb(ram_mb: int) -> int:
    """Map kernel-reported MB to the closest canonical bucket in GB.

    ``ram_mb <= 0`` returns 1 to keep `profile_id` parseable while signalling
    "unknown" via everything else (`cpu`, `npu.type=="none"`, etc.)."""
    if ram_mb <= 0:
        return 1
    actual_gb = ram_mb / 1024
    return min(_CANONICAL_RAM_GB, key=lambda b: abs(b - actual_gb))


@dataclass
class HardwareProfile:
    cpu: CpuInfo = field(default_factory=CpuInfo)
    ram_mb: int = 0
    npu: NpuInfo = field(default_factory=NpuInfo)
    gpu: GpuInfo = field(default_factory=GpuInfo)
    gpus: list[GpuInfo] = field(default_factory=list)
    disk: DiskInfo = field(default_factory=DiskInfo)
    os: OsInfo = field(default_factory=OsInfo)
    # True when running inside WSL, where ram_mb is the WSL VM cap (50% of the
    # Windows host by default) rather than the real machine RAM. mem_note carries
    # a user-facing explanation + how to raise it. ram_mb is left as-is (it IS
    # what the VM has); these only contextualize it so users are not confused.
    wsl: bool = False
    mem_note: str = ""
    # Device class: "mobile" for taOSmobile handsets, None otherwise.
    # Set from config key "device.class: mobile" or detected via kiosk unit presence.
    device_class: str | None = None

    @property
    def profile_id(self) -> str:
        # "arm64" is what platform.machine() returns on macOS / Apple Silicon;
        # without it an M1/M2 Mac was labelled x86 and missed the arm-* tiers.
        # Matches the arch mapping in cluster/capabilities.py.
        arch = "arm" if self.cpu.arch in ("aarch64", "armv7l", "arm64") else "x86"
        if self.npu.type != "none":
            accel = "npu"
        elif self.gpu.cuda:
            accel = "cuda"
        elif self.gpu.rocm:
            accel = "rocm"
        elif self.gpu.vulkan:
            accel = "vulkan"
        else:
            accel = "cpu"
        ram_gb = _snap_ram_to_canonical_gb(self.ram_mb)
        return f"{arch}-{accel}-{ram_gb}gb"

    @property
    def recommended_framework(self) -> str:
        from tinyagentos.frameworks import recommended_framework
        return recommended_framework(self.ram_mb, self.device_class)

    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        data = asdict(self)
        data["profile_id"] = self.profile_id
        path.write_text(json.dumps(data, indent=2))

    @classmethod
    def load(cls, path: Path) -> HardwareProfile:
        data = json.loads(path.read_text())
        data.pop("profile_id", None)
        return cls(
            cpu=CpuInfo(**data.get("cpu", {})),
            ram_mb=data.get("ram_mb", 0),
            npu=NpuInfo(**data.get("npu", {})),
            gpu=GpuInfo(**data.get("gpu", {})),
            gpus=[GpuInfo(**g) for g in data.get("gpus", [])],
            disk=DiskInfo(**data.get("disk", {})),
            os=OsInfo(**data.get("os", {})),
            wsl=data.get("wsl", False),
            mem_note=data.get("mem_note", ""),
            device_class=data.get("device_class"),
        )


def _run(cmd: list[str]) -> str:
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=10).stdout.strip()
    except (subprocess.SubprocessError, FileNotFoundError):
        return ""


# Scheduler resource class for the Apple Silicon GPU. Apple Silicon has exactly
# one GPU (unified memory), so the name is unindexed -- matching the resource
# table in docs/design/resource-scheduler.md -- while CUDA/ROCm hosts keep
# gpu-cuda-N. It lives here, next to the device probe, because the resource id
# and "is there a Metal device" are the same fact: the controller's discovery,
# the worker's advertised inventory (cluster/worker_protocol.py's
# RESOURCE_CLASS_RE) and the A2A lease default must all agree on it.
METAL_RESOURCE_NAME = "gpu-metal"

#: Memoised `_probe_metal_support()` answer; None until probed.
_metal_support: bool | None = None


def is_apple_silicon() -> bool:
    """True on Darwin/arm64 -- the only hardware MLX runs on.

    The machine check matters as much as the OS check: an x86_64 Python under
    Rosetta reports ``darwin``/``x86_64`` and cannot load MLX at all, so this is
    the honest gate rather than "is this macOS".
    """
    return platform.system() == "Darwin" and platform.machine() == "arm64"


def _probe_metal_support() -> bool | None:
    """Read the ``Metal Support`` line out of ``system_profiler``.

    True when macOS reports a Metal device and False when it explicitly reports
    the display subsystem *without* one ("Metal Support: Unsupported"). None --
    "unknown, fail open" -- when the probe could not run (not macOS, no
    ``system_profiler``, no output) *or* ran but produced no ``Metal Support``
    line: an unrecognised output shape (a new macOS, a localised system_profiler)
    is not the same fact as "this Mac has no GPU", and hiding a real GPU over a
    parsing miss is the worse error.
    """
    if platform.system() != "Darwin":
        return None
    if shutil.which("system_profiler") is None:
        return None
    out = _run(["/usr/sbin/system_profiler", "SPDisplaysDataType"])
    if not out:
        return None
    for line in out.splitlines():
        key, _, value = line.partition(":")
        if key.strip().lower() == "metal support":
            return value.strip().lower().startswith("metal")
    return None


def metal_available() -> bool:
    """True when this host has a Metal GPU taOS can schedule onto.

    ``is_apple_silicon()`` is the platform floor, not the device question: an
    arm64 macOS VM (or a machine whose graphics stack never came up) is Apple
    Silicon yet exposes no Metal device, and registering `gpu-metal` for it
    would advertise a GPU that cannot serve a task (taOS #329 review).

    Memoised for the process lifetime, because the probe shells out to
    ``system_profiler``, which takes seconds; a Mac that gains a device is
    therefore picked up on the next taOS start. A probe that cannot run fails
    open to the platform answer, mirroring ``normalise_vram_probe``'s "unknown
    is not the same as zero" convention in scheduler/discovery.py.
    """
    global _metal_support
    if not is_apple_silicon():
        return False
    if _metal_support is None:
        probed = _probe_metal_support()
        _metal_support = True if probed is None else probed
    return _metal_support


def _soc_from_devicetree(text: str) -> str:
    """Map a lowercased device-tree string to a known SoC id, or "".

    `text` should combine /proc/device-tree/model and
    /proc/device-tree/compatible: the board name in `model` often omits the
    SoC ("Orange Pi 5 Plus") while `compatible` names it ("rockchip,rk3588").
    """
    if "rk3588" in text:
        return "rk3588"
    if "rk3576" in text:
        return "rk3576"
    if "bcm2712" in text:
        return "bcm2712"
    if "bcm2711" in text or "raspberry pi 4" in text:
        return "bcm2711"
    return ""


def _detect_cpu() -> CpuInfo:
    arch = platform.machine()
    cores = 0
    model = ""
    soc = ""
    try:
        cpuinfo = Path("/proc/cpuinfo").read_text()
        for line in cpuinfo.split("\n"):
            if line.startswith("processor"):
                cores += 1
            if "model name" in line.lower() or "hardware" in line.lower():
                model = line.split(":")[-1].strip()
        # Detect SoC for ARM. Read both model and compatible: the board name
        # in device-tree/model often omits the SoC, so device-tree/compatible
        # ("rockchip,rk3588") is the reliable source.
        dt_text = ""
        for dt in ("/proc/device-tree/model", "/proc/device-tree/compatible"):
            p = Path(dt)
            if p.exists():
                dt_text += " " + p.read_text().replace("\x00", " ").lower()
        soc = _soc_from_devicetree(dt_text)
    except OSError:
        pass
    # macOS / Apple Silicon detection
    if platform.system() == "Darwin":
        try:
            import subprocess
            chip_info = subprocess.run(["sysctl", "-n", "machdep.cpu.brand_string"],
                                        capture_output=True, text=True, timeout=5).stdout.strip()
            if chip_info:
                model = chip_info
            if "apple" in chip_info.lower() or arch == "arm64":
                # Detect M-series chip
                for m in ["m5", "m4", "m3", "m2", "m1"]:
                    if m in chip_info.lower():
                        soc = m
                        break
                if not soc and arch == "arm64":
                    soc = "apple-silicon"
        except Exception:
            pass
    if not cores:
        import os
        cores = os.cpu_count() or 1
    return CpuInfo(arch=arch, model=model, cores=cores, soc=soc)


def _detect_ram() -> int:
    # macOS / Apple Silicon has no /proc/meminfo. hw.memsize reports total
    # physical RAM in bytes, and unified memory means that is also the pool the
    # GPU draws from. Without this branch ram_mb is 0 on a Mac, which collapses
    # the RAM-derived profile tier and every capacity hint to "unknown".
    if platform.system() == "Darwin":
        try:
            import subprocess
            mem_bytes = int(subprocess.run(["sysctl", "-n", "hw.memsize"],
                                           capture_output=True, text=True, timeout=5).stdout.strip())
            total_mb = mem_bytes // (1024 * 1024)
            if total_mb > 0:
                return total_mb
        except Exception:
            pass
    try:
        meminfo = Path("/proc/meminfo").read_text()
        for line in meminfo.split("\n"):
            if line.startswith("MemTotal:"):
                kb = int(line.split()[1])
                return kb // 1024
    except OSError:
        pass
    return 0


def _detect_wsl() -> bool:
    """True when running inside WSL. The RAM seen here is the WSL VM cap (50% of
    the Windows host by default), not the real machine, so a 16GB host shows
    ~8GB. We surface this so the limit is explained rather than confusing."""
    import os
    if os.environ.get("WSL_DISTRO_NAME") or os.environ.get("WSL_INTEROP"):
        return True
    try:
        version = Path("/proc/version").read_text().lower()
        return "microsoft" in version or "wsl" in version
    except OSError:
        return False


def _path_exists_safe(p: Path) -> bool:
    """Path.exists() raises PermissionError on paths the caller can't
    stat — e.g. /sys/kernel/debug/rknpu/load when running unprivileged.
    Treat denied as 'not present' so detection on non-Rockchip hosts
    doesn't crash the worker. Same fix applies to any other privileged
    path probe."""
    try:
        return p.exists()
    except (PermissionError, OSError):
        return False


def _drm_has_rknpu() -> bool:
    """Return True if any /sys/class/drm renderD* node binds to the RKNPU driver."""
    try:
        for node in Path("/sys/class/drm").glob("renderD*"):
            driver_link = node / "device" / "driver"
            try:
                if driver_link.resolve().name == "RKNPU":
                    return True
            except (OSError, RuntimeError):
                continue
    except OSError:
        pass
    return False


def _detect_npu() -> NpuInfo:
    # Rockchip RKNPU — detect via multiple paths (driver exposes different interfaces per board)
    rknpu_paths = [
        Path("/dev/rknpu"),
        Path("/sys/kernel/debug/rknpu/load"),  # debugfs — most reliable detection
        Path("/sys/class/devfreq/fdab0000.npu"),  # RK3588 NPU devfreq node
        Path("/sys/bus/platform/drivers/RKNPU"),  # platform-driver bind dir on modern BSP kernels
    ]
    # DRM render-node fallback: modern RK3588 BSP exposes the NPU as a render
    # node whose device/driver symlink resolves to RKNPU. Catches hosts where
    # devfreq isn't exposed and the platform-drivers dir isn't readable.
    if any(_path_exists_safe(p) for p in rknpu_paths) or _drm_has_rknpu():
        # Detect SoC variant — RK3588 has 3 cores at 6 TOPS, RK3576 has 1 core at 6 TOPS,
        # RK3568 has 1 core at 1 TOPS
        soc = ""
        try:
            model = Path("/proc/device-tree/model").read_text(errors="replace").lower()
            if "rk3588" in model:
                return NpuInfo(type="rknpu", device="rk3588", tops=6, cores=3)
            if "rk3576" in model:
                return NpuInfo(type="rknpu", device="rk3576", tops=6, cores=1)
            if "rk3568" in model:
                return NpuInfo(type="rknpu", device="rk3568", tops=1, cores=1)
        except (OSError, ValueError):
            pass
        # Parse NPU load file to infer core count if available
        cores = 1
        try:
            load_text = Path("/sys/kernel/debug/rknpu/load").read_text()
            import re as _re
            core_matches = _re.findall(r"Core(\d+):", load_text)
            if core_matches:
                cores = len(core_matches)
        except (OSError, PermissionError):
            pass
        tops = 6 if cores == 3 else (6 if cores == 1 else 1)
        return NpuInfo(type="rknpu", device=soc or "rknpu", tops=tops, cores=cores)
    # Hailo — distinguish 8L (13 TOPS, vision only) from 10H (40 TOPS, LLM capable)
    for p in Path("/dev").glob("hailo*"):
        hailo_info = _run(["lspci", "-d", "1e60:"])
        if "10h" in hailo_info.lower() or "hailo-10" in hailo_info.lower():
            return NpuInfo(type="hailo10h", device=str(p), tops=40, cores=1)
        return NpuInfo(type="hailo", device=str(p), tops=13, cores=1)
    # M5Stack LLM-8850 / Axera AX8850 (24 TOPS, LLM capable, M.2 add-on)
    axera_info = _run(["lspci"])
    if "axera" in axera_info.lower() or "ax8850" in axera_info.lower():
        return NpuInfo(type="axera", device="pcie", tops=24, cores=1)
    # Google Coral
    for p in Path("/dev").glob("apex_*"):
        return NpuInfo(type="coral", device=str(p), tops=4, cores=1)
    return NpuInfo()


def _detect_nvidia_via_proc() -> tuple[str, bool]:
    """Read NVIDIA GPU info from /proc/driver/nvidia.

    Used as a fallback when nvidia-smi isn't installed (containers,
    minimal Debian, headless servers without the userspace utilities).
    Returns (model_string, driver_present).
    """
    info_root = Path("/proc/driver/nvidia/gpus")
    if not _path_exists_safe(info_root):
        return "", False
    try:
        for gpu_dir in info_root.iterdir():
            info_file = gpu_dir / "information"
            if not _path_exists_safe(info_file):
                continue
            for line in info_file.read_text(errors="replace").splitlines():
                if line.lower().startswith("model:"):
                    return line.split(":", 1)[1].strip(), True
        return "", True  # driver present but no model line found
    except (PermissionError, OSError):
        return "", False


# VRAM lookup table for common NVIDIA GPUs. Used when neither nvidia-smi
# nor libnvidia-ml is available (containers, minimal images, restricted
# userspace). PCI BAR sizes can't be used because they're rounded up to
# the nearest power of 2 — a 12GB 3060 reports a 16GB BAR1, which is
# the addressable aperture, not the actual VRAM.
#
# Keys are normalised model substrings (matched as case-insensitive
# substrings against the canonical name from /proc/driver/nvidia or
# nvidia-smi). Order matters: longer / more-specific keys first so
# "3080 Ti" matches before "3080".
_NVIDIA_VRAM_MB = [
    # RTX 50 series (Blackwell, 2025+)
    ("rtx 5090",       32768),
    ("rtx 5080",       16384),
    ("rtx 5070 ti",    16384),
    ("rtx 5070",       12288),
    ("rtx 5060 ti",     8192),
    ("rtx 5060",        8192),
    # RTX 40 series (Ada Lovelace)
    ("rtx 4090",       24576),
    ("rtx 4080 super", 16384),
    ("rtx 4080",       16384),
    ("rtx 4070 ti super", 16384),
    ("rtx 4070 super", 12288),
    ("rtx 4070 ti",    12288),
    ("rtx 4070",       12288),
    ("rtx 4060 ti",     8192),
    ("rtx 4060",        8192),
    # RTX 30 series (Ampere)
    ("rtx 3090 ti",    24576),
    ("rtx 3090",       24576),
    ("rtx 3080 ti",    12288),
    ("rtx 3080",       10240),  # 10 GB common variant; 12 GB exists too
    ("rtx 3070 ti",     8192),
    ("rtx 3070",        8192),
    ("rtx 3060 ti",     8192),
    ("rtx 3060",       12288),  # 12 GB common variant; 8 GB exists too
    ("rtx 3050",        8192),
    # RTX 20 series (Turing)
    ("rtx 2080 ti",    11264),
    ("rtx 2080 super",  8192),
    ("rtx 2080",        8192),
    ("rtx 2070 super",  8192),
    ("rtx 2070",        8192),
    ("rtx 2060 super",  8192),
    ("rtx 2060",        6144),
    # GTX 16 / 10 series
    ("gtx 1660 ti",     6144),
    ("gtx 1660 super",  6144),
    ("gtx 1660",        6144),
    ("gtx 1650",        4096),
    ("gtx 1080 ti",    11264),
    ("gtx 1080",        8192),
    ("gtx 1070 ti",     8192),
    ("gtx 1070",        8192),
    ("gtx 1060",        6144),
    ("gtx 1050 ti",     4096),
    # Datacenter / workstation
    ("h100",           81920),
    ("a100 80",        81920),
    ("a100",           40960),
    ("l40s",           49152),
    ("l40",            49152),
    ("l4",             24576),
    ("a40",            49152),
    ("a30",            24576),
    ("a10",            24576),
    ("a6000",          49152),
    ("a5000",          24576),
    ("a4500",          20480),
    ("a4000",          16384),
    ("a2000",           6144),
    # Older Tesla
    ("tesla v100 32",  32768),
    ("tesla v100",     16384),
    ("tesla t4",       16384),
    ("tesla p100 16",  16384),
    ("tesla p100",     12288),
    ("tesla p40",      24576),
    ("tesla p4",        8192),
]


def _nvidia_vram_for_model(model: str) -> int:
    """Return known VRAM in MB for a NVIDIA GPU model name, or 0 if unknown.

    Used as a final fallback when neither nvidia-smi nor libnvidia-ml
    can give us the actual figure. The lookup is approximate — if the
    user has a non-standard variant (e.g. 8 GB 3060 vs 12 GB 3060),
    install nvidia-smi for exact reporting.
    """
    if not model:
        return 0
    needle = model.lower()
    for key, mb in _NVIDIA_VRAM_MB:
        if key in needle:
            return mb
    return 0


# VRAM lookup table for AMD Radeon RX GPUs. Keyed by normalised model
# substrings matched case-insensitively. Longer/more-specific keys first.
_AMD_VRAM_MB = [
    # RX 7000 series (RDNA 3)
    ("rx 7900 xtx",    24576),
    ("rx 7900 xt",     20480),
    ("rx 7800 xt",     16384),
    ("rx 7700 xt",     12288),
    ("rx 7600 xt",      16384),
    ("rx 7600",         8192),
    # RX 6000 series (RDNA 2)
    ("rx 6900 xt",     16384),
    ("rx 6800 xt",     16384),
    ("rx 6800",        16384),
    ("rx 6750 xt",     12288),
    ("rx 6700 xt",     12288),
    ("rx 6700",        10240),
    ("rx 6650 xt",      8192),
    ("rx 6600 xt",      8192),
    ("rx 6600",         8192),
    ("rx 6500 xt",      4096),
    ("rx 6400",         4096),
]


def _amd_vram_for_model(model: str) -> int:
    """Return known VRAM in MB for an AMD Radeon GPU model name, or 0 if unknown."""
    if not model:
        return 0
    needle = model.lower()
    for key, mb in _AMD_VRAM_MB:
        if key in needle:
            return mb
    return 0


def _parse_rocminfo_gpu_model(info: str) -> str:
    """Return the marketing name of the first GPU agent in ``rocminfo`` output.

    ``rocminfo`` prints one block per HSA agent, the CPU agent first on most
    systems, and ``Device Type`` comes after ``Marketing Name`` inside a
    block. Reading the first ``Marketing Name`` therefore picks the CPU, so
    each block is collected in full and the GPU block is selected before its
    name is read.
    """
    blocks: list[dict[str, str]] = []
    current: dict[str, str] = {}
    for line in info.split("\n"):
        stripped = line.strip()
        if stripped.startswith("Agent ") and ":" not in stripped:
            if current:
                blocks.append(current)
            current = {}
            continue
        low = stripped.lower()
        if low.startswith("marketing name:"):
            current["marketing"] = stripped.split(":", 1)[-1].strip()
        elif low.startswith("device type:"):
            current["device_type"] = stripped.split(":", 1)[-1].strip()
        elif low.startswith("name:") and "gfx" in low:
            current["gfx"] = stripped.split(":", 1)[-1].strip()
    if current:
        blocks.append(current)
    for block in blocks:
        if block.get("device_type", "").lower() == "gpu":
            return block.get("marketing") or block.get("gfx", "")
    # rocminfo builds without the Device Type field: a gfx name only ever
    # appears on a GPU agent, so it is safe to fall back to one.
    for block in blocks:
        if block.get("gfx"):
            return block.get("marketing") or block["gfx"]
    return ""


def _detect_amd_via_wsl() -> tuple[str, int]:
    """Detect AMD GPU under WSL2 via /dev/dxg and rocminfo.

    WSL2 exposes GPUs through the /dev/dxg paravirtualization device;
    lspci shows nothing and /opt/rocm may not exist. rocminfo reports
    the actual hardware. Returns (model_name, vram_mb), or ("", 0)
    if no AMD GPU is found.
    """
    if not _detect_wsl():
        return "", 0
    if not Path("/dev/dxg").exists():
        return "", 0
    info = _run(["rocminfo"])
    if not info or "amd" not in info.lower():
        return "", 0
    model = _parse_rocminfo_gpu_model(info)
    vram_mb = _amd_vram_for_model(model) if model else 0
    return model, vram_mb


def _parse_nvidia_smi_gpus(output: str) -> list[tuple[GpuInfo, str]]:
    """Parse nvidia-smi CSV output into a list of (GpuInfo, pci_address) tuples.

    Expected format (from --query-gpu=index,name,utilization.gpu,clocks.gr,memory.used,memory.total,pci.bus_id):
    0, NVIDIA GeForce RTX 3090, 45, 1800, 12288, 24576, 00000000:01:00.0
    1, NVIDIA GeForce RTX 3060, 12, 1500, 4096, 12288, 00000000:0a:00.0

    Also handles legacy 6-field format (without pci.bus_id) for compatibility.
    """
    def _normalize_pci_addr(addr: str) -> str:
        """Normalize PCI address to standard 4-digit domain format.

        nvidia-smi returns 8-digit domain (00000000:01:00.0), sysfs returns 4-digit (0000:00:02.0).
        Convert 8-digit to 4-digit by taking the lower 16 bits.
        """
        if addr.startswith("nvidia-index-"):
            return addr
        parts = addr.split(":")
        if len(parts) >= 3 and len(parts[0]) == 8:
            # 00000000:01:00.0 -> 0000:01:00.0
            domain = parts[0][-4:].lower()
            return ":".join([domain] + parts[1:])
        return addr.lower()

    gpus: list[tuple[GpuInfo, str]] = []
    for line in output.strip().splitlines():
        line = line.strip()
        if not line:
            continue
        parts = [p.strip() for p in line.split(",")]
        if len(parts) not in (6, 7):
            continue
        try:
            idx = int(parts[0])
            model = parts[1]
            mem_total = int(parts[5]) if parts[5] else 0
            pci_addr = _normalize_pci_addr(parts[6]) if len(parts) == 7 else f"nvidia-index-{idx:02d}"
        except ValueError:
            continue
        gpu = GpuInfo()
        gpu.type = "nvidia"
        gpu.model = model
        gpu.vram_mb = mem_total
        gpu.cuda = True
        gpu.vulkan = True
        gpus.append((gpu, pci_addr))
    # Sort by PCI address for stable cross-vendor ordering
    gpus.sort(key=lambda t: t[1])
    return gpus


def _detect_intel_gpus() -> list[tuple[GpuInfo, str]]:
    """Detect Intel integrated/discrete GPUs via DRM sysfs.

    Returns a list of (GpuInfo, pci_address) tuples for each Intel GPU found (i915/xe drivers).
    Runtime stats (RC6 residency load, gt frequency) are collected by system_stats on each
    /api/activity sample; detection here resolves the card's marketing name via pci.ids.
    Integrated GPUs share system memory (no dedicated VRAM).
    """
    gpus: list[tuple[GpuInfo, str]] = []
    drm_path = Path("/sys/class/drm")
    if not drm_path.exists():
        return gpus
    try:
        for card in sorted(drm_path.glob("card*")):
            device_path = card / "device"
            if not device_path.exists():
                continue
            # Check vendor ID for Intel (0x8086)
            vendor_file = device_path / "vendor"
            if not _path_exists_safe(vendor_file):
                continue
            try:
                vendor_id = vendor_file.read_text().strip()
            except OSError:
                continue
            if vendor_id != "0x8086":
                continue
            # Get PCI address from device symlink target
            pci_addr = ""
            try:
                real_device = device_path.resolve()
                # Path looks like /sys/devices/pci0000:00/0000:00:02.0/drm/card0/device
                # Extract the LAST PCI address component (0000:00:02.0) for devices behind bridges
                parts = real_device.parts
                for part in reversed(parts):
                    if part.startswith("0000:") and part.count(":") >= 2:
                        pci_addr = part
                        break
            except (OSError, RuntimeError):
                pass
            # Resolve the marketing name from pci.ids (vendor:device). Never expose raw
            # PCI ids like "[0x4c8a 0x8694]"; fall back to a generic name when unknown.
            device_id = ""
            device_file = device_path / "device"
            if _path_exists_safe(device_file):
                try:
                    device_id = device_file.read_text().strip()
                except OSError:
                    pass
            model = _pci_model_name(vendor_id, device_id) or "Intel integrated graphics"
            # This is an Intel GPU
            gpu = GpuInfo()
            gpu.type = "intel"
            gpu.model = model
            gpu.vram_mb = 0  # Shared memory, no dedicated VRAM
            gpu.vulkan = shutil.which("vulkaninfo") is not None
            gpus.append((gpu, pci_addr))
    except OSError:
        pass
    return gpus


# PCI id -> marketing name resolution ---------------------------------------

_PCI_IDS_PATHS: tuple[Path, ...] = (
    Path("/usr/share/hwdata/pci.ids"),
    Path("/usr/share/misc/pci.ids"),
)

_PCI_VENDOR_RE = re.compile(r"^([0-9a-fA-F]{4})\s+(.+)")
_PCI_DEVICE_RE = re.compile(r"^\t([0-9a-fA-F]{4})\s+(.+)")


def _pci_ids_db() -> dict[tuple[str, str], str]:
    """Parse (vendor, device) -> model name from the first available pci.ids file.

    pci.ids lists vendor blocks ("8086  Intel Corporation") followed by
    tab-indented device lines ("\t4c8a  RocketLake-S GT1 [UHD Graphics 750]").
    Subsystem lines have two tabs and are ignored. Comments start with #.
    Returns an empty dict when no pci.ids file is readable.
    """
    for path in _PCI_IDS_PATHS:
        try:
            text = path.read_text(errors="replace")
        except OSError:
            continue
        entries: dict[tuple[str, str], str] = {}
        current_vendor = ""
        for line in text.splitlines():
            if not line or line.startswith("#"):
                continue
            if line.startswith("\t\t"):
                # Subsystem line (two tabs) - ignore
                continue
            if line.startswith("\t"):
                # Device line (one tab)
                match = _PCI_DEVICE_RE.match(line)
                if match and current_vendor:
                    entries.setdefault((current_vendor, match.group(1)), match.group(2).strip())
            else:
                # Vendor line (no leading whitespace)
                match = _PCI_VENDOR_RE.match(line)
                if match:
                    current_vendor = match.group(1)
        return entries
    return {}


def _pci_model_name(vendor_id: str, device_id: str) -> str:
    """Resolve a PCI vendor:device pair to a short model name, or "".

    pci.ids names look like "RocketLake-S GT1 [UHD Graphics 750]"; we strip the
    bracket and prefix the vendor, yielding "Intel UHD Graphics 750".
    """
    entries = _pci_ids_db()
    name = entries.get(
        (vendor_id.lower().removeprefix("0x"), device_id.lower().removeprefix("0x"))
    )
    if not name:
        return ""
    match = re.search(r"\[([^\]]+)\]", name)
    return f"Intel {match.group(1)}" if match else name


def _detect_amd_gpus() -> list[tuple[GpuInfo, str]]:
    """Detect AMD GPUs via DRM sysfs (amdgpu driver).

    Returns a list of (GpuInfo, pci_address) tuples for each AMD GPU found.
    """
    gpus: list[tuple[GpuInfo, str]] = []
    drm_path = Path("/sys/class/drm")
    if not drm_path.exists():
        return gpus
    try:
        for card in sorted(drm_path.glob("card*")):
            device_path = card / "device"
            if not device_path.exists():
                continue
            # Check vendor ID for AMD (0x1002)
            vendor_file = device_path / "vendor"
            if not _path_exists_safe(vendor_file):
                continue
            try:
                vendor_id = vendor_file.read_text().strip()
            except OSError:
                continue
            if vendor_id != "0x1002":
                continue
            # Get PCI address from device symlink target
            pci_addr = ""
            try:
                real_device = device_path.resolve()
                parts = real_device.parts
                for part in reversed(parts):
                    if part.startswith("0000:") and part.count(":") >= 2:
                        pci_addr = part
                        break
            except (OSError, RuntimeError):
                pass
            # This is an AMD GPU
            gpu = GpuInfo()
            gpu.type = "amd"
            # Try to get model name
            device_file = device_path / "device"
            subsystem_file = device_path / "subsystem_device"
            model_parts = []
            if _path_exists_safe(device_file):
                try:
                    model_parts.append(device_file.read_text().strip())
                except OSError:
                    pass
            if _path_exists_safe(subsystem_file):
                try:
                    model_parts.append(subsystem_file.read_text().strip())
                except OSError:
                    pass
            if model_parts:
                gpu.model = f"AMD GPU [{' '.join(model_parts)}]"
            else:
                gpu.model = "AMD GPU"
            gpu.rocm = Path("/opt/rocm").exists()
            gpu.vulkan = gpu.rocm
            # Try to get VRAM from sysfs
            vram_file = device_path / "mem_info_vram_total"
            if _path_exists_safe(vram_file):
                try:
                    vram_bytes = int(vram_file.read_text().strip())
                    gpu.vram_mb = vram_bytes // (1024 * 1024)
                except (OSError, ValueError):
                    pass
            if not gpu.vram_mb:
                gpu.vram_mb = _amd_vram_for_model(gpu.model)
            gpus.append((gpu, pci_addr))
    except OSError:
        pass
    return gpus


def _detect_mali_gpus() -> list[tuple[GpuInfo, str]]:
    """Detect Mali/ARM GPUs via DRM sysfs.

    Returns a list of (GpuInfo, pci_address) tuples for each Mali GPU found.
    """
    gpus: list[tuple[GpuInfo, str]] = []
    drm_path = Path("/sys/class/drm")
    if not drm_path.exists():
        return gpus
    try:
        # Use card*/device/driver pattern to match existing test mocks
        for driver_link in drm_path.glob("card*/device/driver"):
            try:
                driver_name = driver_link.resolve().name
            except (OSError, RuntimeError):
                continue
            driver_lower = driver_name.lower()
            if "mali" not in driver_lower and "panfrost" not in driver_lower and "panthor" not in driver_lower:
                continue
            # Get PCI address from device symlink target
            pci_addr = ""
            try:
                device_path = driver_link.parent
                real_device = device_path.resolve()
                parts = real_device.parts
                for part in reversed(parts):
                    if part.startswith("0000:") and part.count(":") >= 2:
                        pci_addr = part
                        break
            except (OSError, RuntimeError):
                pass
            gpu = GpuInfo()
            gpu.type = "mali"
            # Try to get specific variant from device tree
            compat_path = Path("/proc/device-tree/gpu@fb000000/compatible")
            if compat_path.exists():
                try:
                    compat = compat_path.read_text(errors="replace").strip().strip("\x00")
                    if "mali" in compat.lower():
                        variant = compat.split(",")[-1].replace("mali-", "Mali-").replace("mali", "Mali")
                        gpu.model = f"{variant} (integrated)"
                    else:
                        gpu.model = "Mali (integrated)"
                except OSError:
                    gpu.model = "Mali (integrated)"
            else:
                gpu.model = "Mali (integrated)"
            gpus.append((gpu, pci_addr))
    except OSError:
        pass
    return gpus


def _detect_gpus() -> list[GpuInfo]:
    """Detect ALL GPUs in the system, ordered by PCI address.

    Returns a list of GpuInfo objects, one per GPU. Never crashes when
    a detection tool is missing.
    """
    import subprocess
    import tinyagentos.gpu_probe as _gpuprobe
    all_gpus: list[tuple[GpuInfo, str]] = []  # (gpu, pci_address)

    # Apple Silicon - single unified GPU
    if platform.system() == "Darwin" and platform.machine() == "arm64":
        gpu = GpuInfo()
        gpu.type = "apple"
        gpu.model = "Apple Silicon (unified memory)"
        try:
            mem_bytes = int(subprocess.run(["sysctl", "-n", "hw.memsize"],
                                           capture_output=True, text=True, timeout=5).stdout.strip())
            gpu.vram_mb = mem_bytes // (1024 * 1024)
        except Exception:
            gpu.vram_mb = 0
        gpu.vulkan = False
        gpu.cuda = False
        gpu.rocm = False
        return [gpu]

    # Linux: detect all GPU types
    # Collect all GPUs with their PCI addresses, then sort once at the end

    # 1. NVIDIA via /proc/driver/nvidia (kernel module + driver present, works in
    #    containers without nvidia-smi userspace utilities) - checked first
    #    because tests mock this path
    proc_model, proc_driver_present = _detect_nvidia_via_proc()
    if proc_driver_present:
        gpu = GpuInfo()
        gpu.type = "nvidia"
        gpu.model = proc_model or "NVIDIA GPU (unknown model)"
        gpu.cuda = True
        gpu.vulkan = True
        gpu.vram_mb = _nvidia_vram_for_model(gpu.model)
        all_gpus.append((gpu, ""))

    # 2. NVIDIA via nvidia-smi (preferred - gives all GPUs with stats and PCI addresses)
    if shutil.which("nvidia-smi"):
        nvidia_smi_out = _run([
            "nvidia-smi",
            "--query-gpu=index,name,utilization.gpu,clocks.gr,memory.used,memory.total,pci.bus_id",
            "--format=csv,noheader,nounits",
        ])
        if nvidia_smi_out.strip():
            nvidia_gpus = _parse_nvidia_smi_gpus(nvidia_smi_out)
            # Replace any existing NVIDIA GPUs from /proc with the full list from nvidia-smi
            all_gpus = [(g, addr) for g, addr in all_gpus if g.type != "nvidia"]
            for gpu, addr in nvidia_gpus:
                gpu.pci_address = addr
            all_gpus.extend(nvidia_gpus)

    # 3. AMD via lspci (fallback if nvidia-smi/rocminfo not available)
    lspci = _run(["lspci"])
    if "AMD" in lspci.upper() and "VGA" in lspci.upper():
        # Parse each AMD VGA line - we can't easily get PCI address from lspci output here
        for line in lspci.split("\n"):
            if "AMD" in line.upper() and "VGA" in line:
                gpu = GpuInfo()
                gpu.type = "amd"
                gpu.model = line.split(":")[-1].strip()
                gpu.rocm = Path("/opt/rocm").exists()
                gpu.vulkan = gpu.rocm
                gpu.vram_mb = _amd_vram_for_model(gpu.model)
                # Extract PCI address from lspci line (format: "01:00.0 VGA compatible controller: ...")
                pci_addr = line.split()[0] if line.split() else ""
                if pci_addr and not pci_addr.startswith("0000:"):
                    pci_addr = "0000:" + pci_addr
                gpu.pci_address = pci_addr
                all_gpus.append((gpu, pci_addr))

    # 4. WSL2 AMD via /dev/dxg + rocminfo
    if not any(g.type == "amd" for g, _ in all_gpus):
        wsl_model, wsl_vram = _detect_amd_via_wsl()
        if wsl_model:
            gpu = GpuInfo()
            gpu.type = "amd"
            gpu.model = wsl_model
            gpu.rocm = True
            gpu.vram_mb = wsl_vram
            all_gpus.append((gpu, ""))

    # 5. AMD via DRM sysfs (amdgpu) - catches any missed
    amd_gpus = _detect_amd_gpus()
    for agpu, addr in amd_gpus:
        # Avoid duplicates by PCI address
        if addr and any(a == addr for _, a in all_gpus):
            continue
        agpu.pci_address = addr
        all_gpus.append((agpu, addr))

    # 6. Intel via DRM sysfs (i915/xe)
    intel_gpus = _detect_intel_gpus()
    for igpu, addr in intel_gpus:
        if addr and any(a == addr for _, a in all_gpus):
            continue
        igpu.pci_address = addr
        all_gpus.append((igpu, addr))

    # 7. Mali/ARM via DRM sysfs
    mali_gpus = _detect_mali_gpus()
    for mgpu, addr in mali_gpus:
        if addr and any(a == addr for _, a in all_gpus):
            continue
        mgpu.pci_address = addr
        all_gpus.append((mgpu, addr))

    # Sort all GPUs by PCI address for stable cross-vendor ordering
    # Empty PCI addresses sort to the end
    all_gpus.sort(key=lambda t: t[1] or "zzzz")

    # Extract just the GpuInfo objects (with pci_address set)
    result = [g for g, _ in all_gpus]

    # Fall back to probe_gpus if no other GPUs were detected.
    # This allows tests to mock probe_gpus and have detect_hardware()
    # pick up the mocked GPUs (hardware-agnostic GPU setup).
    if not result:
        probed = _gpuprobe.probe_gpus()
        if probed:
            result = probed

    if not result:
        return []

    return result


def _detect_gpu() -> GpuInfo:
    gpu = GpuInfo()
    # Apple Silicon — unified memory acts as VRAM, MLX-accelerated
    if platform.system() == "Darwin" and platform.machine() == "arm64":
        gpu.type = "apple"
        gpu.model = "Apple Silicon (unified memory)"
        # Unified memory = total RAM is available as VRAM for MLX
        try:
            import subprocess
            mem_bytes = int(subprocess.run(["sysctl", "-n", "hw.memsize"],
                                           capture_output=True, text=True, timeout=5).stdout.strip())
            gpu.vram_mb = mem_bytes // (1024 * 1024)
        except Exception:
            gpu.vram_mb = 0
        gpu.vulkan = False
        gpu.cuda = False
        gpu.rocm = False
        return gpu

    # Linux NVIDIA detection — preferred order:
    # 1. /proc/driver/nvidia (kernel module + driver present, works in
    #    containers without nvidia-smi userspace utilities)
    # 2. lspci as fallback for hosts where /proc/driver/nvidia isn't
    #    available (no driver loaded yet, or nouveau-only)
    proc_model, proc_driver_present = _detect_nvidia_via_proc()
    if proc_driver_present:
        gpu.type = "nvidia"
        gpu.model = proc_model or "NVIDIA GPU (unknown model)"
        # Driver present implies CUDA + Vulkan are usable. We can't
        # query exact VRAM without nvidia-smi or pynvml, so fall back
        # to a known-cards lookup table keyed by the model name. If
        # the card isn't in the table, vram_mb stays 0 and the
        # controller treats that as 'unknown' rather than 'no GPU'.
        gpu.cuda = True
        gpu.vulkan = True
        gpu.vram_mb = _nvidia_vram_for_model(gpu.model)
        return gpu

    lspci = _run(["lspci"])
    if "NVIDIA" in lspci.upper():
        gpu.type = "nvidia"
        for line in lspci.split("\n"):
            if "NVIDIA" in line.upper() and ("VGA" in line or "3D" in line):
                gpu.model = line.split(":")[-1].strip()
                break
        # No /proc/driver/nvidia means the kernel module isn't loaded,
        # so cuda/vulkan are not actually available even though the
        # device exists. Fall back to nvidia-smi for confirmation.
        gpu.cuda = shutil.which("nvidia-smi") is not None
        gpu.vulkan = gpu.cuda
    elif "AMD" in lspci.upper() and "VGA" in lspci.upper():
        gpu.type = "amd"
        for line in lspci.split("\n"):
            if "AMD" in line.upper() and "VGA" in line:
                gpu.model = line.split(":")[-1].strip()
                break
        gpu.rocm = Path("/opt/rocm").exists()
        gpu.vulkan = gpu.rocm
        gpu.vram_mb = _amd_vram_for_model(gpu.model)
    else:
        # WSL2: lspci is empty but AMD GPU is visible via /dev/dxg +
        # rocminfo (taOS #3228).
        wsl_model, wsl_vram = _detect_amd_via_wsl()
        if wsl_model:
            gpu.type = "amd"
            gpu.model = wsl_model
            gpu.rocm = True
            gpu.vram_mb = wsl_vram
            # ROCm presence does not imply a working Vulkan driver under
            # WSL2 (Vulkan needs a separate D3D12 driver), so gpu.vulkan is
            # left to the independent capability check below.
        # Check for integrated Mali (ARM) -- multiple detection paths
        if not gpu.model:
            mali_found = False
            # Path 1: /sys/class/misc/mali0 (proprietary Mali driver)
            if Path("/sys/class/misc/mali0").exists():
                mali_found = True
                # Try to get the specific Mali variant from device tree
                compat_path = Path("/proc/device-tree/gpu@fb000000/compatible")
                if compat_path.exists():
                    compat = compat_path.read_text(errors="replace").strip().strip("\x00")
                    # e.g. "arm,mali-bifrost" -> "Mali-Bifrost"
                    if "mali" in compat.lower():
                        variant = compat.split(",")[-1].replace("mali-", "Mali-").replace("mali", "Mali")
                        gpu.type = "mali"
                        gpu.model = f"{variant} (integrated)"
                if not gpu.model:
                    gpu.type = "mali"
                    gpu.model = "Mali (integrated)"
            # Path 2: /sys/class/drm/card*/device/driver contains mali or panfrost
            if not mali_found:
                drm_path = Path("/sys/class/drm")
                if drm_path.exists():
                    for card in drm_path.glob("card*/device/driver"):
                        driver = card.resolve().name if card.exists() else ""
                        if "mali" in driver.lower() or "panfrost" in driver.lower() or "panthor" in driver.lower():
                            gpu.type = "mali"
                            gpu.model = "Mali (integrated)"
                            mali_found = True
                            break
    # Check Vulkan availability
    if not gpu.vulkan and shutil.which("vulkaninfo"):
        result = _run(["vulkaninfo", "--summary"])
        if "GPU" in result and "ERROR" not in result:
            gpu.vulkan = True
    return gpu


def _detect_disk() -> DiskInfo:
    try:
        import shutil as sh
        usage = sh.disk_usage("/")
        total_gb = usage.total // (1024 ** 3)
        free_gb = usage.free // (1024 ** 3)
    except OSError:
        total_gb = 0
        free_gb = 0
    # Detect storage type
    dtype = ""
    lsblk = _run(["lsblk", "-dno", "NAME,ROTA,TRAN"])
    for line in lsblk.split("\n"):
        parts = line.split()
        if len(parts) >= 2:
            name = parts[0]
            # Skip virtual/non-disk devices
            if any(name.startswith(skip) for skip in ("zram", "loop", "mtdblock", "ram")):
                continue
            rota = parts[1] if len(parts) > 1 else "1"
            tran = parts[2] if len(parts) > 2 else ""
            if "nvme" in tran or "nvme" in name:
                dtype = "nvme"
                break
            elif "mmc" in name:
                # Distinguish eMMC vs microSD on mmcblk devices.
                # eMMC exposes boot partitions (mmcblkXboot0, mmcblkXboot1) and
                # an rpmb partition; microSD does not. Also check the device
                # type attribute in sysfs (MMC vs SD).
                dtype = "sd"
                if _path_exists_safe(Path(f"/sys/block/{name}boot0")) or _path_exists_safe(Path(f"/sys/block/{name}boot1")) or _path_exists_safe(Path(f"/sys/block/{name}rpmb")):
                    dtype = "emmc"
                else:
                    type_path = Path(f"/sys/block/{name}/device/type")
                    if _path_exists_safe(type_path):
                        try:
                            dev_type = type_path.read_text().strip().upper()
                            if dev_type == "MMC":
                                dtype = "emmc"
                        except OSError:
                            pass
                break
            elif rota == "0":
                dtype = "ssd"
                break
            elif rota == "1":
                dtype = "hdd"
    return DiskInfo(total_gb=total_gb, free_gb=free_gb, type=dtype)


def _detect_os() -> OsInfo:
    import os as _os
    distro = ""
    version = ""
    try:
        for line in Path("/etc/os-release").read_text().split("\n"):
            if line.startswith("ID="):
                distro = line.split("=", 1)[1].strip('"')
            elif line.startswith("VERSION_ID="):
                version = line.split("=", 1)[1].strip('"')
    except OSError:
        pass
    kernel = platform.release()
    # Detect Android/Termux
    if "TERMUX_VERSION" in _os.environ or "com.termux" in str(Path.home()):
        distro = "android-termux"
    return OsInfo(distro=distro, version=version, kernel=kernel)


def _detect_device_class() -> str | None:
    """Detect if this is a taOSmobile handset.

    A taOSmobile handset is identified by the presence of BOTH the
    taos-kiosk.service AND plasma-mobile.service systemd units. The kiosk unit
    provides the taOS shell; the plasma unit is the stock KDE phone shell that
    acts as the fallback. A desk runs the kiosk unit only and is NOT a handset.
    """
    try:
        import subprocess
        kiosk_result = subprocess.run(
            ["systemctl", "cat", "taos-kiosk.service"],
            capture_output=True,
            text=True,
            timeout=5,
        )
        if kiosk_result.returncode != 0:
            return None
        plasma_result = subprocess.run(
            ["systemctl", "cat", "plasma-mobile.service"],
            capture_output=True,
            text=True,
            timeout=5,
        )
        if plasma_result.returncode == 0:
            return "mobile"
    except (subprocess.SubprocessError, FileNotFoundError):
        pass
    return None


def detect_hardware() -> HardwareProfile:
    """Detect all hardware and return a profile."""
    ram_mb = _detect_ram()
    wsl = _detect_wsl()
    mem_note = ""
    if wsl:
        gb = max(1, round(ram_mb / 1024))
        mem_note = (
            f"Running under WSL, which limits Linux to about {gb}GB "
            "(50% of the Windows host by default). To use more, set "
            "memory= in C:\\Users\\<you>\\.wslconfig then run "
            "'wsl --shutdown'."
        )
    device_class = _detect_device_class()
    all_gpus = _detect_gpus()
    first_gpu = all_gpus[0] if all_gpus else GpuInfo()
    return HardwareProfile(
        cpu=_detect_cpu(),
        ram_mb=ram_mb,
        npu=_detect_npu(),
        gpu=first_gpu,
        gpus=all_gpus,
        disk=_detect_disk(),
        os=_detect_os(),
        wsl=wsl,
        mem_note=mem_note,
        device_class=device_class,
    )


def get_hardware_profile(cache_path: Path) -> HardwareProfile:
    """Detect hardware on every startup. Cache is a fallback for cases where
    detection raises (broken /sys access, unsupported platform), not the
    primary read path. Re-probing on startup means newly-installed
    drivers/tooling are picked up without a manual cache delete."""
    try:
        profile = detect_hardware()
    except Exception:
        if cache_path.exists():
            return HardwareProfile.load(cache_path)
        raise
    profile.save(cache_path)
    return profile
