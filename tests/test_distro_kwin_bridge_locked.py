"""tsk-um3td6: the KWin bridge's screenshot verbs refuse a locked session.

KWin refuses ScreenShot2 captures while the session is locked, and the
spectacle call the bridge makes then hangs waiting for a reply that never
comes. The bridge must answer "screen is locked" up front instead. These
tests drive the refusal decision with a stubbed org.freedesktop.ScreenSaver
(no session bus needed) and pin, structurally, that the dbus Run method
consults the lock check before it launches a command.
"""
from __future__ import annotations

import ast
import importlib.util
import sys
import types
from importlib.machinery import SourceFileLoader
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
BRIDGE = REPO / "native" / "kwin" / "bridge" / "taos-kwin-bridge"


def load_bridge():
    """Import the bridge script (a stdlib-only standalone program) by path."""
    loader = SourceFileLoader("taos_kwin_bridge_under_test", str(BRIDGE))
    spec = importlib.util.spec_from_loader(loader.name, loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod


class _StubDBus(types.ModuleType):
    """A sys.modules['dbus'] stand-in whose ScreenSaver answer the test sets.

    Mirrors the call shape the bridge uses: dbus.SessionBus().get_object(...),
    dbus.Interface(proxy, iface), then iface.GetActive(). ``raise_on_bus``
    makes SessionBus fail, the no-screensaver-service case.
    """

    def __init__(self, active: bool = False, raise_on_bus: bool = False):
        super().__init__("dbus")
        self.active = active
        self.raise_on_bus = raise_on_bus
        self.bus_calls = 0

    def SessionBus(self):
        self.bus_calls += 1
        if self.raise_on_bus:
            raise RuntimeError("no session bus")
        return self

    def get_object(self, name, path):
        return self

    def Interface(self, proxy, iface):
        return self

    def GetActive(self):
        return self.active


@pytest.fixture
def stub_dbus(monkeypatch):
    def _install(active=False, raise_on_bus=False):
        stub = _StubDBus(active=active, raise_on_bus=raise_on_bus)
        monkeypatch.setitem(sys.modules, "dbus", stub)
        return stub
    return _install


# ---------------------------------------------------------------- the decision

def test_locked_refusal_when_stub_screen_saver_says_active(stub_dbus):
    mod = load_bridge()
    stub_dbus(active=True)
    for verb in ("screenshot", "screenshot-region"):
        msg = mod.locked_refusal(verb)
        assert msg is not None, f"{verb} was not refused while locked"
        assert "screen is locked" in msg, msg


def test_no_refusal_when_unlocked(stub_dbus):
    mod = load_bridge()
    stub_dbus(active=False)
    assert mod.locked_refusal("screenshot") is None
    assert mod.locked_refusal("screenshot-region") is None


def test_only_screenshot_verbs_touch_the_lock_check(stub_dbus):
    """The lock check is scoped to the screenshot verbs; nothing else asks."""
    mod = load_bridge()
    stub = stub_dbus(active=True)
    for verb in ("terminal", "launcher", "volume-up", "lock", "display-wake"):
        assert mod.locked_refusal(verb) is None, f"{verb} must not be refused"
    assert stub.bus_calls == 0, "a non-screenshot verb queried the screensaver"


def test_lock_check_fails_open_when_screensaver_unreachable(stub_dbus):
    """No lock service must never block a screenshot: the check answers False."""
    mod = load_bridge()
    stub_dbus(raise_on_bus=True)
    assert mod.screen_locked() is False
    assert mod.locked_refusal("screenshot") is None


def test_screen_locked_reflects_the_stub(stub_dbus):
    mod = load_bridge()
    stub_dbus(active=True)
    assert mod.screen_locked() is True
    stub_dbus(active=False)
    assert mod.screen_locked() is False


# ---------------------------------------------------------------- the wiring

def _find_func(tree, name):
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name == name:
            return node
    return None


def test_run_method_consults_the_lock_check_before_launching():
    """Inside the dbus Run method, the refusal is evaluated before the command is started."""
    tree = ast.parse(BRIDGE.read_text())
    run = _find_func(tree, "Run")
    assert run is not None, "no Run method found in the bridge"

    starter = _find_func(tree, "start_command")
    assert starter is not None, "no start_command in the bridge"
    assert any(isinstance(n, ast.Attribute) and n.attr == "Popen" for n in ast.walk(starter)), \
        "start_command does not launch anything"

    refusal_line = start_line = None
    for node in ast.walk(run):
        if isinstance(node, ast.Call):
            func = node.func
            if isinstance(func, ast.Name) and func.id == "locked_refusal":
                refusal_line = node.lineno
            elif isinstance(func, ast.Name) and func.id == "start_command":
                start_line = node.lineno
            assert not (isinstance(func, ast.Attribute) and func.attr == "Popen"), "Run starts a command by itself"
    assert refusal_line is not None, "Run does not call locked_refusal"
    assert start_line is not None, "Run does not launch a command"
    assert refusal_line < start_line, "the lock check must run before the command is started"


def test_locked_message_constant_is_the_clear_error():
    mod = load_bridge()
    assert mod.LOCKED_MESSAGE.strip().lower().startswith("screen is locked")