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
  driver says so).
- Reduced motion: KDE's animation speed set to none (`kdeglobals`, `AnimationDurationFactor=0`) or
  `TAOS_REDUCE_MOTION`. No turning, sparks, comets or dust drift; a still arrangement for 30 seconds, faded out and
  in, each time a little somewhere else. The taOS "Reduce motion" setting is not stored yet, so it is not read.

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
