# SPDX-License-Identifier: AGPL-3.0-or-later
"""--open, exit codes, SIGTERM and the parent's death. Ends processes: throwaway containers only (see README.md)."""
import os
import signal
import subprocess
import time

from saver_desktop import HEIGHT, LIBS, WIDTH, Desktop, black_corner, button, until


def inputs(desktop):
    return [l for l in desktop.read("beneath.log").split("\n") if l.startswith(("INPUT keyboard key", "INPUT pointer button"))]


def arguments(saver, plain):
    """No compositor needed."""
    env = {k: os.environ[k] for k in ("PATH", "XDG_RUNTIME_DIR", *LIBS) if k in os.environ}
    run = lambda binary, *args, **more: subprocess.run([binary, *args], env=dict(env, **more), capture_output=True,
                                                       text=True, timeout=20)
    for args in ((), ("--bogus",), ("--open", "--locked"), ("--open", "extra")):
        assert run(saver, *args).returncode == 2, args
    print("ok    wrong arguments: 2")
    assert run(saver, "--open").returncode == 6
    assert run(saver, "--open", WAYLAND_DISPLAY="nothing-there").returncode != 0
    print("ok    no Wayland display: 6, a display that is not there: not 0")
    refused = run(plain, "--open", "--test-feed", "/dev/null")
    assert refused.returncode == 2 and "usage" in refused.stderr, (refused.returncode, refused.stderr)
    assert run(plain, "--open", "--test-display-link", "/dev/null").returncode == 2
    print("ok    the build without test options refuses --test-feed and --test-display-link: 2")


def open_picture(saver, probe, shots):
    d = Desktop(saver, probe)
    try:
        # A window beneath that logs what it is given. The control: before the picture, it does get keys.
        d.spawn([probe, "--opaque", "--layer", "top", "--input", "full", "--keyboard", "exclusive"], "beneath.log")
        until(lambda: d.grab().dot, "the window beneath")
        d.input.key(30)
        until(lambda: inputs(d), "the window beneath logging a key", 5)

        p = d.start_saver("--open", debug=True)
        p.drawing()
        until(lambda: black_corner(d.grab()) and not d.grab().dot, "the picture over the window beneath", 15)
        if shots:
            d.photo(os.path.join(shots, "open-before-move.png"))
        time.sleep(3.2)
        assert p.lines >= 3, "no 'drawn' line each second: %d" % p.lines
        with open("/proc/%d/stat" % p.p.pid) as f:
            assert f.read().rsplit(")", 1)[1].split()[16] == "19", "not the lowest priority"
        assert "kde_lockscreen_overlay_v1@" not in p.errors, "--open asked for the lock screen permission"
        print("ok    drawn above the other window, a line each second, nice 19, no lock screen permission asked")

        assert button(d.grab())[0] < 60, "a button before any movement"
        places = []
        for turn in range(3):
            d.input.move(300, 300, WIDTH, HEIGHT)
            d.input.move(340 + turn * 40, 420, WIDTH, HEIGHT)
            until(lambda: button(d.grab())[0] > 700, "the close button after movement", 3)
            places.append(button(d.grab())[1:])
            if shots and turn == 0:
                d.photo(os.path.join(shots, "open-after-move.png"))
            started = time.monotonic()
            until(lambda: button(d.grab())[0] < 60, "the button gone again", 8)
            assert time.monotonic() - started > 2, "the button went too early"
        assert len(set(places)) > 1, "the button always came at the same place: %s" % places
        assert p.p.poll() is None, "movement ended the picture"
        print("ok    button absent before a move, shown after it, gone after 3 s, at %s; movement does not end" % places)

        before = len(inputs(d))

        def ends(act, what, saver_=None):
            q = saver_ or d.start_saver("--open")
            q.drawing()
            time.sleep(1)
            started = time.monotonic()
            act()
            code = q.ended(2)
            took = time.monotonic() - started
            assert code == 0, "%s: exit code %s" % (what, code)
            assert took < 0.6, "%s: took %.2f s" % (what, took)
            time.sleep(0.5)
            assert len(inputs(d)) == before, "%s reached the window beneath: %s" % (what, inputs(d)[before:])
            print("ok    %s ends it with 0 in %.2f s and reaches no other window" % (what, took))

        # OLED ticked, the default: the first key only brings the clock, top right; the next one ends.
        def clock():
            frame = d.grab()
            return sum(max(frame.pixel(x, y)) > 90 for y in range(20, 140) for x in range(WIDTH - 340, WIDTH - 20))

        time.sleep(3.8)                                      # after the movement above, hidden again
        dark, count = clock(), len(inputs(d))
        d.input.key(30)
        until(lambda: clock() > dark + 150, "the clock after the first key", 3)
        time.sleep(0.5)
        assert p.p.poll() is None and len(inputs(d)) == count, "the first key ended it or got through"
        print("ok    the first key shows the clock and does not end the show")
        ends(lambda: d.input.key(30), "a key while the clock is there", p)

        q = d.start_saver("--open", "--test-oled", "off")
        q.drawing()
        until(lambda: clock() > dark + 150, "the clock, always there with OLED not ticked", 3)
        ends(lambda: d.input.key(30), "with OLED not ticked, the first key", q)
        ends(lambda: (d.input.move(100, 600, WIDTH, HEIGHT), d.input.click()), "a click on empty space")

        def on_button():
            d.input.move(200, 200, WIDTH, HEIGHT)
            d.input.move(240, 240, WIDTH, HEIGHT)
            until(lambda: button(d.grab())[0] > 700, "the button", 3)
            _, x, y = button(d.grab())
            d.input.move(x, y, WIDTH, HEIGHT)
            d.input.click()

        q = d.start_saver("--open")
        q.drawing()
        time.sleep(1)
        on_button()
        assert q.ended(2) == 0 and len(inputs(d)) == before
        print("ok    a click on the close button ends it with 0")

        q = d.start_saver("--open")
        q.drawing()
        q.p.send_signal(signal.SIGTERM)
        started = time.monotonic()
        code = q.ended(0.5)
        print("ok    SIGTERM ends it in %.2f s (%s)" % (time.monotonic() - started, code))

        q = d.start_saver("--open", "--test-display-link", "/dev/null")
        assert q.ended(20) == 4, q.errors
        print("ok    a display link to another chip: 4")

        q = d.start_saver("--open", env={"__EGL_VENDOR_LIBRARY_FILENAMES": "/nonexistent"})
        code = q.ended(30)
        assert code != 0 and q.lines == 0, code
        print("ok    no OpenGL: %s, never 0" % code)

        # The parent dies without warning: so does the program.
        full = dict(d.env, **{k: os.environ[k] for k in LIBS if k in os.environ})
        parent = subprocess.Popen(["python3", "-c",
                                   "import subprocess,sys,time;p=subprocess.Popen([sys.argv[1],'--open'],"
                                   "stdout=subprocess.DEVNULL);print(p.pid,flush=True);time.sleep(60)", saver],
                                  env=full, stdout=subprocess.PIPE, text=True)
        child = int(parent.stdout.readline())
        time.sleep(2)
        alive = lambda: os.path.exists("/proc/%d/exe" % child) and os.path.realpath("/proc/%d/exe" % child) == saver
        assert alive(), "the child is not running: the test proves nothing"
        parent.kill()
        parent.wait()
        until(lambda: not alive(), "the program ending after its parent", 1)
        print("ok    it ends when its parent is killed")
    except BaseException:
        if shots:
            d.photo(os.path.join(shots, "failed-open.png"))
        for s in d.savers:
            print("---- saver%d" % s.number, s.p.poll(), "\n" + "\n".join(
                l for l in s.errors.split("\n") if not l.startswith("["))[-1500:])
        raise
    finally:
        d.close()
