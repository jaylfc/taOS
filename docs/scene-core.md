# Screensaver scene core

`shared/scene/` turns one activity feed into a list of pieces. A later package draws those pieces. This one does not draw, does not open a socket, and does not invent events.

The same files run in Node and in Qt's QJSEngine. Qt loads `core/scene.mjs` as a module, as it is. A picture with 20 agents takes about 3.5 ms in Qt with two comets and about 8 ms with ten. The host notes are in `shared/scene/README.md`.

## Call

```js
pieces(feed, time, options)
```

- `feed` follows the screensaver design, section 10b. Fields: `boot`, `seq`, `time`, optional `view`, `nodes`, `pulses`, optional `cards`. Moods and cards are extra fields on that shape. Nothing is renamed.
- `time` is the controller's clock, in seconds. Two screens that share that clock agree. A machine's own clock is not an input. `controllerTime(localNow, sample)` turns one client's clock and the last answer `{ local, server }` into that shared time. `shaderTime(time)` is `time` modulo 3600, from 0 up to 3600, for a shader that cannot hold the raw clock.
- `options.seed` picks the phase of the turn and the wander. `width` and `height` are the screen in pixels. `brightness` defaults to 0.7. `speed` defaults to 1 and scales the motion. `names` defaults to false. `cards` defaults to true.

A piece is `{ place: [x, y], size, colour, light, shape, label }`. Places, sizes and lights are rounded to six decimals. Shapes: `hub`, `dot`, `ball`, `hollow`, `ring`, `card`, `spark`, `trail`, `comet`, `head`. Every piece stays wholly inside the screen.

## Who is in the picture

An agent or a session is present only when `activity_shown` is exactly true. A missing mark is absent. `activity_shown: false` is absent too. An absent agent is not drawn, and a pulse that names them as `from`, `to`, or `via` draws nothing.

Hubs do not need the mark. A hub is a node whose kind is `service` (the `service` field names it), `a2a`, `memory`, `tasks`, `model`, or `reviewer`, or whose id starts with `model:`.

Colours: Tasks `#F2F2F5`, A2A `#6FE3FF`, Memory `#C9A2FF`, models `#FFB86B`, reviewer `#A9B4FF`. An agent's colour is `node.colour` when that is a hex colour, otherwise a stable colour from the id and the seed.

## Motion and moods

This and the next section are what `pieces()` itself does; the Neurons look (below) keeps the moods but places and moves things its own way.

Balls sit on an ellipse that turns once about every 90 seconds, plus a small wander. Both are a function of the controller's time and the seed. Hubs stand on one line, evenly spaced, and that line rocks and drifts, so a hub moves too. The ellipse and the line use the width and height they are given, on a square and on a 32:10 screen.

`working` breathes quickly. `needs_you` is a ball plus two amber rings (`#F5B841`). `paused` is a hollow ring and does not breathe. `offline` is a dim ball. Anything else breathes slowly.

A hub is a disc plus three dots on a small orbit.

## Events

A pulse plays at `at + 5` seconds, for 4 seconds. There is no `show_at`. The comet starts on the `from` ball, is on the `via` hub halfway through those 4 seconds when `via` is set, and ends on the `to` ball. The side of each bow is chosen once, at the start of the flight, and the size of the bow follows the places of the moment, so the comet does not spring to the other side of a ball. It stays further from the middle of any ball or hub it is not for than that piece's size.

When one end is an agent and the other is not, the comet uses that agent's colour both ways. When both ends are agents, it uses the sender's colour, including a question that leaves an agent, touches a hub, and returns to the same agent. A save from one hub to another uses the sender hub's colour. The head is a white piece on the same place. Eight `trail` pieces sit on the same way at 0.05 second steps behind the comet, in its colour, each smaller and paler than the one before. None is drawn for a moment before the comet has started. If either end is unknown or not shown, or `via` is set but that hub is not in the picture, nothing is drawn for that pulse.

A small pale spark is decoration between two shown agents. It is not an event. It never starts or ends on a hub, and it never appears when the feed has only one shown agent.

A card orbits its node from `at + 5` for 24 seconds. An `asks` card sorts first. `view: "locked"`, or `options.cards === false`, drops every card. Names are attached only when `options.names` is true and the view is not `locked`. No piece ever carries message text. No clock piece is produced. The drawn clock is off and is not part of this package.

## Fixtures

`shared/scene/fixtures/feeds.mjs` records three invented feeds: a quiet room, a busy room, and one agent asking. `expected.json` is the piece list at five moments of each. The busy feed has a comet in flight at more than one of those moments. The quiet feed has none. The names in the fixtures are not live activity.

## Tests

From `desktop/`:

```
npx vitest run ../shared/scene
```

Design test 12: the same feed gives the same pieces as the fixture, within 0.001. Test 13: ten minutes with no pulses has no large comet, and no spark touches a service. Test 14: two clients whose own clocks differ by 5 seconds, and whose last answers arrived 0.02 and 0.08 seconds late, agree on the angle and on the comet within what 0.1 seconds of motion can move, and both show the same event.

## Shaders

`glsl/glow.glsl` and `glsl/dust.glsl` hold the shared functions and the main body. `node shared/scene/glsl/build.mjs <out-dir>` writes `web/` (`#version 300 es`, loose uniforms) and `qt/` (`#version 440`, `layout(location = N)`, one `layout(std140, binding = 0)` block). The output is not committed. Dust reads `shaderTime`, so it repeats every 3600 seconds, and a speck fades before it leaves its cell. The glow does not breathe: the light of a piece comes from the core, and it ends at exactly 0 inside its square.

`quad.vert`, `segment.vert` and `full.vert` with `shape` and `line` draw the balls, rings and lines.

## The Neurons look

`shared/scene/scenes/neurons/draw.mjs` gives one frame: the living web, and on it what a feed says. The web is one round ball that turns. Every agent, service and model is a point of it (`scatter.mjs`). The look takes from the core who is there, its colour, size and mood, but not its places, comets or decoration sparks: it calls the core with `options.flights: false` and draws its own along the links of the web (`routes.mjs`).

- A pulse plays at `at + 5`, from `from` through `via` to `to`, at 3.1 links a second, between 1.5 and 6 seconds in all. It keeps its way as point numbers, so head and tail lie on lines while the web turns. Passed points light up and the orbs flash. A missing end means nothing is drawn.
- A new card in front makes its agent send small sparks to its neighbours. Other small sparks are decoration only and never go into a service.
- Reduced motion shows no pulses, flashes or sparks.

## Not here

The native drawer is `native/scene` (see its README). The web view and the live feed door are later packages.

## Readings and beams

`shared/scene/core/flow.mjs` makes readings that jump once a second flow. `advance(state, readings, tokens, time, still)` takes the state of the frame before (null at first) and gives it back changed; the host keeps one state and hands it to `frame()` as `options.flow`. Readings are `{ machines: [{ id, name, own, orbs: [{ id, kind, name, value, rate, cores }] }] }`: `kind` is `cpu`, `gpu`, `ram`, `disk` or `net`, `value` a share from 0 to 1, `rate` bytes a second instead of a share. An `id` must stay the same for the same thing: an orb keeps its place, its drift and the pattern of its rays by it, whatever else comes or goes. Tokens are `{ rate }`, AI tokens a second. What is missing is not drawn.

`scenes/neurons/beams.mjs` draws them. `options.beams` chooses: `cpu` is `one`, `cores` or `off`; `gpu`, `ram`, `disk`, `net` (off by default) and `core` are true or false. The list `beam` has nine numbers for each orb: x, y, half the square, phase, red, green, blue, load, kind (below 0 is the heart of the ball). `glsl/beams.glsl` adds them up in a small float texture and `glsl/beamsout.glsl` lays the sum on the picture.
