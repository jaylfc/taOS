# Scene core

Pure picture math for the screensaver. The web app and Qt's QJSEngine load the same files. Nothing here draws, opens a network, or reads a clock.

`pieces(feed, time, options)` lives in `core/scene.mjs` for Node. The guide is `docs/scene-core.md`.

## Native host

QJSEngine does not load `import` or `export`. Read these files in order and skip every line whose text starts with `import ` or `export `:

1. `core/num.mjs`
2. `core/layout.mjs`
3. `core/route.mjs`
4. `core/pieces.mjs`

Do not evaluate `core/scene.mjs` in QJSEngine. That file only re-exports for Node and Vitest. Each `import` and `export` stays on one line so the skipped lines leave a plain script. Stay on the 7th edition of JavaScript: no optional call, no nullish operator, and no later syntax.

## Shaders

`glsl/glow.glsl` and `glsl/dust.glsl` are one GLSL ES 3.00 source (`#version 300 es`) for WebGL2 and for Qt. Both take `u_time`.

## Tests

From `desktop/`: `npx vitest run ../shared/scene`
