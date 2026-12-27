# native/scene: the screensaver

The picture of the taOS desktop screensaver (`lib/`, the engine) and the program that shows it (`saver/`).

## Parts

| Part | What it does |
|---|---|
| `shared/scene/core/` | The scene core: an activity feed to a list of pieces. Used unchanged |
| `shared/scene/scenes/neurons/` | The look, written once: the living web (`web.mjs`), the orbs on it (`scatter.mjs`), pulses, sparks and flashes (`routes.mjs`), the frame (`draw.mjs`), the draw lists (`paint.mjs`) |
| `shared/scene/glsl/` | The shaders. `build.mjs` writes the Qt text, `qsb` compiles it at build time into the program |
| `lib/` | `Scene::Core` runs the JavaScript in `QJSEngine`, `Scene::Renderer` draws with QRhi on OpenGL (never Vulkan), `Scene::Item` is the one `QQuickRhiItem`, `Scene::Driver` feeds it from its own clock |

- The core and the draw lists run in one thread of their own, off the drawing thread.
- Frames come from our own clock: at most 30 a second, whatever the monitor does.
- Load guard: over budget for 5 seconds takes one step down (less glow, then half size, then 20 frames), 5 minutes
  within budget takes one step back up. Over budget means: frames were not ready in time, the core needs more than
  60 percent of a frame, or the graphics chip is more than a quarter busy (read from `/proc/self/fdinfo`, where the
  driver says so: `drm-engine-render` for Intel, `drm-engine-gfx` for amdgpu; otherwise not known). No point of the web
  leaves the screen (`tst_core`).
- Reduced motion: KDE's animation speed set to none (`kdeglobals`, `AnimationDurationFactor=0`) or
  `TAOS_REDUCE_MOTION`. No turning, pulses, flashes, sparks or dust drift; a still arrangement for 30 seconds, faded out and
  in, each time a little somewhere else. The taOS "Reduce motion" setting is not stored yet, so it is not read.

## The picture

- The ground is exactly #000000; at least 60 percent of every frame stays 0,0,0 and every glow ends at 0.
- No text, button, clock, frame or hint. Nothing stands still: the web turns, and the whole picture wanders over a
  slow path.
- One unit from the short side of the screen sizes balls, lines and dust, so a wide screen gets more room, not
  bigger or stretched shapes.
- Without a feed: dust in three depths and a web of small pale points and thin lines with a few pale sparks. It is
  decoration: no ring, no hub, no agent colour, nothing as big as half an orb.
- With a feed: every agent, service and model is a point of the web (its orb) and turns with it, larger and brighter
  at the front, smaller and fainter at the back. Moods look as the core says (hollow when paused, amber rings when it
  needs you). Links of an orb have its colour.
  The feed can change while the picture plays: `Scene::Worker::setFeed` is thread
  safe and the new feed is drawn from the next frame on, and `Host::setFeed` passes it to every window. The level
  counts in the very next frame too, so a fall to `none` shows no name and no card at once.
- Names, news cards and the clock (`scenes/neurons/cards.mjs` and `hud.mjs` say which,
  when and where; `lib/sprites.cpp` only paints the letters, always as plain text). One value says what may be read:
  `all`; `names` (names, and cards with the kind of news but no written word); `none`, unknown or missing (no name, no
  card). There are two such
  values, one for not locked and one for while locked. The installed program takes the level the hub chose for the
  lock state it was asked with, and `none` when there is no answer (`saver/live.cpp`). Test builds only: `--test-readable`, `--test-while-locked`, `--test-oled on|off`, `--test-feed`. A card stays in front at least 5
  seconds and is gone after 60; a question comes first. A new step of an agent at work (`works`) comes when the place
  is free that moment, it never waits in line. After 12 seconds without a new card, agents that are at work or wait for
  their person take turns, one every 12 seconds, one alone every 24. What has ended (`until`) does not come any more.
  All of this follows from the feed and the time alone. When a new one comes, the oldest fades out, then the one
  before it moves up and turns pale, then the new one fades in: two cards never cover each other. A card is as high as
  its text, at most three lines.
- Beams (`scenes/neurons/beams.mjs`): every resource of a machine is an orb with its own rays, longer and brighter with
  its load: processor (one orb, or one for each core), each graphics card, memory, drives and, when switched on, the
  network. The heart of the ball gives light for AI tokens a second, only when the feed has a count (`tokens.rate`).
  `core/flow.mjs` makes the readings flow: light in two soft steps, numbers as an average over 3 seconds. A reading
  that is missing or older than 5 seconds has no orb; nothing is made up. All beams share a fixed amount of light, so
  the black share holds at full load. They are added up at a quarter of the size in a float texture and laid under
  everything else; a graphics chip that cannot do that gets the picture without beams. Which orbs there are is the
  person's choice for this computer (Settings, Lock and screen, or `taos-power set`): `beam_cpu` `one`, `cores` or
  `off`; `beam_gpu`, `beam_ram`, `beam_disk`, `beam_net` (off by default) and `beam_core` `on` or `off`. The running
  picture takes a change at once.
- Clock, date, counts and the words at the beams: on an OLED screen (the default) only for 3 seconds after movement, a touch or a key,
  and never on the locked picture; with that off, always. In the open picture on an OLED screen the first key, click
  or tap only brings them; one while they are there ends the show.
- The web is in the middle of the screen, as large as the shorter side allows. On a wide screen the cards have the left
  side and the clock the right one, and the ball also wanders slowly from side to side (a tenth of the screen's height
  each way, over ten minutes). On an upright screen the cards lie over the lower part of the ball.
- Agents, services and models are spread evenly over the ball, away from its poles (`scenes/neurons/scatter.mjs`):
  the services and models evenly among themselves, the agents evenly between them. Each takes the nearest free point,
  which moves to that place. Orbs keep their points while others come and go; a newcomer takes the free point with the
  most room. The same names start in the same places. At most 95 are placed.
- A pulse (`scenes/neurons/routes.mjs`) runs along the links from the sender's orb, through `via` when there is one, to
  the receiver's, around other orbs when there is a way round. It goes 3.1 links a second (the whole way takes 1.5 to
  6 seconds), with a white hot head and a tapering tail that bends at the points. It is drawn 5 seconds after `at`; a
  missing end means nothing is drawn. At most 24 are drawn at once.
- Flashes: the sender, the service it passes and the receiver light up fully, plain points passed a little less, and
  the light fades again in under a second. Points, links and orbs grow and brighten with it.
- Sparks: an agent with a new card in front sends small sparks to its neighbouring points. Now and then a small faint
  spark leaves an agent (more often one that is at work, never a paused or offline one, and never into a service);
  left out above 90 orbs. They are decoration, not messages. With reduced motion there are no pulses, flashes or
  sparks.
- One hour at 3840x1200 (`tst_picture`): no pixel may be brighter than half in more than 36 of 360 frames, with names
  and a busy card feed too.

Pictures and films without a window, from the same renderer:

    <build>/tests/taos-scene-shot 3840x1200 shot.png [--time T] [--seed N] [--feed FILE] [--readings FILE] [--cpu cores]
    <build>/tests/taos-scene-shot 3840x1200 measure [--frames N]      what one frame costs the graphics chip

The web is one round ball of 190 points on every screen shape, in the middle of the screen: most points in an outer
shell, a few well inside, each joined to its three nearest, any group left over by its shortest link. It turns at
0.16 radians a second (about 39 seconds a turn) and nods slowly. Links never switch while it turns; a newcomer may add
a link, none is taken away. `tst_core` holds it to that: round within 5 percent over a turn, at least 0.6 of the short
side and centred, one group at 24 seeds, no empty band (a level cut between 15 and 85 percent of its height crosses at
least a fifth of the links the middle cut does), the middle as full as the sample the owner chose, and a pulse's pieces
on the links. Dust is sparse (300 to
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
| `saver/saverfeed.cpp` | merges the answers: the clock offset (the hub's clock to the PC's), the pulses of the last hour, nodes and cards replaced by each answer, the level set with the feed of the same answer |
| `saver/live.cpp` | joins the two to the picture: the feed and level of one answer to every window; KWin's lock state (`shell/common/lockwatch`), closed until it says otherwise. On every change of the lock the text goes first, then it is asked again |
| `saver/readings.cpp` | what this PC measures of itself for the beams, once a second in its own thread: `/proc/stat`, `/proc/meminfo`, whole drives and real network cards in `/sys`, NVIDIA through the driver's own library (opened only when there is a card), AMD through `gpu_busy_percent`. No helper program, no hub, also while locked. A sleeping card is shown dark and not woken |
| `saver/still.cpp` | a PNG of what the windows show now, for the person's own account, through `$XDG_RUNTIME_DIR/taos-saver.sock`: `taos-power picture FILE` asks for it, also above the lock screen. Only this program's windows, never the desktop or the lock screen |
| `saver/poweroled.cpp` | the `oled` and `beam_*` keys of `~/.config/taos/power.json`: read at start, watched. Without a file `oled` is on; a `beam_*` key that is missing or not understood keeps the default of `beams.mjs` |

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
lists takes about 2 ms with 20 agents, 2 to 3 ms with 60 agents and 10 pulses, and 4 ms with 200 nodes (of which at
most 95 are placed). On a busy machine several times as long. The core's own comets, which this picture does not
use (`flights: false`), are too slow for 30 frames a second at 200 nodes.

## Build and test

Qt 6.12 (with Qt Shader Tools), `node` and `python3` are needed to build.

    cmake -S native/scene -B <build> -G Ninja -DCMAKE_PREFIX_PATH="<qt>;<layershellqt>"
    cmake --build <build>
    ctest --test-dir <build>

The tests that draw need OpenGL. Without a graphics chip use software OpenGL on a private X server:

    LIBGL_ALWAYS_SOFTWARE=1 QT_QPA_PLATFORM=xcb xvfb-run -a ctest --test-dir <build>
