# Parity: Activity (`dashboard`, app id `my.taos.dashboard`)

Code: `native/apps/activity/`
(`src/` C++ engine, feed and formatters; `qml/` the face; `tests/`).
Build: `cmake -S native/apps/activity -B build -G Ninja -DCMAKE_PREFIX_PATH=<Qt 6.12> -DTAOS_CARGO_OFFLINE=ON`.

Design: `ActivityEngine` and `ModelActivityFeed` are the service layer (controller API through
the foundation `Client`, `Client::http`, `Client::openStream`); QML holds view state only
(the page shown, scroll, opened lines, the three feed filters). The graph history is a 60-sample in-memory
view buffer built from the polls; it is never saved and the web app keeps nothing richer.

The look is the 28 December one, drawn with the shared parts (`Taos.Apps`): a side column with five
sections (Now, Models, Jobs, Devices, Programs), each with one live line, and a page for each. Below
720 px the app is one column: title, one line, the meters as cards, then the four sections as rows
that open with Back (Esc works too).

| Spec item | Status |
|---|---|
| Side column: Now, Models (in memory, answering), Jobs (running; left out without a scheduler), Devices (online, away, unknown), Programs (most memory). A line with no data yet is empty | done |
| Header: controller, cores and memory, Restart AI services (admin only), Refresh. Ctrl+R and F5 refresh | done |
| One line per part the controller reports: Processor, Memory, one per graphics card, NPU, Network, Drives, Temperatures. A part that is not reported has no line | done |
| Processor: overall %, clock, temperature when a zone is plainly the processor's, per-core bars (tap, or Left and Right, to read one core). Opened: name, architecture, load average | done |
| Memory: used of total, %, swapped. Opened: swap figures and ZRAM rows | done |
| Graphics card: load and graphics memory lines with a legend, used of total; "Stats unavailable" without readings. Opened: clock, memory % | done. The controller's own GPU detection limits what arrives, see Gaps |
| NPU: type, TOPS, temperature, per-core bars, average; the debugfs note without core readings | done |
| Network: in and out in bits per second with a legend. Opened: per interface | done |
| Drives: read and written with a legend, % full, free. Opened: used of total, read and write rates | done |
| Temperatures: every zone that is not already in its part's line, with "warm" and "hot" as words | done |
| Charts: 2 px line, light fill for one line, end dot; repaint only on new data and never while hidden; text summary for assistive technology | done |
| Now page: "In memory now" (size, what each does) and "Working on" (running jobs), hidden when empty | done |
| Models page: loaded models (purpose, host, backend, memory, graphics memory) and the model activity feed (live state, filters, refresh, 200 cap) | done |
| Jobs page: counters, what the scheduler can run on (current and potential), the last 8 jobs | done |
| Now, below the controller: a section for every other machine with its figures (each graphics card on its own, "Not known" where there is no reading), how old they are, Offline, fold away and remembered; the same on the phone | done |
| Devices page: workers (tier, state, hardware, backends, current and potential capabilities), refresh, link to add a worker | done |
| Programs page: PID, user, name, CPU %, memory | done |
| Model activity over the session cookie; local token shows "Sign in to see model activity" | done (tested fake and real) |
| First batch: four calls in parallel, only `/api/activity` decides success, others keep last good | done |
| Cadence: 2 s batch (tasks `limit=8`), 10 s workers, manual refresh, refresh on window-active; paused when hidden | done |
| States: loading shapes, refused, offline, other failure (each with Try again); a banner over the last reading when a newer one fails | done |
| Restart dialog: confirm, running, done (per-unit results, "Restart results" list), error; 403 text "Admin access is required to restart AI services."; else server `error`; else "The restart request failed."; refresh after success | done, unchanged in behaviour |
| Worker status from heartbeat age (60 s / 300 s); `status` string when `last_heartbeat` is missing | done |
| Accessibility: named lines, buttons and rows; dialog role; charts have a text summary (now, average, peak); core bars give their values as text; stable objectNames for agents; no per-poll announcements | done |
| Keyboard: Tab through sections, buttons and lines, arrows in the side column and phone rows, Enter opens, Esc goes back | done |
| Reduced motion (`TaosStyle.reduceMotion`): no transitions | done |

## Gaps and notes
* **Multiple GPUs (controller change needed).** `tinyagentos/routes/activity.py:142-148` returns a
  single `gpu` object (VRAM only for nvidia via `system_stats.py:152`, load only for Mali via
  `system_stats.py:269`; `hardware.py` detects one GPU). The btop machine with three GPUs would
  show one here and in the web app. The app already renders N cards from `activity.gpus[]` entries
  shaped `{type, model, load{load_percent,freq_hz}, vram_percent, vram_used_mb, vram_total_mb}`
  (tested with a 3 GPU fixture). The controller must send that list; the app never probes GPUs.
* **Confirmation text.** The web text hardcodes "rkllama and qmd". The route
  (`routes/system.py:244-279`, `_managed_ai_units` at `:216`) restarts `qmd.service` plus every
  store backend with `lifecycle.auto_manage` that is installed on this node. There is no read
  endpoint listing them, so the native text says that exactly (qmd, any other managed backend such
  as rkllama, this node only, controller/desktop/agents/workers untouched). A read endpoint would
  let the dialog name the actual units.
* Restart route and payload are the web app's: `POST /api/system/ai-stack/restart`, no body
  (`desktop/src/apps/ActivityApp.aiStack.tsx:38`).
* Calls use `Client::http` (raw JSON) rather than the typed `dashboard.*` ops, because the typed
  `Activity` struct drops unknown fields (a `gpus` list) and the ops have no model-activity or
  restart entry. The SSE stream is opened with `Client::openStream` from app C++ (QML cannot
  create streams). No foundation API change.
* Per-worker hardware tiles inside the Scheduler card (web-only extra, not in the spec list) are
  deferred; each worker's hardware summary line is on its Cluster tile.
* Glass blur does not render offscreen; the translucent fill, sheen and hairline do. Verify blur on
  a real desktop session.
* **Not shown because the controller does not report it:** how long it has been on, a count of all
  programs (it lists ten), jobs waiting for a slot (the scheduler has no queue figure), and a job's
  title.
* **What a model is doing** comes from the model activity events (request start and finish). With a
  filter set on the Models page, or without a session cookie, it is not guessed: no "answering".
* Tests: `tst_fmt`, `tst_engine` (fake controller), `tst_activity_page` (the window: side lines, meters,
  legends, admin, hidden window, phone, warnings), `tst_activity_touch`, `tst_signin`,
  `tst_activity_real` (real controller, skipped unless `TAOS_REAL_URL`). `activity-shots` renders
  offscreen screenshots against the fake controller; its scenes are listed at the top of `shots.cpp`.
