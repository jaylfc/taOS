"""tsk-vnrlsx: `taos-window home`, the phone's home button.

The command line asks the bridge for the "home" verb and reports what it answers;
the KWin script behind the verb puts every open app away and leaves the shell's own
surfaces (the bar, the home screen) alone.
"""
from __future__ import annotations

import importlib.util
import json
import shutil
import subprocess
import sys
import types
from importlib.machinery import SourceFileLoader
from pathlib import Path

import pytest

BRIDGE = Path(__file__).resolve().parents[1] / "native" / "kwin" / "bridge" / "taos-kwin-bridge"


@pytest.fixture
def bridge(monkeypatch):
    dbus = types.ModuleType("dbus")
    dbus.DBusException = type("DBusException", (Exception,), {})
    monkeypatch.setitem(sys.modules, "dbus", dbus)
    loader = SourceFileLoader("taos_kwin_bridge_home_test", str(BRIDGE))
    spec = importlib.util.spec_from_loader(loader.name, loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod


class _Iface:
    def __init__(self, answer):
        self.answer, self.calls = answer, []

    def Get(self):
        return json.dumps({"windows": [], "spaces": [], "last_minimised": []})

    def Verb(self, verb, uuid, arg, timeout=None):
        self.calls.append((verb, uuid, arg))
        return self.answer


@pytest.mark.parametrize("answer, rc", [("ok", 0), ("timeout", 1)])
def test_home_command_asks_the_bridge_and_reports_its_answer(bridge, monkeypatch, capsys, answer, rc):
    iface = _Iface(answer)
    monkeypatch.setattr(bridge, "bridge_iface", lambda: iface)
    assert bridge.cli(["home"]) == rc
    assert iface.calls == [("home", "", "")]
    assert ("timeout" in capsys.readouterr().err) == (rc == 1)


@pytest.mark.skipif(shutil.which("node") is None, reason="needs node to run the KWin script")
def test_home_script_minimises_the_apps_and_nothing_else(bridge):
    windows = [
        {"internalId": "app", "normalWindow": True, "minimizable": True, "minimized": False},
        {"internalId": "away", "normalWindow": True, "minimizable": True, "minimized": True},
        {"internalId": "bar", "normalWindow": False, "minimizable": True, "minimized": False},
        {"internalId": "fixed", "normalWindow": True, "minimizable": False, "minimized": False},
    ]
    script = bridge.VERB_JS % {"tok": '"t"', "verb": '"home"', "uuid": '""', "arg": '""'}
    js = ("const wl = %s, said = [];"
          "const workspace = { windowList: () => wl };"
          "const callDBus = (...a) => said.push(a.slice(-2));"
          "%s;console.log(JSON.stringify([wl.filter(w => w.minimized).map(w => w.internalId), said]))"
          % (json.dumps(windows), script))
    out = subprocess.run(["node", "-e", js], capture_output=True, text=True, timeout=30)
    assert out.returncode == 0, out.stderr
    minimised, said = json.loads(out.stdout)
    assert minimised == ["app", "away"]
    assert said == [["t", "ok"]]
