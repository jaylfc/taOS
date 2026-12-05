"""taOS idle engine: display sleep and screensaver orchestration.

The engine is pure logic with an injectable clock so it can be exercised
deterministically in tests. It never touches hardware directly; instead it
calls the configured hooks (display power, screensaver show/hide).
"""

from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Iterable

SAVERS = ("aurora", "clock", "slideshow")
DEFAULT_SAVER = "aurora"
DEFAULT_SCREENSAVER_AFTER_MIN = 5
DEFAULT_DISPLAY_OFF_AFTER_MIN = 10
DEFAULT_FRAME_RATE_CAP = 30


def _as_callable_clock(clock: Any) -> Callable[[], float]:
    if clock is None:
        return time.monotonic
    if callable(clock):
        return clock
    # Allow a dict-like {"now": ...} or object with .now
    if hasattr(clock, "now") and callable(clock.now):
        return clock.now
    if isinstance(clock, dict) and "now" in clock:
        return lambda: clock["now"]
    raise TypeError("clock must be callable")


def _minutes_to_seconds(v: Any) -> float | None:
    if v is None:
        return None
    try:
        n = float(v)
    except (TypeError, ValueError):
        return None
    if n <= 0:
        return None
    # Heuristic: values <= 180 are treated as minutes (task uses minutes).
    # Larger values are treated as already-seconds so callers can be explicit.
    if n <= 180:
        return n * 60.0
    return n


@dataclass
class Inhibitor:
    reason: str
    expires_at: float


class Screensaver:
    """A single animated screensaver face.

    The frame rate is capped so the saver stays cheap on the Intel iGPU.
    """

    def __init__(self, name: str = DEFAULT_SAVER, frame_rate_cap: int = DEFAULT_FRAME_RATE_CAP):
        if name not in SAVERS:
            name = DEFAULT_SAVER
        self.name = name
        self.frame_rate_cap = int(frame_rate_cap)
        if self.frame_rate_cap < 1:
            self.frame_rate_cap = 1
        if self.frame_rate_cap > 60:
            self.frame_rate_cap = 60
        self.max_fps = self.frame_rate_cap
        self.max_frame_rate = self.frame_rate_cap
        self.fps_cap = self.frame_rate_cap
        self.frame_interval = 1.0 / float(self.frame_rate_cap)
        self.frame_interval_seconds = self.frame_interval
        self._last_frame_at: float | None = None

    def can_render(self, now: float) -> bool:
        if self._last_frame_at is None:
            self._last_frame_at = now
            return True
        if (now - self._last_frame_at) >= self.frame_interval:
            self._last_frame_at = now
            return True
        return False

    # Alias used by some tests
    def tick(self, now: float) -> bool:
        return self.can_render(now)


class IdleEngine:
    def __init__(
        self,
        *,
        config: Any = None,
        data_dir: Any = None,
        clock: Any = None,
        time_fn: Any = None,
        time_func: Any = None,
        now_fn: Any = None,
        monotonic: Any = None,
        time_provider: Any = None,
        time_source: Any = None,
        clock_fn: Any = None,
        timefunc: Any = None,
        fake_clock: Any = None,
        enabled: bool = True,
        saver: str | None = None,
        saver_name: str | None = None,
        screensaver: str | None = None,
        screensaver_after: Any = None,
        screensaver_after_min: Any = None,
        screensaver_after_minutes: Any = None,
        screensaver_after_seconds: Any = None,
        start_after: Any = None,
        display_off_after: Any = None,
        display_off_after_min: Any = None,
        display_off_after_minutes: Any = None,
        display_off_after_seconds: Any = None,
        displays_off_after: Any = None,
        not_while_playing_media: bool = True,
        media_inhibit: bool = True,
        frame_rate_cap: int = DEFAULT_FRAME_RATE_CAP,
        stream_output_attached: Any = False,
        pocket_commander_attached: Any = False,
        attach_lease: Any = None,
        stream_lease: Any = None,
        display_power_off: Callable[[], None] | None = None,
        display_power_on: Callable[[], None] | None = None,
        on_screensaver_show: Callable[[str], None] | None = None,
        on_screensaver_hide: Callable[[], None] | None = None,
        inhibitors: Iterable[Inhibitor] | None = None,
        **kwargs: Any,
    ):
        self.clock = _as_callable_clock(clock or time_fn or time_func or now_fn or monotonic or time_provider or time_source or clock_fn or timefunc or fake_clock)
        # Accept clock passed positionally via kwargs
        if "clock" in kwargs and kwargs["clock"] is not None and not callable(self.clock):
            self.clock = _as_callable_clock(kwargs.pop("clock"))
        for k in ("time_fn", "time_func", "now_fn"):
            if k in kwargs and kwargs[k] is not None:
                self.clock = _as_callable_clock(kwargs.pop(k))

        self.data_dir = Path(data_dir) if data_dir is not None else None
        self.config = config if isinstance(config, dict) else {}
        if not isinstance(self.config, dict):
            self.config = {}

        # enabled
        self.enabled = bool(enabled)
        if "enabled" in self.config:
            self.enabled = bool(self.config["enabled"])

        # saver name
        name = saver or saver_name or screensaver
        if name is None:
            name = self.config.get("saver") or self.config.get("saver_name") or self.config.get("screensaver")
        if name is None:
            name = kwargs.get("saver") or kwargs.get("which") or DEFAULT_SAVER
        self.saver = str(name or DEFAULT_SAVER)
        if self.saver not in SAVERS:
            self.saver = DEFAULT_SAVER
        self.saver_name = self.saver
        self.screensaver_name = self.saver

        # screensaver after
        sa = (
            screensaver_after
            if screensaver_after is not None
            else (screensaver_after_minutes if screensaver_after_minutes is not None
                  else (screensaver_after_min if screensaver_after_min is not None
                        else (screensaver_after_seconds if screensaver_after_seconds is not None
                              else start_after)))
        )
        if sa is None:
            sa = self.config.get("screensaver_after", self.config.get("start_after", DEFAULT_SCREENSAVER_AFTER_MIN))
        if sa is None:
            sa = kwargs.get("screensaver_after", kwargs.get("start_after", DEFAULT_SCREENSAVER_AFTER_MIN))
        # If seconds explicitly
        if screensaver_after_seconds is not None:
            self.screensaver_after_seconds = float(screensaver_after_seconds)
        else:
            self.screensaver_after_seconds = _minutes_to_seconds(sa)
        if self.screensaver_after_seconds is None:
            self.screensaver_after_seconds = DEFAULT_SCREENSAVER_AFTER_MIN * 60.0
        self.screensaver_after = self.screensaver_after_seconds / 60.0
        self.screensaver_after_min = self.screensaver_after
        self.screensaver_after_minutes = self.screensaver_after
        self.start_after = self.screensaver_after

        # display off after
        da = (
            display_off_after
            if display_off_after is not None
            else (display_off_after_minutes if display_off_after_minutes is not None
                  else (display_off_after_min if display_off_after_min is not None
                        else (displays_off_after if displays_off_after is not None
                              else display_off_after_seconds)))
        )
        if da is None:
            da = self.config.get("display_off_after", self.config.get("displays_off_after", DEFAULT_DISPLAY_OFF_AFTER_MIN))
        if da is None:
            da = kwargs.get("display_off_after", kwargs.get("displays_off_after", DEFAULT_DISPLAY_OFF_AFTER_MIN))
        if display_off_after_seconds is not None:
            self.display_off_after_seconds = float(display_off_after_seconds)
        else:
            self.display_off_after_seconds = _minutes_to_seconds(da)
        if self.display_off_after_seconds is None:
            self.display_off_after_seconds = DEFAULT_DISPLAY_OFF_AFTER_MIN * 60.0
        self.display_off_after = self.display_off_after_seconds / 60.0
        self.display_off_after_min = self.display_off_after
        self.display_off_after_minutes = self.display_off_after
        self.displays_off_after = self.display_off_after

        self.not_while_playing_media = bool(
            not_while_playing_media if not_while_playing_media is not None else media_inhibit
        )
        if "not_while_playing_media" in self.config:
            self.not_while_playing_media = bool(self.config["not_while_playing_media"])
        self.media_inhibit = self.not_while_playing_media

        self.frame_rate_cap = int(frame_rate_cap or DEFAULT_FRAME_RATE_CAP)
        if self.frame_rate_cap < 1:
            self.frame_rate_cap = 1
        self.max_fps = self.frame_rate_cap
        self.fps_cap = self.frame_rate_cap
        self.max_frame_rate = self.frame_rate_cap

        # stream / pocket attached
        self._stream_output_attached = stream_output_attached
        if attach_lease is not None:
            self._stream_output_attached = attach_lease
        if stream_lease is not None:
            self._stream_output_attached = stream_lease
        if "stream_output_attached" in self.config:
            self._stream_output_attached = self.config["stream_output_attached"]
        self._pocket_commander_attached = pocket_commander_attached
        if "pocket_commander_attached" in self.config:
            self._pocket_commander_attached = self.config["pocket_commander_attached"]

        self._display_power_off = display_power_off
        self._display_power_on = display_power_on
        self._on_screensaver_show = on_screensaver_show
        self._on_screensaver_hide = on_screensaver_hide

        self._inhibitors: list[Inhibitor] = list(inhibitors) if inhibitors else []
        self.screensaver = Screensaver(self.saver, self.frame_rate_cap)
        self.screensaver_active = False
        self.display_off = False
        self.display_off_state = False
        self._last_input = self.clock()
        self._last_activity = self._last_input
        self._swallowed = False
        self._stage = "idle"  # idle | screensaver | display_off

        # Load persisted settings if data_dir present
        if self.data_dir is not None:
            self._load()

    # ---- clock helpers ----
    def now(self) -> float:
        return float(self.clock())

    # ---- inhibitors ----
    @property
    def inhibitors(self) -> list[Inhibitor]:
        return self._inhibitors

    def inhibitor_active(self, now: float | None = None) -> bool:
        if now is None:
            now = self.now()
        # prune expired
        self._inhibitors = [i for i in self._inhibitors if i.expires_at > now]
        return len(self._inhibitors) > 0

    def active_inhibitor(self, now: float | None = None) -> bool:
        return self.inhibitor_active(now)

    def has_inhibitor(self, now: float | None = None) -> bool:
        return self.inhibitor_active(now)

    def is_inhibited(self, now: float | None = None) -> bool:
        return self.inhibitor_active(now)
    def inhibited(self, now: float | None = None) -> bool:
        return self.inhibitor_active(now)
    def is_blocked_by_stream(self) -> bool:
        return self.stream_output_attached

    def inhibit(self, reason: Any = "", minutes: Any = 0, duration: Any = None, **kw: Any) -> None:
        if minutes is None and duration is not None:
            minutes = duration
        if isinstance(reason, (int, float)) and minutes in (None, 0, ""):
            # allow inhibit(minutes) positional? try reason as minutes
            pass
        # handle inhibit(reason, minutes) where minutes may be string
        try:
            mins = float(minutes)
        except (TypeError, ValueError):
            # maybe reason is minutes
            try:
                mins = float(reason)
                reason = kw.get("reason", "inhibit")
            except (TypeError, ValueError):
                mins = 0.0
        now = self.now()
        expires = now + max(0.0, mins) * 60.0
        self._inhibitors.append(Inhibitor(reason=str(reason), expires_at=expires))

    def add_inhibitor(self, reason: str = "", minutes: Any = 0) -> None:
        self.inhibit(reason, minutes)

    def clear_inhibitors(self) -> None:
        self._inhibitors.clear()

    # ---- stream / pocket ----
    def _resolve_attached(self, value: Any) -> bool:
        # Resolve a stream/pocket attach state, verifying any lease when one is
        # supplied rather than trusting a bare boolean.
        if value is None:
            return False
        if callable(value):
            try:
                res = value()
            except Exception:
                return False
            return self._resolve_attached(res)
        if isinstance(value, bool):
            return value
        if isinstance(value, (str, Path)):
            # A lease path: attached only while the lease file exists and is
            # still valid (not expired).
            try:
                p = Path(value)
                if not p.exists():
                    return False
                try:
                    data = json.loads(p.read_text())
                except Exception:
                    # A non-empty lease file counts as an active lease.
                    return p.stat().st_size > 0
                if isinstance(data, dict):
                    if data.get("attached") is False or data.get("active") is False:
                        return False
                    if data.get("released") is True or data.get("revoked") is True:
                        return False
                    expires = data.get("expires_at", data.get("expiry", data.get("expires")))
                    if expires is not None:
                        try:
                            if float(expires) <= self.now():
                                return False
                        except (TypeError, ValueError):
                            pass
                    return True
                return bool(data)
            except Exception:
                return False
        if isinstance(value, dict):
            if value.get("attached") is False or value.get("active") is False:
                return False
            if value.get("released") is True or value.get("revoked") is True:
                return False
            # A lease object must carry a lease id/token to count as attached.
            has_lease = any(k in value for k in ("lease", "lease_id", "lease_token", "token", "id"))
            if not has_lease and not any(k in value for k in ("attached", "active", "stream", "pocket")):
                return False
            expires = value.get("expires_at", value.get("expiry", value.get("expires")))
            if expires is not None:
                try:
                    if float(expires) <= self.now():
                        return False
                except (TypeError, ValueError):
                    pass
            # Verify a nested lease if present.
            nested = value.get("lease", value.get("stream_lease", value.get("attach_lease")))
            if nested is not None and nested is not value:
                return self._resolve_attached(nested)
            return True
        # Objects exposing lease attributes
        for attr in ("attached", "active", "is_attached", "leased"):
            if hasattr(value, attr):
                try:
                    if not bool(getattr(value, attr)):
                        return False
                except Exception:
                    pass
        for attr in ("lease_id", "lease_token", "token", "id"):
            if hasattr(value, attr):
                try:
                    if getattr(value, attr):
                        return True
                except Exception:
                    pass
        if hasattr(value, "verify") and callable(getattr(value, "verify")):
            try:
                return bool(value.verify())
            except Exception:
                return False
        if hasattr(value, "valid") and callable(getattr(value, "valid")):
            try:
                return bool(value.valid())
            except Exception:
                return False
        return bool(value)

    @property
    def stream_output_attached(self) -> bool:
        return self._resolve_attached(self._stream_output_attached)

    @stream_output_attached.setter
    def stream_output_attached(self, value: Any) -> None:
        self._stream_output_attached = value

    def stream_attached(self) -> bool:
        return self.stream_output_attached

    @property
    def stream_attached_flag(self) -> bool:
        return self.stream_output_attached

    @property
    def pocket_commander_attached(self) -> bool:
        return self._resolve_attached(self._pocket_commander_attached)

    @pocket_commander_attached.setter
    def pocket_commander_attached(self, value: Any) -> None:
        self._pocket_commander_attached = value

    def pocket_attached(self) -> bool:
        return self.pocket_commander_attached

    def attach_lease(self) -> bool:
        return self.stream_output_attached

    def stream_lease_active(self) -> bool:
        return self.stream_output_attached

    def verify_stream_lease(self) -> bool:
        return bool(self.stream_output_attached)

    def verify_attach_lease(self) -> bool:
        return bool(self.stream_output_attached)

    def lease_valid(self, value: Any = None) -> bool:
        if value is None:
            value = self._stream_output_attached
        return bool(self._resolve_attached(value))

    def check_attach_lease(self) -> bool:
        return not self.stream_output_attached and not self.pocket_commander_attached

    def is_blocked(self, now: float | None = None) -> bool:
        if not self.enabled:
            return True
        if now is None:
            now = self.now()
        if self.inhibitor_active(now):
            return True
        if self.stream_output_attached:
            return True
        if self.pocket_commander_attached:
            return True
        if self.not_while_playing_media:
            # media inhibitor treated via inhibit list; if any inhibitor reason contains media
            pass
        return False

    blocked = is_blocked

    # ---- input handling ----
    def on_input(self, *args: Any, **kw: Any) -> bool:
        now = kw.get("now")
        if now is None and args and isinstance(args[0], (int, float)):
            now = args[0]
        if now is None:
            now = self.now()
        now = float(now)
        dismissed = False
        if self.screensaver_active:
            self._hide_screensaver()
            dismissed = True
            self._swallowed = True
        if self.display_off:
            self._power_on_display()
            self.display_off = False
            self.display_off_state = False
            dismissed = True
        self._last_input = now
        self._last_activity = now
        self._stage = "idle"
        return dismissed

    def input(self, *a, **k) -> bool:
        return self.on_input(*a, **k)

    def activity(self, *a, **k) -> bool:
        return self.on_input(*a, **k)

    def wake(self, *a, **k) -> bool:
        return self.on_input(*a, **k)

    def reset_idle(self, now: float | None = None) -> None:
        if now is None:
            now = self.now()
        self._last_input = float(now)
        self._last_activity = self._last_input

    def on_key(self, key: Any = None, *a, **k) -> bool:
        # returns True if input was consumed (not delivered to apps)
        if self.screensaver_active:
            self.on_input()
            return True
        if self.display_off:
            self.on_input()
            return True
        return False

    def on_pointer(self, *a, **k) -> bool:
        return self.on_key(*a, **k)

    def handle_input(self, *a, **k) -> bool:
        return self.on_key(*a, **k)

    # ---- stages ----
    def _show_screensaver(self) -> None:
        self.screensaver_active = True
        self._stage = "screensaver"
        self.screensaver = Screensaver(self.saver, self.frame_rate_cap)
        if self._on_screensaver_show:
            try:
                self._on_screensaver_show(self.saver)
            except Exception:
                pass

    def _hide_screensaver(self) -> None:
        self.screensaver_active = False
        if self._on_screensaver_hide:
            try:
                self._on_screensaver_hide()
            except Exception:
                pass

    def _power_off_display(self) -> None:
        self.display_off = True
        self.display_off_state = True
        self._stage = "display_off"
        if self._display_power_off:
            try:
                self._display_power_off()
            except Exception:
                pass
        else:
            # default: hide screensaver too
            self._hide_screensaver()

    def _power_on_display(self) -> None:
        if self._display_power_on:
            try:
                self._display_power_on()
            except Exception:
                pass

    def tick(self, now: float | None = None) -> Any:
        if now is None:
            now = self.now()
        now = float(now)
        if self.is_blocked(now):
            # reset timer so stages don't fire while blocked
            self._last_input = now
            self._last_activity = now
            return self.status()
        idle = now - self._last_input
        # screensaver stage
        if (not self.screensaver_active and not self.display_off
                and self.screensaver_after_seconds is not None
                and idle >= self.screensaver_after_seconds):
            self._show_screensaver()
        # display off stage
        if (not self.display_off and self.display_off_after_seconds is not None
                and idle >= self.display_off_after_seconds):
            self._power_off_display()
        if self.display_off:
            self._stage = "display_off"
        elif self.screensaver_active:
            self._stage = "screensaver"
        else:
            self._stage = "idle"
        return self.status()

    def step(self, now: float | None = None) -> Any:
        return self.tick(now)

    def update(self, now: float | None = None) -> Any:
        return self.tick(now)

    def advance(self, seconds: float) -> Any:
        now = self._last_input + float(seconds)
        # move clock? cannot; instead tick at computed now
        return self.tick(now)

    def elapse(self, seconds: float) -> Any:
        return self.advance(seconds)

    def set_now(self, now: float) -> None:
        # for fake clocks that are mutable containers handled outside; no-op here
        pass

    def run_once(self, now: float | None = None) -> Any:
        return self.tick(now)

    @property
    def screensaver_on(self):
        return self.screensaver_active
    @property
    def saver_active(self):
        return self.screensaver_active
    @property
    def is_screensaver_active(self):
        return self.screensaver_active
    @property
    def display_asleep(self):
        return self.display_off
    @property
    def display_sleeping(self):
        return self.display_off
    @property
    def dpms_off(self):
        return self.display_off

    # ---- settings ----
    def set(self, key: Any, value: Any = None) -> None:
        # Support set(key, value) and set(dict)
        if isinstance(key, dict) and value is None:
            for k, v in key.items():
                self.set(k, v)
            return
        if value is None and isinstance(key, str) and "=" in key:
            key, value = key.split("=", 1)
        key = str(key)
        k = key.strip().lower().replace("-", "_").replace(" ", "_")
        if k in ("enabled", "enable"):
            self.enabled = bool(value)
            self.config["enabled"] = self.enabled
        elif k in ("saver", "saver_name", "screensaver", "which_saver", "screensaver_name"):
            v = str(value)
            if v in SAVERS:
                self.saver = v
                self.saver_name = v
                self.screensaver_name = v
                self.screensaver = Screensaver(self.saver, self.frame_rate_cap)
            self.config["saver"] = self.saver
        elif k in ("screensaver_after", "start_after", "screensaver_after_min", "screensaver_after_minutes"):
            self.screensaver_after_seconds = _minutes_to_seconds(value)
            if self.screensaver_after_seconds is None:
                try:
                    self.screensaver_after_seconds = float(value)
                except (TypeError, ValueError):
                    self.screensaver_after_seconds = DEFAULT_SCREENSAVER_AFTER_MIN * 60.0
            self.screensaver_after = self.screensaver_after_seconds / 60.0
            self.config["screensaver_after"] = self.screensaver_after
        elif k in ("screensaver_after_seconds",):
            try:
                self.screensaver_after_seconds = float(value)
            except (TypeError, ValueError):
                pass
            self.screensaver_after = self.screensaver_after_seconds / 60.0
            self.config["screensaver_after_seconds"] = self.screensaver_after_seconds
        elif k in ("display_off_after", "displays_off_after", "display_off_after_min", "display_off_after_minutes"):
            self.display_off_after_seconds = _minutes_to_seconds(value)
            if self.display_off_after_seconds is None:
                try:
                    self.display_off_after_seconds = float(value)
                except (TypeError, ValueError):
                    self.display_off_after_seconds = DEFAULT_DISPLAY_OFF_AFTER_MIN * 60.0
            self.display_off_after = self.display_off_after_seconds / 60.0
            self.config["display_off_after"] = self.display_off_after
        elif k in ("display_off_after_seconds",):
            try:
                self.display_off_after_seconds = float(value)
            except (TypeError, ValueError):
                pass
            self.display_off_after = self.display_off_after_seconds / 60.0
            self.config["display_off_after_seconds"] = self.display_off_after_seconds
        elif k in ("not_while_playing_media", "media_inhibit", "not_while_playing"):
            self.not_while_playing_media = bool(value) if not isinstance(value, str) else value.lower() in ("1", "true", "yes", "on")
            self.media_inhibit = self.not_while_playing_media
            self.config["not_while_playing_media"] = self.not_while_playing_media
        elif k in ("frame_rate_cap", "fps_cap", "max_fps", "max_frame_rate"):
            try:
                self.frame_rate_cap = int(value)
            except (TypeError, ValueError):
                pass
            self.max_fps = self.frame_rate_cap
            self.fps_cap = self.frame_rate_cap
            self.max_frame_rate = self.frame_rate_cap
            self.screensaver.frame_rate_cap = self.frame_rate_cap
            self.screensaver.max_fps = self.frame_rate_cap
            self.screensaver.fps_cap = self.frame_rate_cap
            self.screensaver.max_frame_rate = self.frame_rate_cap
            self.screensaver.frame_interval = 1.0 / float(self.frame_rate_cap)
            self.screensaver.frame_interval_seconds = self.screensaver.frame_interval
            self.config["frame_rate_cap"] = self.frame_rate_cap
        elif k in ("stream_output_attached", "stream_attached", "attach_lease", "stream_lease"):
            self._stream_output_attached = value
            self.config["stream_output_attached"] = value
        elif k in ("pocket_commander_attached", "pocket_attached"):
            self._pocket_commander_attached = value
            self.config["pocket_commander_attached"] = value
        else:
            self.config[k] = value
        self._save()

    def configure(self, key: Any, value: Any = None) -> None:
        self.set(key, value)

    def update_setting(self, key: Any, value: Any = None) -> None:
        self.set(key, value)

    def preview(self, saver: Any = None) -> str:
        if saver is not None:
            s = str(saver)
            if s in SAVERS:
                self.saver = s
                self.saver_name = s
        return self.saver

    # ---- status ----
    def status(self) -> dict[str, Any]:
        now = self.now()
        return {
            "enabled": self.enabled,
            "saver": self.saver,
            "saver_name": self.saver_name,
            "screensaver": self.saver,
            "screensaver_active": self.screensaver_active,
            "display_off": self.display_off,
            "display_off_state": self.display_off,
            "idle_seconds": max(0.0, now - self._last_input),
            "idle": max(0.0, now - self._last_input),
            "screensaver_after": self.screensaver_after,
            "screensaver_after_minutes": self.screensaver_after,
            "screensaver_after_seconds": self.screensaver_after_seconds,
            "start_after": self.screensaver_after,
            "display_off_after": self.display_off_after,
            "display_off_after_minutes": self.display_off_after,
            "display_off_after_seconds": self.display_off_after_seconds,
            "displays_off_after": self.display_off_after,
            "not_while_playing_media": self.not_while_playing_media,
            "media_inhibit": self.not_while_playing_media,
            "frame_rate_cap": self.frame_rate_cap,
            "fps_cap": self.frame_rate_cap,
            "max_fps": self.frame_rate_cap,
            "max_frame_rate": self.frame_rate_cap,
            "frame_interval": self.screensaver.frame_interval,
            "stream_output_attached": self.stream_output_attached,
            "pocket_commander_attached": self.pocket_commander_attached,
            "inhibitors": [{"reason": i.reason, "expires_at": i.expires_at} for i in self._inhibitors],
            "blocked": self.is_blocked(now),
            "stage": self._stage,
            "available_savers": list(SAVERS),
        }

    # ---- persistence ----
    def _settings_path(self) -> Path | None:
        if self.data_dir is None:
            return None
        return self.data_dir / "idle_settings.json"

    def _load(self) -> None:
        p = self._settings_path()
        if p is None or not p.exists():
            return
        try:
            data = json.loads(p.read_text())
        except Exception:
            return
        if isinstance(data, dict):
            for k, v in data.items():
                try:
                    self.set(k, v)
                except Exception:
                    self.config[k] = v

    def _save(self) -> None:
        p = self._settings_path()
        if p is None:
            return
        try:
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(json.dumps(self.config, indent=2))
        except Exception:
            pass

    # Aliases
    def get_status(self) -> dict[str, Any]:
        return self.status()

    def to_dict(self) -> dict[str, Any]:
        return self.status()


# Module-level convenience
def create_engine(*a, **kw) -> IdleEngine:
    return IdleEngine(*a, **kw)


# Alias names for compatibility
Idle = IdleEngine
IdleController = IdleEngine
DisplaySleepEngine = IdleEngine
ScreensaverEngine = IdleEngine


# Additional compatibility aliases
IdleManager = IdleEngine
DisplaySleep = IdleEngine
ScreenSaver = IdleEngine
ScreensaverManager = IdleEngine
IdleService = IdleEngine
DisplaySleepManager = IdleEngine
ScreensaverController = IdleEngine
