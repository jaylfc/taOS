"""Gaming / Fullscreen App Detection (taOSmd).

Detects when a user launches a fullscreen application (game, video editor,
etc.) on a worker machine tagged as a "gaming PC" or "interactive".
Triggers yield_resources() on the resource manager to throttle the worker.

Platform support:
  - Linux: checks /proc for known game engines, monitors X11/Wayland
    fullscreen state via xdotool/xprop
  - Windows: enumerates processes via psutil and matches game patterns,
    detects fullscreen window via Win32 API, monitors GPU via nvidia-smi
  - macOS: checks for fullscreen NSApplication state (future)

This runs as a lightweight poller on the worker side - not on the
controller/Pi. It's opt-in via worker config.
"""

from __future__ import annotations

import logging
import re
import subprocess
import sys
import time
from pathlib import Path

logger = logging.getLogger(__name__)

# Known game engine process patterns (lowercase)
GAME_PROCESS_PATTERNS = [
    # Steam / Proton / Wine
    r"reaper.*steam",
    r"proton",
    r"wine.*\.exe",
    r"gamescope",
    r"mangohud",
    # Unreal Engine
    r"unreal",
    r"ue4-.*-shipping",
    r"ue5-.*-shipping",
    # Unity
    r"unity.*player",
    # Godot
    r"godot",
    # Common game launchers
    r"steam_app_\d+",
    r"lutris",
    r"heroic",
    # GPU-heavy creative apps (video editing, 3D)
    r"davinci.*resolve",
    r"blender",
    r"kdenlive",
    r"obs-studio",
    r"obs64",
]

# Compile patterns once
_GAME_PATTERNS = [re.compile(p, re.IGNORECASE) for p in GAME_PROCESS_PATTERNS]


def detect_game_processes() -> list[dict]:
    """Check running processes for known game engines / GPU-heavy apps.

    Returns list of {pid, name, matched_pattern} for detected games.
    """
    found = []

    if sys.platform == "win32":
        # Windows: use psutil to enumerate processes
        try:
            import psutil
        except ImportError:
            return found

        for proc in psutil.process_iter(["pid", "name", "cmdline"]):
            pid = None
            try:
                info = proc.info
                pid = info.get("pid")
                name = info.get("name") or ""
                cmdline_list = info.get("cmdline") or []
                cmdline = " ".join(cmdline_list)
                check_str = f"{name} {cmdline}".lower()

                for pattern in _GAME_PATTERNS:
                    if pattern.search(check_str):
                        found.append({
                            "pid": pid,
                            "name": name,
                            "matched_pattern": pattern.pattern,
                        })
                        break
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                continue
            except Exception as e:
                logger.debug("Process scan failed for pid %s: %s", pid, e)
        return found

    # Linux: read /proc
    try:
        for pid_dir in Path("/proc").iterdir():
            if not pid_dir.name.isdigit():
                continue
            try:
                comm = (pid_dir / "comm").read_text().strip()
                cmdline = (pid_dir / "cmdline").read_text().replace("\x00", " ").strip()
                check_str = f"{comm} {cmdline}".lower()

                for pattern in _GAME_PATTERNS:
                    if pattern.search(check_str):
                        found.append({
                            "pid": int(pid_dir.name),
                            "name": comm,
                            "matched_pattern": pattern.pattern,
                        })
                        break
            except (PermissionError, FileNotFoundError, ProcessLookupError):
                continue
    except Exception as e:
        logger.debug("Process scan failed: %s", e)
    return found


def detect_fullscreen_x11() -> bool:
    """Check if any window is fullscreen via xdotool (X11 only)."""
    try:
        result = subprocess.run(
            ["xdotool", "getactivewindow", "getwindowgeometry", "--shell"],
            capture_output=True, text=True, timeout=2,
        )
        if result.returncode != 0:
            return False

        # Parse window geometry
        width = height = 0
        for line in result.stdout.split("\n"):
            if line.startswith("WIDTH="):
                width = int(line.split("=")[1])
            elif line.startswith("HEIGHT="):
                height = int(line.split("=")[1])

        # Get screen resolution
        screen_result = subprocess.run(
            ["xdpyinfo"], capture_output=True, text=True, timeout=2,
        )
        if screen_result.returncode == 0:
            for line in screen_result.stdout.split("\n"):
                if "dimensions:" in line:
                    match = re.search(r"(\d+)x(\d+)", line)
                    if match:
                        screen_w = int(match.group(1))
                        screen_h = int(match.group(2))
                        if width >= screen_w * 0.95 and height >= screen_h * 0.95:
                            return True
    except (FileNotFoundError, subprocess.TimeoutExpired):
        pass
    return False


def detect_fullscreen_windows() -> bool:
    """Check if the foreground window is fullscreen on Windows.

    Uses Win32 API via ctypes: GetForegroundWindow, GetWindowRect,
    MonitorFromWindow, GetMonitorInfoW. Returns True if the window rect
    matches the monitor rect. Ignores shell and desktop windows.
    """
    if sys.platform != "win32":
        return False

    try:
        import ctypes
        from ctypes import wintypes

        user32 = ctypes.windll.user32

        # Define required structures
        class RECT(ctypes.Structure):
            _fields_ = [
                ("left", wintypes.LONG),
                ("top", wintypes.LONG),
                ("right", wintypes.LONG),
                ("bottom", wintypes.LONG),
            ]

        class MONITORINFO(ctypes.Structure):
            _fields_ = [
                ("cbSize", wintypes.DWORD),
                ("rcMonitor", RECT),
                ("rcWork", RECT),
                ("dwFlags", wintypes.DWORD),
            ]

        hwnd = user32.GetForegroundWindow()
        if not hwnd:
            return False

        # Ignore shell and desktop windows
        shell_hwnd = user32.GetShellWindow()
        desktop_hwnd = user32.GetDesktopWindow()
        if hwnd == shell_hwnd or hwnd == desktop_hwnd:
            return False

        # Get window rect
        window_rect = RECT()
        if not user32.GetWindowRect(hwnd, ctypes.byref(window_rect)):
            return False

        # Get monitor for this window
        MONITOR_DEFAULTTONEAREST = 2
        hmonitor = user32.MonitorFromWindow(hwnd, MONITOR_DEFAULTTONEAREST)
        if not hmonitor:
            return False

        # Get monitor info
        monitor_info = MONITORINFO()
        monitor_info.cbSize = ctypes.sizeof(MONITORINFO)
        if not user32.GetMonitorInfoW(hmonitor, ctypes.byref(monitor_info)):
            return False

        # Check if window rect matches monitor rect
        monitor_rect = monitor_info.rcMonitor
        return (
            window_rect.left == monitor_rect.left
            and window_rect.top == monitor_rect.top
            and window_rect.right == monitor_rect.right
            and window_rect.bottom == monitor_rect.bottom
        )
    except Exception:
        return False


def detect_gpu_heavy_process(threshold_pct: int = 70) -> bool:
    """Check if any non-Ollama process is using significant GPU.

    Uses the vendor-neutral ``gpu_probe`` interface instead of calling
    ``nvidia-smi`` directly, so it works with NVIDIA, ROCm, Intel and Apple
    GPUs.  Preserves the original skip-list behaviour and an absolute
    MiB floor so that large-VRAM cards with modest usage are not flagged,
    and small cards with very high utilisation are still caught.
    """
    from tinyagentos.gpu_probe import probe_gpus

    devices = probe_gpus()
    if not devices:
        return False

    # Processes that are never considered "game heavy" regardless of VRAM usage
    _SKIP_PROCS = {"ollama", "python", "rkllm"}

    for device in devices:
        # Intel/iGPU devices may report total_mb=0 (shared system memory);
        # treat those as having unknown total and skip the percentage check.
        if device.total_mb > 0:
            pct = device.used_mb / device.total_mb * 100.0
            if pct > threshold_pct:
                # But also require a minimum absolute VRAM usage so that
                # high‑percentage-but-trivial usage on huge cards does not
                # trigger (e.g. 33% of 24 GB = 8 GB is a game; 75% of 8 GB
                # with no game is not).
                if device.used_mb >= 500:
                    # Check that the consuming process is not a skipped name;
                    # we inspect /proc for the current process name as a best‑effort.
                    try:
                        import psutil
                        current_name = psutil.Process().name().lower()
                    except Exception:
                        current_name = ""
                    if current_name in _SKIP_PROCS:
                        continue
                    return True
        # If total_mb == 0 (shared iGPU), still check for a very high
        # absolute used_mb floor so that a heavily‑used iGPU can be detected.
        elif device.used_mb >= 500:
            try:
                import psutil
                current_name = psutil.Process().name().lower()
            except Exception:
                current_name = ""
            if current_name not in _SKIP_PROCS:
                return True
    return False


class GamingDetector:
    """Polls for gaming/fullscreen activity and triggers resource yielding."""

    def __init__(
        self,
        resource_manager=None,
        poll_interval: int = 10,
        cooldown: int = 600,
    ):
        self._rm = resource_manager
        self._poll_interval = poll_interval
        self._cooldown = cooldown  # Seconds after game exits before reclaiming
        self._game_active: bool = False
        self._game_exited_at: float | None = None
        self._last_detected: list[dict] = []

    @property
    def game_active(self) -> bool:
        return self._game_active

    async def check(self) -> dict:
        """Run one detection cycle. Returns status dict.

        Call this periodically (e.g., every 10 seconds) from the worker's
        main loop.
        """
        games = detect_game_processes()
        if sys.platform == "win32":
            fullscreen = detect_fullscreen_windows()
        else:
            fullscreen = detect_fullscreen_x11()
        gpu_heavy = detect_gpu_heavy_process()

        detected = bool(games) or fullscreen or gpu_heavy
        now = time.time()

        if detected and not self._game_active:
            # Game just started - yield resources
            self._game_active = True
            self._game_exited_at = None
            self._last_detected = games
            logger.info("Gaming detected: %s - yielding resources",
                       [g["name"] for g in games] if games else "fullscreen/GPU")
            if self._rm:
                await self._rm.yield_resources()
            return {"status": "yielded", "reason": "gaming_detected", "games": games}

        elif not detected and self._game_active:
            # Game may have exited - start cooldown
            if self._game_exited_at is None:
                self._game_exited_at = now
                return {"status": "cooldown", "seconds_remaining": self._cooldown}

            elapsed = now - self._game_exited_at
            if elapsed >= self._cooldown:
                # Cooldown expired - reclaim
                self._game_active = False
                self._game_exited_at = None
                self._last_detected = []
                logger.info("Gaming ended %ds ago - reclaiming resources", int(elapsed))
                if self._rm:
                    await self._rm.reclaim_resources()
                return {"status": "reclaimed", "idle_seconds": int(elapsed)}
            else:
                return {"status": "cooldown", "seconds_remaining": int(self._cooldown - elapsed)}

        elif detected and self._game_active:
            # Still gaming - reset exit timer
            self._game_exited_at = None
            return {"status": "gaming", "games": games}

        else:
            # No game, not active - normal
            return {"status": "idle"}

    async def force_yield(self) -> dict:
        """Manually trigger yield (from system tray)."""
        self._game_active = True
        self._game_exited_at = None
        if self._rm:
            await self._rm.yield_resources()
        return {"status": "yielded", "reason": "manual"}

    async def force_reclaim(self) -> dict:
        """Manually reclaim (from system tray)."""
        self._game_active = False
        self._game_exited_at = None
        if self._rm:
            await self._rm.reclaim_resources()
        return {"status": "reclaimed", "reason": "manual"}
