"""tsk-kbe3dp: every window the KWin bridge lists says where it runs.

The bridge daemon reads the window's pid under /proc. A window of an app group arrives through the
container runtime's socket proxy (`incusd forkproxy`), so KWin gives the proxy's pid, and the container is
the one the listening side's process is in. The tests drive the real daemon (its Update method, as the
KWin script calls it) and the real `taos-window list --json`, over a made-up /proc.
"""
from __future__ import annotations

import importlib.util
import json
import sys
import types
from importlib.machinery import SourceFileLoader
from pathlib import Path

import pytest

BRIDGE = Path(__file__).resolve().parents[1] / "native" / "kwin" / "bridge" / "taos-kwin-bridge"


class Proc:
    """A made-up /proc: just the three files the bridge reads."""

    def __init__(self, root: Path):
        self.root = root

    def add(self, pid, argv, cgroup="0::/user.slice/user-1000.slice/session-1.scope", start=100):
        d = self.root / str(pid)
        d.mkdir(exist_ok=True)
        (d / "cmdline").write_bytes(b"".join(a.encode() + b"\0" for a in argv))
        if cgroup is not None:
            (d / "cgroup").write_text(cgroup + "\n")
        fields = ["S"] + ["0"] * 18 + [str(start)] + ["0"] * 5
        (d / "stat").write_text("%d (a) name)) %s\n" % (pid, " ".join(fields)))

    def container(self, init_pid, name):
        self.add(init_pid, ["/sbin/init"], cgroup="0::/lxc.payload.%s/init.scope" % name)

    def proxy(self, pid, init_pid, start=100):
        self.add(pid, ["/usr/libexec/incus/incusd", "forkproxy", "--", str(init_pid), "3",
                       "unix:/var/lib/taos/session/wl-0000", "3381", "4", "unix:/run/user/1000/wayland-1",
                       "1000", "1000", "0700", "1000", "1000"],
                 cgroup="0::/system.slice/incus.service", start=start)


@pytest.fixture
def session(monkeypatch, tmp_path):
    """The bridge daemon, started with stand-ins for dbus and GLib; returns (module, daemon object, proc)."""
    started = []

    class Object:
        def __init__(self, *a, **k):
            started.append(self)

    def passthrough(*a, **k):
        return lambda f: f

    dbus = types.ModuleType("dbus")
    dbus.DBusException = type("DBusException", (Exception,), {})
    dbus.SessionBus = lambda: types.SimpleNamespace(watch_name_owner=lambda *a: None)
    dbus.Interface = lambda *a: None
    service = types.ModuleType("dbus.service")
    service.Object, service.method, service.signal = Object, passthrough, passthrough
    service.BusName = lambda *a, **k: None
    dbus.service = service
    mainloop = types.ModuleType("dbus.mainloop")
    glib_loop = types.ModuleType("dbus.mainloop.glib")
    glib_loop.DBusGMainLoop = lambda **k: None
    gi = types.ModuleType("gi")
    repo = types.ModuleType("gi.repository")
    repo.GLib = types.SimpleNamespace(MainLoop=lambda: types.SimpleNamespace(run=lambda: None),
                                      timeout_add=lambda *a: None)
    for name, mod in (("dbus", dbus), ("dbus.service", service), ("dbus.mainloop", mainloop),
                      ("dbus.mainloop.glib", glib_loop), ("gi", gi), ("gi.repository", repo)):
        monkeypatch.setitem(sys.modules, name, mod)
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path))
    proc = Proc(tmp_path / "proc")
    proc.root.mkdir()
    monkeypatch.setenv("TAOS_KWIN_BRIDGE_PROC", str(proc.root))
    loader = SourceFileLoader("taos_kwin_bridge_location_test", str(BRIDGE))
    spec = importlib.util.spec_from_loader(loader.name, loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    mod.daemon()
    return mod, started[0], proc


def listed(session, capsys, monkeypatch, pids):
    """Push windows with these pids as the KWin script does; return {pid: location} from `taos-window list`."""
    mod, daemon, _ = session
    daemon.Update(json.dumps({"windows": [
        {"uuid": "{%07x0-0000-0000-0000-000000000000}" % (n + 1), "res_class": "chromium", "pid": pid,
         "title": "w%d" % n} for n, pid in enumerate(pids)], "spaces": [], "last_minimised": []}))
    monkeypatch.setattr(mod, "bridge_iface", lambda: daemon)
    capsys.readouterr()
    assert mod.cli(["list", "--json"]) == 0
    return {w["pid"]: w.get("location") for w in json.loads(capsys.readouterr().out)}


def test_a_window_on_the_computer_and_one_in_a_group(session, capsys, monkeypatch):
    proc = session[2]
    proc.add(50, ["/usr/lib/chromium/chromium"])
    proc.container(900, "appgroup-internet-apps")
    proc.proxy(60, 900)
    assert listed(session, capsys, monkeypatch, [50, 60]) == {50: "host", 60: "app-group:internet-apps"}


@pytest.mark.parametrize("container, location", [
    ("user-apps", "app-group:default"),                       # the default group's container
    ("appgroup-office", "app-group:office"),                  # two groups, two places
    ("user-1000_appgroup-office", "app-group:office"),        # a person's own incus project
    ("agent-stan", "container:agent-stan"),                   # any other container is not the computer
])
def test_the_container_name_says_the_place(session, capsys, monkeypatch, container, location):
    proc = session[2]
    proc.container(900, container)
    proc.proxy(60, 900)
    assert listed(session, capsys, monkeypatch, [60]) == {60: location}


def test_a_process_of_a_container_that_reaches_the_socket_itself(session, capsys, monkeypatch):
    session[2].add(70, ["foot"], cgroup="0::/lxc.payload.appgroup-office/system.slice/x.scope")
    assert listed(session, capsys, monkeypatch, [70]) == {70: "app-group:office"}


def test_what_cannot_be_known_is_unknown_never_the_computer(session, capsys, monkeypatch):
    proc = session[2]
    proc.proxy(60, 901)                                       # the container's init is gone
    proc.proxy(61, 902)
    proc.add(902, ["/sbin/init"])                             # the listening side is in no container
    proc.add(62, ["/usr/libexec/incus/incusd", "forkproxy"])  # a proxy line that cannot be read
    proc.add(63, ["x"], cgroup=None)                          # no cgroup to read
    proc.add(64, [])                                          # no command line
    got = listed(session, capsys, monkeypatch, [0, 60, 61, 62, 63, 64, 4000])
    assert got == {pid: "" for pid in (0, 60, 61, 62, 63, 64, 4000)}


def test_a_reused_pid_is_looked_up_again_and_a_known_one_is_not(session, capsys, monkeypatch):
    proc = session[2]
    proc.container(900, "appgroup-internet-apps")
    proc.proxy(60, 900, start=100)
    assert listed(session, capsys, monkeypatch, [60]) == {60: "app-group:internet-apps"}
    (proc.root / "900" / "cgroup").write_text("0::/lxc.payload.appgroup-other/init.scope\n")
    # same pid, same start time: the cached answer (a new window of the same process costs nothing)
    assert listed(session, capsys, monkeypatch, [60, 60]) == {60: "app-group:internet-apps"}
    proc.add(60, ["foot"], start=200)                         # the pid now belongs to another process
    assert listed(session, capsys, monkeypatch, [60]) == {60: "host"}


def test_an_unknown_answer_is_not_cached(session, capsys, monkeypatch):
    proc = session[2]
    proc.proxy(60, 900)
    assert listed(session, capsys, monkeypatch, [60]) == {60: ""}
    proc.container(900, "appgroup-internet-apps")
    assert listed(session, capsys, monkeypatch, [60, 60]) == {60: "app-group:internet-apps"}


def test_bool_pid_is_unknown(session):
    mod, _, proc = session
    loc = mod.window_location().Locator(str(proc.root))
    assert loc.location(True) == ""
    assert loc.location(False) == ""
