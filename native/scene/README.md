# native/scene: the screensaver

The picture of the taOS desktop screensaver (`lib/`, the engine) and the program that shows it (`saver/`).

## Parts

| Part | What it does |
|---|---|
| `shared/scene/core/` | The scene core: an activity feed to a list of pieces. Used unchanged |
| `shared/scene/scenes/neurons/` | The look, written once: the living web (`web.mjs`), the core's pieces on it (`draw.mjs`), the draw lists (`paint.mjs`) |
| `shared/scene/glsl/` | The shaders. `build.mjs` writes the Qt text, `qsb` compiles it at build time into the program |
| `lib/` | `Scene::Core` runs the JavaScript in `QJSEngine`, `Scene::Renderer` draws with QRhi on OpenGL (never Vulkan), `Scene::Item` is the one `QQuickRhiItem`, `Scene::Driver` feeds it from its own clock |

- The core and the draw lists run in one thread of their own, off the drawing thread.
- Frames come from our own clock: at most 30 a second, whatever the monitor does.
- Load guard: over budget for 5 seconds takes one step down (less glow, then half size, then 20 frames), 5 minutes
  within budget takes one step back up. Over budget means: frames were not ready in time, the core needs more than
  60 percent of a frame, or the graphics chip is more than a quarter busy (read from `/proc/self/fdinfo`, where the
  driver says so: `drm-engine-render` for Intel, `drm-engine-gfx` for amdgpu; otherwise not known). No point of the web
  leaves the screen: near an edge it is drawn in softly (`tst_core`).
- Reduced motion: KDE's animation speed set to none (`kdeglobals`, `AnimationDurationFactor=0`) or
  `TAOS_REDUCE_MOTION`. No turning, sparks, comets or dust drift; a still arrangement for 30 seconds, faded out and
  in, each time a little somewhere else. The taOS "Reduce motion" setting is not stored yet, so it is not read.

## The picture

- The ground is exactly #000000; at least 60 percent of every frame stays 0,0,0 and every glow ends at 0.
- No text, button, clock, frame or hint. Nothing stands still: the web turns, and the whole picture wanders over a
  path of ten minutes.
- One unit from the short side of the screen sizes balls, lines and dust, so a wide screen gets more room, not
  bigger or stretched shapes.
- Without a feed: dust in three depths and a web of small pale points and thin lines with a few pale sparks. It is
  decoration: no ring, no hub, no agent colour, nothing as big as half a ball.
- With a feed: the core's pieces on the web, with glow, long comet tails and thin lines from each ball into the web
  (left out above some 60 agents). The feed can change while the picture plays: `Scene::Worker::setFeed` is thread
  safe and the new feed is drawn from the next frame on, and `Host::setFeed` passes it to every window. The level
  counts in the very next frame too, so a fall to `none` shows no name and no card at once.
- Names, news cards, the clock and the ring of the last hour (`scenes/neurons/cards.mjs` and `hud.mjs` say which,
  when and where; `lib/sprites.cpp` only paints the letters, always as plain text). One value says what may be read:
  `all`; `names` (names, and cards with the kind of news but no written word); `none`, unknown or missing (no name, no
  card). There are two such
  values, one for not locked and one for while locked; nothing sets either in an installed program yet, so both are
  `none` there. Test builds only: `--test-readable`, `--test-while-locked`, `--test-oled on|off`, `--test-feed`. A card stays in front at least 5
  seconds and is gone after 60; a question comes first. A new step of an agent at work (`works`) comes when the place
  is free that moment, it never waits in line. After 12 seconds without a new card, agents that are at work or wait for
  their person take turns, one every 12 seconds, one alone every 24. What has ended (`until`) does not come any more.
  All of this follows from the feed and the time alone. When a new one comes, the oldest fades out, then the one
  before it moves up and turns pale, then the new one fades in: two cards never cover each other. A card is as high as
  its text, at most three lines.
- The ring has a faint short mark for every minute and a longer, brighter one where something happened; none behind
  the clock.
- Clock, date, counts and ring: on an OLED screen (the default) only for 3 seconds after movement, a touch or a key,
  and never on the locked picture; with that off, always. In the open picture on an OLED screen the first key, click
  or tap only brings them; one while they are there ends the show.
- On a wide screen the cards have the left side, the clock the right one, and the web, the agents, the services and
  the ring keep to the middle, never narrower than 16:9 (`stage()` in `scenes/neurons/scatter.mjs`). On a usual screen
  and on an upright one the middle is the whole width.
- Agents, services and models are spaced evenly over that middle (`scenes/neurons/scatter.mjs`), not on an oval and a
  row: the services and models evenly among themselves, the agents evenly between them. Each keeps its place while
  others come and go: a newcomer takes a free place, or the one with the most room, and the next start spaces all
  evenly again. The same names start in the same places, clear of the clock's and the cards' corners, and they all
  roam together along a slow path, so none rests (`tst_picture`
  holds one hour at 3840x1200 to 36 of 360 frames for any pixel, with names and a busy card feed; more than some 16
  agents and services may need a wider path).

Pictures and films without a window, from the same renderer:

    <build>/tests/taos-scene-shot 3840x1200 shot.png [--time T] [--seed N] [--feed FILE]

The web is one joined web of 190 points on every screen shape, after the sample the owner chose: most points in a
thick shell, some well inside, each joined to its three nearest (on a wide screen the width counts a little more, so
links also run up and down), any group left over by its shortest link. Links never switch while it turns. `tst_core`
holds it to that: one group at 24 seeds, no empty band (a level cut between 15 and 85 percent of its height crosses
at least a fifth of the links the middle cut does), and the middle as full as the sample's. Dust is sparse (300 to
500 specks at 3840x1200, `tst_picture`): `dust.glsl` leaves cells empty by `u_sparse`, which is 0 unless a host sets it.

## The program

`taos-saver-host --open | --locked` (`saver/`), one layer-shell window on the overlay layer of every monitor.

| Part | What it is |
|---|---|
| `saver/main.cpp` | arguments, lowest priority, dies with its parent, exit codes |
| `saver/host.cpp` | a window per monitor, the `drawn` line on stdout each second in which all of them drew |
| `saver/saverwindow.cpp` | layer surface, input, the close button |
| `saver/lockpermit.cpp` | `kde_lockscreen_overlay_v1`, `--locked` only: after the surface has its role, before the first buffer |
| `saver/chipcheck.cpp` | goes on only if OpenGL is on the chip behind `/dev/dri/taos-display` (or there is no such link) |
| `saver/saveraccess.cpp` | the person's agents: asks the node sign-in socket for a screensaver key while the desktop's own sign-in is theirs, then reads the activity feed over http with that key. No nested event loop; the key lives in memory only; the session token is never used, sent or logged |
| `saver/saverfeed.cpp` | merges the answers: the clock offset (the hub's clock to the PC's), the pulses of the last hour for the ring, nodes and cards replaced by each answer, the level set with the feed of the same answer |
| `saver/live.cpp` | joins the two to the picture: the feed and level of one answer to every window; KWin's lock state (`shell/common/lockwatch`), closed until it says otherwise. On every change of the lock the text goes first, then it is asked again |
| `saver/poweroled.cpp` | the `oled` key of `~/.config/taos/power.json`: read at start, watched; a missing or unreadable file reads as on |

- `--open`: takes the keyboard and every click. A key, a click, a tap or the close button ends it with code 0.
  Movement alone only shows the button, which is not drawn before, fades after 3 seconds and comes at another place.
- `--locked`: empty input region, no keyboard, no button.
- Exit codes: 0 the person ended the open picture; 2 wrong arguments; 3 no lock screen permission; 4 another graphics
  chip; 5 cannot draw; 6 no Wayland display or layer shell. SIGTERM ends it at once.
- It holds no password code. The only address it asks is the activity feed of the person's own hub. `native/shell` builds it when Qt is 6.12 or newer.
  CI builds it with the shell, but does not run the tests in `tests/`: run them by hand (below).

Tested in a nested KWin 6.3.6 on software OpenGL (`tests/saver_host/`): above the other windows and above the taOS lock
screen, key, click and close button, no input to `--locked`, the password still unlocks, `kill -9` leaves the lock
screen, a monitor plugged in and taken away, SIGTERM, the parent's death, exit codes. The part `live` runs the program
against a fake sign-in socket and a fake hub: sign-in, sign-out and lock while it plays, a silent hub, no key in
arguments, environment, output or runtime files. It looks at the screen too: the agents' colours are there when signed
in and gone after the sign-out. `livelocked` is the same for the picture that starts above the lock screen. Not tested there: a real
graphics chip or monitor, touch (only `tst_input`), suspend, the installed `/opt/taos` layout. A pointer move while
locked puts the lock screen above the picture (KWin raises it); ending the picture then is `taos-power`'s part.

Run it only in a throwaway Debian 13 machine, as the account `tester` (it types that account's made-up password into
the lock screen), with the packages of `kwin/tests/saver-lock/README.md` plus `kscreen`:
`TAOS_TEST_PASSWORD=... python3 tests/saver_host/run.py SAVER PLAIN PROBE`, where SAVER is built with
`-DTAOS_SAVER_TEST_OPTIONS=ON`, PLAIN without, and PROBE is `kwin/tests/saver-lock`'s program.

Together with the real `taos-power`: `kwin/tests/saver-lock/test_show_kwin.py PROBE --host PLAIN` (all scenes: start,
lock, picture above the lock screen, key, click, pointer while open and while locked, a restarted lock screen,
`kill -9` of the service, a full-screen window, a keep-awake).

## Speed

Measured in `QJSEngine` on a 6 core desktop PC (`tst_core`, the lines with `QINFO`): a frame of core, web and draw
lists takes about 5 ms with 20 agents and 9 ms with 200 nodes and no comet. With 200 nodes the core alone takes
about 28 ms with 2 comets and 65 ms with 10: too slow for 30 frames a second. The core places every node again for
every step of every comet trail. No installation has 200 nodes today; before one does, the core needs that fixed.

## Build and test

Qt 6.12 (with Qt Shader Tools), `node` and `python3` are needed to build.

    cmake -S native/scene -B <build> -G Ninja -DCMAKE_PREFIX_PATH="<qt>;<layershellqt>"
    cmake --build <build>
    ctest --test-dir <build>

The tests that draw need OpenGL. Without a graphics chip use software OpenGL on a private X server:

    LIBGL_ALWAYS_SOFTWARE=1 QT_QPA_PLATFORM=xcb xvfb-run -a ctest --test-dir <build>
