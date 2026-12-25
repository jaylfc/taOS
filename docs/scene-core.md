# Screensaver scene core

`shared/scene/` turns one activity feed into a list of pieces. A later package draws those pieces. This one does not draw, does not open a socket, and does not invent events.

The same files run in Node and in Qt's QJSEngine. The host notes are in `shared/scene/README.md`.

## Call

```js
pieces(feed, time, options)
```

- `feed` follows the screensaver design, section 10b. Fields: `boot`, `seq`, `time`, optional `view`, `nodes`, `pulses`, optional `cards`. Moods and cards are extra fields on that shape. Nothing is renamed.
- `time` is the controller's clock, in seconds. Two screens that share that clock agree. A machine's own clock is not an input.
- `options.seed` picks the phase of the turn and the wander. `width` and `height` are the screen in pixels. `brightness` defaults to 0.7. `speed` defaults to 1 and scales the motion. `names` defaults to false. `cards` defaults to true.

A piece is `{ place: [x, y], size, colour, light, shape, label }`. Places, sizes and lights are rounded to six decimals. Shapes: `hub`, `dot`, `ball`, `hollow`, `ring`, `card`, `spark`, `comet`, `head`.

## Who is in the picture

An agent or a session is present only when `activity_shown` is exactly true. A missing mark is absent. `activity_shown: false` is absent too. An absent agent is not drawn, and a pulse that names them as `from`, `to`, or `via` draws nothing.

Hubs do not need the mark. A hub is a node whose kind is `service` (the `service` field names it), `a2a`, `memory`, `tasks`, `model`, or `reviewer`, or whose id starts with `model:`.

Colours: Tasks `#F2F2F5`, A2A `#6FE3FF`, Memory `#C9A2FF`, models `#FFB86B`, reviewer `#A9B4FF`. An agent's colour is `node.colour` when that is a hex colour, otherwise a stable colour from the id and the seed.

## Motion and moods

Balls sit on an ellipse that turns once about every 90 seconds, plus a small wander. Both are a function of the controller's time and the seed. Hubs stand on one line, evenly spaced, and that line rocks and drifts, so a hub moves too. The ellipse and the line use the width and height they are given, on a square and on a 32:10 screen.

`working` breathes quickly. `needs_you` is a ball plus two amber rings (`#F5B841`). `paused` is a hollow ring and does not breathe. `offline` is a dim ball. Anything else breathes slowly.

A hub is a disc plus three dots on a small orbit.

## Events

A pulse plays at `at + 5` seconds, for 4 seconds. There is no `show_at`. The comet starts on the `from` ball, is on the `via` hub halfway through those 4 seconds when `via` is set, and ends on the `to` ball. The path bends around any ball or hub it is not for.

When one end is an agent and the other is not, the comet uses that agent's colour both ways. When both ends are agents, it uses the sender's colour. The head is a white piece on the same place. If either end is unknown or not shown, or `via` is set but that hub is not in the picture, nothing is drawn for that pulse.

A small pale spark is decoration between two shown agents. It is not an event. It never starts or ends on a hub, and it never appears when the feed has only one shown agent.

A card orbits its node from `at + 5` for 24 seconds. An `asks` card sorts first. `view: "locked"`, or `options.cards === false`, drops every card. Names are attached only when `options.names` is true and the view is not `locked`. No piece ever carries message text. No clock piece is produced. The drawn clock is off and is not part of this package.

## Fixtures

`shared/scene/fixtures/feeds.mjs` records three invented feeds: a quiet room, a busy room, and one agent asking. `expected.json` is the piece list at five moments of each. The busy feed has a comet in flight at more than one of those moments. The quiet feed has none. The names in the fixtures are not live activity.

## Tests

From `desktop/`:

```
npx vitest run ../shared/scene
```

Design test 12: the same feed gives the same pieces as the fixture, within 0.001. Test 13: ten minutes with no pulses has no large comet, and no spark touches a service. Test 14: two clients whose own clocks differ by 5 seconds, but who share the controller clock, agree on the angle and on the event within 0.1 seconds.

## Not here

The web view, the native drawer, and the live feed door are later packages. Until those land, this module changes nothing on a screen.
