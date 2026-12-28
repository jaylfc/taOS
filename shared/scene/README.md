# Scene core

Pure picture math for the screensaver. The web app and Qt's QJSEngine load the same files. Nothing here draws, opens a network, or reads a clock.

`pieces(feed, time, options)` lives in `core/scene.mjs` for Node. The guide is `docs/scene-core.md`.

## Native host

Qt loads `core/scene.mjs` as a module, as it is. A picture with 20 agents takes about 3.5 ms in Qt with two comets and about 8 ms with ten. Stay on the 7th edition of JavaScript: no optional call, no nullish operator, and no later syntax. Time and the seed come in as arguments.

## Scenes

`scenes/neurons/draw.mjs` gives one frame as flat draw lists: `frame(feed, time, { width, height, seed, glow, still })`. Without a feed it is the living web alone. Same language rules as the core.

The web is one round ball that turns. Every agent, service and model is a point of it (`scenes/neurons/scatter.mjs`),
and pulses, sparks and flashes run along its lines from point to point (`scenes/neurons/routes.mjs`). A pulse keeps its way
as point numbers, so head and tail lie on lines in every frame.

The core can place agents and hubs through `options.scatter`, a function `(ids, width, height, seed, agents) -> {id: {x, y}}`
(off unless given), and `options.flights: false` leaves out its own comets and sparks. `scenes/neurons` uses only the second.

## Shaders

The files in `glsl/` hold the shared functions and the main body. They are not a finished shader for either host. `node shared/scene/glsl/build.mjs <out-dir>` writes both versions and does not commit them:

- `web/`: `#version 300 es`, `precision highp float`, loose uniforms.
- `qt/`: `#version 440`, `layout(location = N)` on each input and output, and one `layout(std140, binding = 0) uniform Scene` block when the body has uniforms. Dust's block is `vec2 u_resolution`, then `float u_time`, `float u_seed`, `float u_brightness`.

Pass `shaderTime(time)` as `u_time`. The dust picture repeats every 3600 seconds. Glow has no clock: the light comes from the piece.

## Tests

From `desktop/`: `npx vitest run ../shared/scene`
