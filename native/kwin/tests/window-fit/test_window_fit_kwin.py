#!/usr/bin/python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The window-fit rule in a real KWin (virtual outputs, no screen needed).

The kwin component is installed into an empty root with install.sh, the real bridge daemon loads its KWin
scripts, and wlclient.py plays the dock and apps that size themselves as Chromium does. Chromium itself is
run too when it is installed.

Needs kwin_wayland, dbus-daemon, dbus-send, python3-dbus and python3-gi. Without kwin_wayland the run
is skipped (exit 0) unless TAOS_TEST_REQUIRE_KWIN=1.
TAOS_TEST_REQUIRE_CHROMIUM=1 fails a run without Chromium; TAOS_TEST_CHROMIUM_ARGS adds to its command line
(a CI container needs --no-sandbox).

    python3 native/kwin/tests/window-fit/test_window_fit_kwin.py
"""
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
KWIN_DIR = os.path.dirname(os.path.dirname(HERE))
CLIENT = os.path.join(HERE, "wlclient.py")
SUPERVISOR = os.path.join(os.path.dirname(KWIN_DIR), "shell", "taos-shell-session")
DOCK = 66          # what the stand-in dock reserves
W, H = 3840, 1200
PROBE = """
var out = [];
workspace.windowList().forEach(function (w) {
    if (!w.normalWindow) return;
    var f = w.frameGeometry, a = workspace.clientArea(KWin.MaximizeArea, w);
    out.push({ app: String(w.resourceClass), x: f.x, y: f.y, w: f.width, h: f.height, fs: w.fullScreen,
               max: w.maximizeMode, output: String(w.output.name), area: [a.x, a.y, a.width, a.height] });
});
print("PROBE %s " + JSON.stringify(out));
%s
"""


class Session:
    """A private KWin with a dock and the bridge daemon."""

    def __init__(self, root, outputs=1, scale=1, profile="desktop", dock=DOCK, start_bridge=True,
                 supervised=False, kwinrc="[Windows]\nPlacement=Centered\n", extra_env=None,
                 extra_configs=None):
        self.dir = tempfile.mkdtemp(prefix="taos-fit-")
        self.procs = []
        self.seq = 0
        self.supervised = supervised
        run = os.path.join(self.dir, "run")
        os.mkdir(run, 0o700)
        env = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "HOME": self.dir, "XDG_RUNTIME_DIR": run,
               "XDG_CONFIG_HOME": os.path.join(self.dir, "config"), "XDG_CACHE_HOME": os.path.join(self.dir, "cache"),
               "XDG_DATA_HOME": os.path.join(self.dir, "data"), "TMPDIR": self.dir,
               "QT_LOGGING_RULES": "js.debug=true;kwin_scripting.debug=true", "QT_FORCE_STDERR_LOGGING": "1",
               "TAOS_KWIN_PREFIX": os.path.join(root, "opt/taos/kwin"), "TAOS_KWIN_PROFILE": profile}
        os.makedirs(env["XDG_CONFIG_HOME"])
        env.update(extra_env or {})
        # the terminal key runs "kitty": this one only says that it was run
        stubs = os.path.join(self.dir, "stubs")
        os.mkdir(stubs)
        with open(os.path.join(stubs, "kitty"), "w") as f:
            f.write('#!/bin/sh\necho ran >>"%s/kitty.ran"\n' % self.dir)
        os.chmod(os.path.join(stubs, "kitty"), 0o755)
        env["PATH"] = stubs + ":" + env["PATH"]
        with open(os.path.join(env["XDG_CONFIG_HOME"], "kwinrc"), "w") as f:
            f.write(kwinrc)
        for cfg_name, cfg_text in (extra_configs or {}).items():
            with open(os.path.join(env["XDG_CONFIG_HOME"], cfg_name), "w") as f:
                f.write(cfg_text)
        bus = subprocess.Popen(["dbus-daemon", "--session", "--nofork", "--print-address=1"], env=env,
                               stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
        self.procs.append(bus)
        env["DBUS_SESSION_BUS_ADDRESS"] = bus.stdout.readline().strip()
        self.env = env
        self.log = os.path.join(self.dir, "kwin.log")
        self.spawn(["kwin_wayland", "--virtual", "--width", str(W), "--height", str(H), "--scale", str(scale),
                    "--output-count", str(outputs), "--no-lockscreen", "--socket", "wayland-t"], "kwin.log")
        self.until(lambda: os.path.exists(os.path.join(run, "wayland-t")), "KWin's socket")
        env["WAYLAND_DISPLAY"] = "wayland-t"
        self.until(lambda: self.dbus("/Scripting", "org.freedesktop.DBus.Peer.Ping") is not None, "KWin scripting")
        if dock:
            self.spawn([sys.executable, CLIENT, "dock", str(dock)], "dock.log")
            self.until(lambda: "dock mapped" in self.read("dock.log"), "the dock")
        self.outputs = outputs
        if start_bridge:
            self.start_bridge()

    def start_bridge(self):
        """Start the daemon; with supervised=True through the session's own supervisor, as on a desktop."""
        before = self.read("bridge.log").count("window script loaded: taos-bridge")
        if self.supervised:
            self.supervisor("start")
        else:
            self.spawn([sys.executable, "-I", os.path.join(self.env["TAOS_KWIN_PREFIX"], "bin/taos-kwin-bridge"),
                        "daemon"], "bridge.log")
        self.until(lambda: self.read("bridge.log").count("window script loaded") > before, "the bridge's scripts")
        time.sleep(0.5)

    def supervisor(self, *args):
        env_file = os.path.join(self.dir, "shell.env")
        with open(env_file, "w") as f:
            f.write('TAOS_SHELL_COMPONENTS=taos-kwin-bridge\nTAOS_SHELL_ARGS_TAOS_KWIN_BRIDGE=daemon\n'
                    'TAOS_SHELL_NO_SSO=1\nTAOS_SHELL_NO_PLUGINS=1\nTAOS_SHELL_NO_FIRST_RUN=1\n'
                    'TAOS_SHELL_BIN_DIR=%s/session-bin\n' % self.env["TAOS_KWIN_PREFIX"])
        self.env["TAOS_SHELL_ENV_FILE"] = env_file
        with open(os.path.join(self.dir, "bridge.log"), "ab") as f:
            subprocess.run(["sh", SUPERVISOR, *args], env=self.env, stdout=f, stderr=f, check=True,
                           stdin=subprocess.DEVNULL)

    def bridge_pid(self):
        try:
            with open(os.path.join(self.env["XDG_RUNTIME_DIR"], "taos-shell/taos-kwin-bridge.pid")) as f:
                return int(f.read())
        except (FileNotFoundError, ValueError):
            return 0

    def restart_bridge(self, kill=False):
        before = self.read("bridge.log").count("window script loaded")
        if kill:
            old = self.bridge_pid()
            with open("/proc/%d/cmdline" % old, "rb") as f:   # only ever our own daemon
                if self.env["TAOS_KWIN_PREFIX"].encode() not in f.read():
                    raise RuntimeError("pid %d is not this test's bridge" % old)
            os.kill(old, signal.SIGKILL)   # its own supervisor starts it again
            self.until(lambda: self.bridge_pid() not in (0, old), "a restarted bridge")
        else:
            self.supervisor("stop", "taos-kwin-bridge")
            self.supervisor("start")
        self.until(lambda: self.read("bridge.log").count("window script loaded") > before, "the bridge's scripts")
        time.sleep(1.5)

    def cli(self, *args):
        """`taos-window ...`, started and left to run."""
        return subprocess.Popen([sys.executable, os.path.join(self.env["TAOS_KWIN_PREFIX"], "bin/taos-kwin-bridge"),
                                 "window", *args], env=self.env, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                text=True)

    def listed(self):
        """The windows `taos-window list` knows, as the dock sees them: {app id: window id}."""
        out = self.cli("list", "--json").communicate(timeout=20)[0]
        return {w["app_id"]: str(w["id"]) for w in json.loads(out or "[]")}

    def verbs_work(self, wid):
        """Several verbs at once, as the dock and an agent might send them: each is a one-shot KWin script."""
        procs = [self.cli(verb, wid) for verb in ("minimise", "maximise", "restore", "focus", "minimise")]
        said = [p.communicate(timeout=20)[1].strip() for p in procs]
        return all(p.returncode == 0 for p in procs), said

    def terminal_key_works(self):
        marker = os.path.join(self.dir, "kitty.ran")
        if os.path.exists(marker):
            os.remove(marker)
        subprocess.run(["dbus-send", "--session", "--print-reply", "--dest=org.kde.kglobalaccel", "/component/kwin",
                        "org.kde.kglobalaccel.Component.invokeShortcut", "string:taOS: terminal"], env=self.env,
                       capture_output=True)
        try:
            self.until(lambda: os.path.exists(marker), "terminal", 5)
        except RuntimeError:
            return False
        return True

    def spawn(self, argv, log):
        with open(os.path.join(self.dir, log), "ab") as f:
            p = subprocess.Popen(argv, env=self.env, stdout=f, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL)
        self.procs.append(p)
        return p

    def read(self, log):
        try:
            with open(os.path.join(self.dir, log), errors="replace") as f:
                return f.read()
        except FileNotFoundError:
            return ""

    def until(self, cond, what, seconds=30):
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            if cond():
                return
            time.sleep(0.05)
        raise RuntimeError("no %s after %ss; bridge: %s" % (what, seconds, self.read("bridge.log")[-500:]))

    def dbus(self, path, method, *args):
        r = subprocess.run(["dbus-send", "--session", "--print-reply", "--dest=org.kde.KWin", path, method, *args],
                           env=self.env, capture_output=True, text=True)
        return r.stdout if r.returncode == 0 else None

    def script(self, extra=""):
        """Run a one-shot KWin script; returns the normal windows as they were when it ran."""
        self.seq += 1
        token = "t%d" % self.seq
        path = os.path.join(self.dir, token + ".js")
        with open(path, "w") as f:
            f.write(PROBE % (token, extra))
        out = self.dbus("/Scripting", "org.kde.kwin.Scripting.loadScript", "string:" + path, "string:" + token)
        sid = int(out.split("int32")[1].split()[0])
        self.dbus("/Scripting/Script%d" % sid, "org.kde.kwin.Script.run")
        mark = "PROBE %s " % token
        self.until(lambda: any(mark in l for l in self.read("kwin.log").split("\n")[:-1]), "probe answer")
        self.dbus("/Scripting", "org.kde.kwin.Scripting.unloadScript", "string:" + token)
        return json.loads(self.read("kwin.log").split(mark)[1].split("\n")[0])

    def app(self, appid, size, *args, wait=1.5):
        self.spawn([sys.executable, CLIENT, "app", appid, size, *args], appid + ".log")
        return self.window(appid, wait)

    def window(self, appid, wait=1.5):
        self.until(lambda: any(w["app"] == appid for w in self.script()), "window " + appid)
        time.sleep(wait)
        return next(w for w in self.script() if w["app"] == appid)

    def close(self):
        if self.supervised:
            self.supervisor("stop")
        for p in reversed(self.procs):
            p.terminate()
        for p in self.procs:
            try:
                p.wait(5)
            except subprocess.TimeoutExpired:
                p.kill()
                p.wait()
        shutil.rmtree(self.dir, ignore_errors=True)


def inside(w):
    ax, ay, aw, ah = w["area"]
    return w["x"] >= ax - 1 and w["y"] >= ay - 1 and w["x"] + w["w"] <= ax + aw + 1 and w["y"] + w["h"] <= ay + ah + 1


def expect(cond, what, w):
    if not cond:
        raise AssertionError("%s: %s" % (what, w))


# ------------------------------------------------------------- scenarios
def t_area_has_the_docks_strut(s):
    w = s.app("plain", "800x600")
    expect(w["area"] == [0, 0, W, H - DOCK], "KWin's area does not have the dock's reserved space", w)


def t_oversized_at_map(s):
    w = s.app("big", "1873x1190")
    expect(inside(w) and w["h"] == H - DOCK and w["w"] == 1873, "not fitted above the dock", w)


def t_wider_and_taller(s):
    w = s.app("huge", "4200x1300")
    expect(inside(w) and (w["w"], w["h"]) == (W, H - DOCK), "not fitted", w)


def t_late_size(s):
    w = s.app("late", "800x600", "--after", "3838x1190")
    expect(inside(w) and w["h"] == H - DOCK, "a size committed after the window appeared was not fitted", w)


def t_a_window_that_fits_is_left_alone(s):
    w = s.app("small", "800x600")
    expect((w["x"], w["y"], w["w"], w["h"]) == (1520, (H - DOCK - 600) // 2, 800, 600), "not where KWin put it", w)


def t_full_screen_stays_full_screen(s):
    w = s.app("video", "1873x1190", "--fullscreen")
    expect(w["fs"] and (w["x"], w["y"], w["w"], w["h"]) == (0, 0, W, H), "full screen was touched", w)


def t_maximised_stays_maximised(s):
    w = s.app("max", "1873x1190", "--maximized")
    expect(w["max"] == 3 and (w["w"], w["h"]) == (W, H - DOCK), "maximised was touched", w)


def t_an_app_that_refuses_keeps_its_title_bar_and_is_asked_once(s):
    w = s.app("stubborn", "1873x1190", "--stubborn")
    expect(w["y"] >= w["area"][1] and w["x"] >= w["area"][0], "title bar out of reach", w)
    n = s.read("stubborn.log").count("configure ")
    expect(n <= 4, "configure storm (%d)" % n, w)


def t_minimum_size_larger_than_the_area(s):
    w = s.app("minimum", "4000x1300", "--min", "4000x1300")
    expect((w["x"], w["y"]) == (0, 0) and w["w"] >= 4000 and w["h"] >= 1300, "title bar out of reach", w)


def t_maximised_while_committing_an_oversized_frame(s):
    w = s.app("race", "800x600", "--maximize-late", "4000x1300")
    print("     race: %s; %s" % (w, " / ".join(s.read("race.log").split("\n")[-6:])))
    expect(w["max"] == 3 and (w["x"], w["y"], w["w"], w["h"]) == (0, 0, W, H - DOCK), "maximised at the wrong size", w)


def t_a_layer_surface_opened_after_the_rule_is_left(s):
    # the dock's stand-in again, mapped with the rule loaded: below the usable area, where the rule must leave it
    s.spawn([sys.executable, CLIENT, "dock", "40"], "late-dock.log")
    s.until(lambda: "dock mapped" in s.read("late-dock.log"), "the second dock")
    time.sleep(1)
    s.seq += 1
    out = s.script('workspace.windowList().forEach(function (w) { var f = w.frameGeometry; '
                   'if (f.height === 40) print("LAYER " + w.normalWindow + " " + w.moveable + " " + f.y); });')
    s.until(lambda: "LAYER " in s.read("kwin.log"), "the layer surface")
    normal, moveable, y = s.read("kwin.log").split("LAYER ")[1].split("\n")[0].split()
    print("     layer surface: normalWindow=%s moveable=%s y=%s" % (normal, moveable, y))
    expect(moveable == "false" and int(float(y)) >= H - DOCK - 40, "a layer surface was moved", out)


def t_free_to_move_and_resize_afterwards(s):
    s.app("first", "1873x1190")
    s.app("second", "600x400")     # takes the focus: the first window has been shown and left
    s.script('workspace.windowList().forEach(function (w) { if (String(w.resourceClass) === "first") '
             'w.frameGeometry = { x: -200, y: 900, width: 900, height: 700 }; });')
    w = s.window("first")
    expect((w["x"], w["y"], w["w"], w["h"]) == (-200, 900, 900, 700), "pulled back after it had settled", w)


def chromium(s, name, *args, profile=None):
    """Start Chromium as a site app is started; returns its process and its window once it has settled."""
    extra = os.environ.get("TAOS_TEST_CHROMIUM_ARGS", "").split()
    p = s.spawn([shutil.which("chromium"), "--ozone-platform=wayland",
                 "--user-data-dir=" + (profile or os.path.join(s.dir, name)), "--no-first-run", "--disable-gpu",
                 "--password-store=basic", *extra, *args, "--app=data:text/html,hello"], name + ".log")
    try:
        s.until(lambda: any("chrom" in w["app"].lower() for w in s.script()), "Chromium's window", 60)
    except RuntimeError as e:
        raise RuntimeError("%s; chromium: %s" % (e, s.read(name + ".log")[-500:]))
    time.sleep(6)
    return p, next(w for w in s.script() if "chrom" in w["app"].lower())


def t_chromium_default_size(s):
    w = chromium(s, "c1")[1]
    print("     chromium: %s" % w)
    expect(inside(w), "Chromium is behind the dock", w)


def t_chromium_asking_for_a_tall_window(s):
    w = chromium(s, "c2", "--window-size=1873,1190")[1]
    print("     chromium: %s" % w)
    expect(inside(w), "Chromium is behind the dock", w)


DESKTOP = [t_area_has_the_docks_strut, t_oversized_at_map, t_wider_and_taller, t_late_size,
           t_a_window_that_fits_is_left_alone, t_full_screen_stays_full_screen, t_maximised_stays_maximised,
           t_an_app_that_refuses_keeps_its_title_bar_and_is_asked_once, t_minimum_size_larger_than_the_area,
           t_free_to_move_and_resize_afterwards, t_maximised_while_committing_an_oversized_frame,
           t_a_layer_surface_opened_after_the_rule_is_left]


def t_no_dock_means_the_full_height(root):
    s = Session(root, dock=0)
    try:
        w = s.app("big", "1873x1300")
        expect((w["y"], w["h"]) == (0, H), "an auto-hidden dock must reserve nothing", w)
    finally:
        s.close()


def t_fractional_scale(root):
    s = Session(root, scale=1.25)
    try:
        w = s.app("big", "1873x2000")
        expect(inside(w) and w["h"] == w["area"][3], "not fitted at scale 1.25", w)
    finally:
        s.close()


def t_two_outputs(root):
    s = Session(root, outputs=2)
    try:
        # send new windows to the second output
        s.script("workspace.slotSwitchToNextScreen();")
        w = s.app("big", "1873x1300")
        print("     two outputs: %s" % w)
        expect(w["output"] != "Virtual-0" and inside(w), "not inside the area of its own output", w)
    finally:
        s.close()


def t_windows_already_open_are_left(root):
    s = Session(root, start_bridge=False)
    try:
        before = s.app("older", "1873x1190")
        s.start_bridge()
        w = s.window("older")
        expect(w == before and not inside(w), "a window that was already open was touched", w)
    finally:
        s.close()


def t_phone_profile_unchanged(root):
    s = Session(root, profile="mobile")
    try:
        w = s.app("big", "1873x1190")
        expect(w["h"] == 1190, "the phone session must not have the rule", w)
        expect("taos-window-fit" not in s.read("kwin.log"), "window-fit loaded on the phone", w)
    finally:
        s.close()


def t_chromium_with_an_oversized_window_saved_in_its_profile(root):
    profile = tempfile.mkdtemp(prefix="taos-fit-profile-")
    try:
        # first without the rule, asking for a tall window, which the profile remembers; then as a site app is
        # started again: the same profile and no size on the command line
        for bridge, args in ((False, ["--window-size=1873,1190"]), (True, [])):
            s = Session(root, start_bridge=bridge)
            try:
                p, w = chromium(s, "saved", *args, profile=profile)
                print("     %s the rule: %s" % ("with" if bridge else "without", w))
                expect(inside(w) == bridge, "saved placement, rule=%s" % bridge, w)
                p.terminate()   # a clean exit writes the profile
                p.wait(30)
                if not bridge:
                    with open(os.path.join(profile, "Default", "Preferences")) as f:
                        saved = json.load(f)
                    print("     saved: %s" % saved.get("browser", {}).get("app_window_placement"))
                    expect("app_window_placement" in saved.get("browser", {}), "nothing was saved", w)
            finally:
                s.close()
    finally:
        shutil.rmtree(profile, ignore_errors=True)


def t_a_window_script_that_never_answers_is_an_error_and_not_a_loop(root):
    silent = tempfile.mkdtemp(prefix="taos-fit-silent-")
    try:
        shutil.copytree(root, silent, dirs_exist_ok=True, symlinks=True)
        with open(os.path.join(silent, "opt/taos/kwin/share/kwin-scripts/bridge.js"), "w") as f:
            f.write("print('never reports');\n")
        s = Session(silent, start_bridge=False)
        try:
            s.spawn([sys.executable, "-I", os.path.join(s.env["TAOS_KWIN_PREFIX"], "bin/taos-kwin-bridge"),
                     "daemon"], "bridge.log")
            s.until(lambda: "does not answer" in s.read("bridge.log"), "the final error", 30)
            time.sleep(8)
            log = s.read("bridge.log")
            expect((log.count("did not answer"), log.count("does not answer"), s.read("kwin.log").count("never reports"))
                   == (2, 1, 3), "not three loads and then a stop", log)
        finally:
            s.close()
    finally:
        shutil.rmtree(silent, ignore_errors=True)


def restarts(root, rule):
    """A desktop session whose bridge is restarted twice and killed once: the window list, the taOS keys and
    (when there is a rule to load) the rule must work every time."""
    s = Session(root, supervised=True)
    wrong = []
    try:
        for n, stage in enumerate(("start", "first restart", "second restart", "killed")):
            if n:
                s.restart_bridge(kill=stage == "killed")
            app = "app%d" % n
            w = s.app(app, "1873x1190")
            wid = s.listed().get(app)
            if wid is None:
                wrong.append("%s: taos-window list does not have the new window" % stage)
            else:
                ok, said = s.verbs_work(wid)
                if not ok:
                    wrong.append("%s: taos-window verbs failed: %s" % (stage, said))
            if not s.terminal_key_works():
                wrong.append("%s: the terminal key does nothing" % stage)
            if (w["h"] < 1190) != rule:
                wrong.append("%s: the rule was %s (height %s)" % (stage, "not applied" if rule else "applied", w["h"]))
        expect(not wrong, "; ".join(wrong), "")
    finally:
        s.close()


def with_rule_file(root, text, test):
    """Run test(copy of root) with window-fit.js replaced by text, or removed when text is None."""
    copy = tempfile.mkdtemp(prefix="taos-fit-broken-")
    try:
        shutil.copytree(root, copy, dirs_exist_ok=True, symlinks=True)
        path = os.path.join(copy, "opt/taos/kwin/share/kwin-scripts/window-fit.js")
        os.remove(path)
        if text is not None:
            with open(path, "w") as f:
                f.write(text)
        test(copy)
    finally:
        shutil.rmtree(copy, ignore_errors=True)


def t_bridge_restarts(root):
    restarts(root, rule=True)


def t_bridge_restarts_without_the_rule_file(root):
    with_rule_file(root, None, lambda r: restarts(r, rule=False))


def t_bridge_restarts_with_a_broken_rule(root):
    with_rule_file(root, "this is not ( javascript\n", lambda r: restarts(r, rule=False))


def t_a_missing_rule_does_not_reload_the_window_list(root):
    broken = tempfile.mkdtemp(prefix="taos-fit-broken-")
    try:
        shutil.copytree(root, broken, dirs_exist_ok=True, symlinks=True)
        os.remove(os.path.join(broken, "opt/taos/kwin/share/kwin-scripts/window-fit.js"))
        s = Session(broken)
        try:
            time.sleep(3)
            n = s.read("bridge.log").count("window script loaded: taos-bridge")
            expect(n == 1, "the window bridge was loaded %d times" % n, s.read("bridge.log")[-500:])
            w = s.app("big", "1873x1190")
            expect(w["h"] == 1190, "the rule ran without its file", w)
        finally:
            s.close()
    finally:
        shutil.rmtree(broken, ignore_errors=True)


ALONE = [t_no_dock_means_the_full_height, t_fractional_scale, t_two_outputs, t_windows_already_open_are_left,
         t_phone_profile_unchanged, t_a_missing_rule_does_not_reload_the_window_list, t_bridge_restarts,
         t_bridge_restarts_without_the_rule_file, t_bridge_restarts_with_a_broken_rule,
         t_a_window_script_that_never_answers_is_an_error_and_not_a_loop]


def main():
    if not shutil.which("kwin_wayland"):
        print("SKIP: no kwin_wayland here")
        return 1 if os.environ.get("TAOS_TEST_REQUIRE_KWIN") == "1" else 0
    if not shutil.which("chromium") and os.environ.get("TAOS_TEST_REQUIRE_CHROMIUM") == "1":
        print("FAIL: no chromium here")
        return 1
    root = tempfile.mkdtemp(prefix="taos-fit-root-")
    failed = passed = 0
    only = sys.argv[1:]

    def run(name, fn):
        nonlocal failed, passed
        if only and name not in only:
            return
        try:
            fn()
            passed += 1
            print("ok   " + name, flush=True)
        except Exception as e:
            failed += 1
            print("FAIL %s: %s" % (name, e), flush=True)

    def fresh(test):
        s = Session(root)
        try:
            test(s)
            errors = [l for l in s.read("kwin.log").split("\n") if "window-fit.js:" in l]
            expect(not errors, "the script reported errors", errors)
        finally:
            s.close()

    try:
        subprocess.run(["sh", os.path.join(KWIN_DIR, "install.sh"), "--destdir", root], check=True,
                       stdout=subprocess.DEVNULL)
        tests = DESKTOP + ([t_chromium_default_size, t_chromium_asking_for_a_tall_window]
                           if shutil.which("chromium") else [])
        for t in tests:
            run(t.__name__[2:], lambda t=t: fresh(t))
        saved = [t_chromium_with_an_oversized_window_saved_in_its_profile] if shutil.which("chromium") else []
        for t in ALONE + saved:
            run(t.__name__[2:], lambda t=t: t(root))
    finally:
        shutil.rmtree(root, ignore_errors=True)
    print("-- %d passed, %d failed" % (passed, failed))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
