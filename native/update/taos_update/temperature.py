# SPDX-License-Identifier: AGPL-3.0-or-later
"""Be gentle with the disk. The limit is the drive's own warning temperature (temp1_max; 75 C when it names none):

    up to warning-4        write at 20 MB/s
    warning-4 to warning-1 write at 4 MB/s
    warning-1 and above    write nothing, wait up to 10 minutes, then give up with nothing changed

On the owner's disk (warning 74.85 C, idles near 70 C) that is: full pace at 70, slow at 72, stop from 73.85."""
import os
import time

from .config import Config, UpdateError

FAST, SLOW, DEFAULT_WARNING = 20e6, 4e6, 75.0
WAIT_STEP, WAIT_MOST, CHECK_EVERY = 10, 600, 4 << 20


def rate(temp: float | None, warning: float) -> float:
    if temp is None or temp < warning - 4:
        return FAST
    return SLOW if temp < warning - 1 else 0.0


def _controllers(cfg: Config, major: int, minor: int):
    """The sysfs folders of the NVMe controllers under a block device, through dm (LUKS) and partitions."""
    todo, out = [cfg.sys_dir / f"dev/block/{major}:{minor}"], []
    while todo:
        dev = todo.pop().resolve()
        slaves = sorted((dev / "slaves").glob("*"))
        todo.extend(slaves)
        if not slaves:
            out.extend(p for p in (dev, *dev.parents) if p.name.startswith("nvme") and p.name[4:].isdigit())
    return out


def _milli(path):
    try:
        return int(path.read_text()) / 1000
    except (OSError, ValueError):
        return None


def read(cfg: Config):
    """(temperature or None, warning limit, is the disk NVMe)."""
    dev = os.stat(cfg.opt if cfg.opt.exists() else cfg.root).st_dev
    nvme = _controllers(cfg, os.major(dev), os.minor(dev))
    worst = None
    for controller in nvme:
        for sensor in controller.glob("hwmon*/temp1_input"):
            temp = _milli(sensor)
            warning = _milli(sensor.with_name("temp1_max")) or DEFAULT_WARNING
            if temp is not None and (worst is None or temp - warning > worst[0] - worst[1]):
                worst = (temp, warning)
    return (*(worst or (None, DEFAULT_WARNING)), bool(nvme))


class Pacer:
    """Call with the number of bytes about to be written."""

    def __init__(self, cfg: Config, reader=None, sleep=time.sleep):
        self.reader = reader or (lambda: read(cfg))
        self.sleep, self.due, self.rate = sleep, 0, None

    def __call__(self, size: int) -> None:
        self.due -= size
        if self.rate is None or self.due <= 0:
            self.due = CHECK_EVERY
            self.rate = self._wait_for_a_cool_disk()
        self.sleep(size / self.rate)

    def _wait_for_a_cool_disk(self) -> float:
        for _ in range(WAIT_MOST // WAIT_STEP + 1):
            temp, warning, nvme = self.reader()
            if nvme and temp is None:
                raise UpdateError("The disk's temperature cannot be read, so nothing was changed.")
            if speed := rate(temp, warning):
                return speed
            self.sleep(WAIT_STEP)
        raise UpdateError("The disk stayed too warm, so nothing was changed. Try again when it has cooled.")
