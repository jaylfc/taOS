# Desktop control API

Programmatic control of the taOS desktop: query the layout and drive window
lifecycle / placement without clicking. This is the agent-tool side of the
deep-navigation API (issue #836) and the foundation for agent-arranged layouts
and deterministic screenshots / tests.

Implemented by `desktop/src/hooks/use-desktop-control.ts`, mounted once in
`Desktop.tsx`. It exposes a global and a CustomEvent.

## Global: `window.taosDesktop`

```js
// Read the current layout: screen size + ratio and every window's bounds/state.
window.taosDesktop.getLayout();
// => {
//   screen: { width, height, ratio },
//   windows: [{ id, appId, x, y, w, h, minimized, maximized, snapped, focused, zIndex }]
// }

// Run a single window operation (returns the new window id for "open").
window.taosDesktop.run({ action: "open", appId: "chat" });
```

## Event: `taos:window`

Same payload as `run`, for fire-and-forget control from anywhere:

```js
window.dispatchEvent(new CustomEvent("taos:window", { detail: { action: "arrange", preset: "tile-3" } }));
```

## Operations

| action | fields | effect |
| --- | --- | --- |
| `open` | `appId`, optional `x`,`y`,`w`,`h`,`props` | open (or focus) an app, optionally placed/sized |
| `close` / `focus` / `minimize` / `restore` / `maximize` | target | window lifecycle |
| `move` | target, `x`,`y` | reposition |
| `resize` | target, `w`,`h` | resize |
| `snap` | target, `snap` (left/right/top-left/top-right/bottom-left/bottom-right/null) | snap-tile |
| `arrange` | `preset` (`tile-2` / `tile-3` / `center` / `cascade`) | arrange all open windows |

**Targeting precedence:** explicit `windowId`, else the first window for `appId`,
else the focused / topmost window.

The presets respect the work area (below the 32px top bar, above the dock).

## Screenshots / tests

Drive a deterministic layout from Playwright instead of clicking:

```js
await page.evaluate(() => {
  window.taosDesktop.run({ action: "open", appId: "chat" });
  window.taosDesktop.run({ action: "open", appId: "projects" });
  window.taosDesktop.run({ action: "open", appId: "store" });
  window.taosDesktop.run({ action: "arrange", preset: "tile-3" });
});
const layout = await page.evaluate(() => window.taosDesktop.getLayout());
```

## Controller → browser transport (backend command channel)

`window.taosDesktop` and the `taos:window` / `taos:open-app` events run in the
browser. To let the **controller** (and through it, the taOS agent) drive a
specific user's desktop, the backend streams commands to the browser over SSE.

- **Backend broker:** `tinyagentos/desktop_control/broker.py` —
  `DesktopCommandBroker`, one channel per `user_id`, **no replay** (a command is a
  one-shot side effect; replaying buffered commands to a reconnecting desktop
  would re-open closed apps).
- **Routes:** `tinyagentos/routes/desktop_control.py`
  - `GET /api/desktop/stream` — SSE; the desktop subscribes (scoped to the
    caller's `user_id`), receives each command as `data: {kind, payload, ts}`.
  - `POST /api/desktop/command` — body `{kind, payload}`; emits to the caller's
    own desktop(s). Returns `{delivered: N}` (0 = no desktop connected). Privileged:
    only the agent runtime / authed server-side callers push here, never arbitrary
    clients; a user only ever drives their own desktop.
- **Browser receiver:** `desktop/src/hooks/use-desktop-command-stream.ts`
  (mounted in `Desktop.tsx`) subscribes to the stream and re-dispatches each
  command to the existing receivers:
  - `{ kind: "open-app", payload: { app, props } }` → `taos:open-app`
  - `{ kind: "window",   payload: WindowOp }`       → `taos:window`

So a command pushed server-side lands on the same `useDeepNavigation` /
`useDesktopControl` handlers a local caller would hit — no new app logic.

```bash
# Open the Projects app on the calling user's desktop. The command is scoped to
# the authenticated session (AuthMiddleware -> request.state.user_id), so pass
# the caller's session cookie; without auth it resolves to the inert "system"
# channel that no real desktop subscribes to.
curl -X POST http://<host>:6969/api/desktop/command \
  -H 'Content-Type: application/json' \
  -b 'taos_session=<session-cookie>' \
  -d '{"kind":"open-app","payload":{"app":"projects"}}'
```

## Agent tools and read-back

The agent tools that call this transport are built: `open_app` and `arrange_windows` (both
`POST /api/desktop/command`), and `read_layout` (`POST /api/desktop/layout`). Screen and layout
reads are a browser round-trip: the route emits a `screenshot` or `layout` command, the desktop
answers to `POST /api/desktop/screenshot-result` / `layout-result`, and the call returns 409 when
no desktop is connected or 504 when none answers in time. Callers: a signed-in session, the host
local token, or the built-in taOS agent's registry token (which acts as the install owner); any
other agent token gets 403. The data tools (projects, tasks, canvas, images) do not use this
channel. See `.claude/skills/taos-agent/SKILL.md`.
