# Parity: native Notifications and Decisions

Status: **done**, or **deferred** with the reason.
Code: `native/apps/` (apps `notifications/`, `decisions/`; shared `common/`).

Layers: `NotificationFeed` (C++, `common/notificationfeed.*`, QML type `Taos.Data.NotificationFeed`) is the
store the bar's bell will read. `Taos.Apps` (`common/qml/Taos/Apps`) is the shared QML module: consent card,
sign-in card, glass panels, buttons, fields, motion. Both apps are QML only; they hold no state the
controller would not also hold, apart from unsent text and a short optimistic overlay while a POST is in flight.

## Notifications

| Spec item | Status | Notes |
|---|---|---|
| Pinned rows first (`auth_requests`, `agent_scope_requests`), then newest first | done | `NotificationProxy` sorts; pinned never trimmed |
| 100 cap on the non-pinned remainder | done | per `notification-store.ts` code (the spec text says the whole list); the server also only returns 20 non-pinned rows |
| Row: unread dot, title, 2-line body, clock time, picture, dismiss | done | Read and unread share the card fill. An 8 px accent dot marks unread. The title is one line on the desktop and two on a phone, with the clock time beside it (now, HH:mm, Yesterday, or 3 Dec) on the 30 s tick. The message is at most two lines. An agent row has a round avatar; any other row has a square tile. No source word, colour bar or arrow is shown. Groups are Waiting for you, Today and Earlier. The dismiss control shows while the pointer or the keyboard focus is in the row, and always on a phone. The accessible name still carries the relative time and the source. The list is a centred column of at most 680 px in a 1000 x 800 window. |
| `GET /api/notifications` (never `hx-request`), non-array = empty | done | foundation `notifications.list` |
| Read, read-all | done | `notifications.mark_read`, `notifications.mark_all_read` |
| Archive with `kept: pending-request` | done | foundation `notifications.archive` -> outcome; a kept row stays, marked read |
| Dismiss: pinned only marked read, others archived and hidden at once | done | optimistic overlay, dropped when the POST fails |
| Clear all keeps pending consent rows | done | Everything that waits for an answer is kept (access requests, sign-ins, pairing, decisions). A clear can be undone for 6 seconds and is sent after that. It archives the shown rows one by one using `notifications.archive`. The button stands at the head of the page (in the filter menu on a phone), says "Clear these" while a filter is on and is off when everything shown waits for an answer; a bar with Undo stands at the foot while the clear can still be taken back. After a clear by keyboard the focus goes to Undo, and when the bar goes while Undo has the focus it moves to the filter button; Undo is the Tab stop after Clear all. |
| Merge on refetch ("OR the local read flag") | done, differently | web workaround not copied: the server answer is applied; the overlay lives only until the refetch that follows the POST |
| `notif-N` local-origin rows | not applicable | no local-origin rows; native-raised notices should be `POST /api/notifications` rows |
| Source/target routing table | done | `routeFor`, from `server-notifications.ts` code (explicit source lists), `my.taos.<id>`; unknown = mark read only |
| Row tap opens the target app | done, shell handoff deferred | emits `openAppRequested(appId, props)` and logs `taos: open-app request ...`; the shell does the launch |
| Live updates | done | `LiveQuery` on `notification.added` (one shared `/api/os/events` stream), refetch on every reconnect |
| Paused banner | done | "paused" chip, accessible name "live updates paused"; connection banner when the controller is unreachable |
| Filters by level / source | done, beyond the web app | the web app has none. One "Show only some" menu at the head of the page (a sheet from the bottom on a phone): Everything, New only, Information, Good news, Warnings, Problems, one line for each source name in plain words (sources with the same words are one line and are shown together, also a source that arrives while the filter is on), and Mark all as read. The button is filled while a filter is on. An empty result says "Nothing here with this filter" with Show everything. |
| Consent block: vocabulary gate, 10 s timeout, Allow disabled until known | done | `ConsentCard`; a Retry button is added |
| Consent: project picker, requested project preselected and labelled, not-found message | done | |
| Consent: inline project create `POST /api/projects {name, slug}` with the web slug function | done | `Logic.slugifyWithFallback` is a port of `slug.ts` |
| Consent: narrow-not-widen diff, Requested and Granted lists, alert on difference | done | |
| Consent: deny reason (when required), lead checkbox, `lead_assigned` check, "lead unconfirmed" terminal state | done | |
| Consent errors inline (`detail`, "Request failed") and refetch after a failure | done | the controller's own sentence is shown; any failure refetches the request lists (409 included) |
| Shows what is granted before Allow (agent, scopes, project or OS-wide, duration) | done | "What approving grants" block |
| Sign-in code entry | done | host allowlist re-checked client side; Open uses `Qt.openUrlExternally` |
| Native system-notification toggle (replaces Web Push) | deferred | needs a shell-owned notification service (freedesktop Notifications / feedbackd) and a place to keep the preference; the web push routes are cookie-only. Nothing is faked in the UI |
| Setup checklist card | deferred | shared shell component (`app-inventory.md` Onboarding); not in the app |
| View history | yes, a page of this app | the clock button in the head opens History: every entry the controller keeps (cleared or not), newest first under day headings, 50 at a time with "Show more" to the very first one, and a search over all of them; a row with something to open opens it |
| Empty state, error state, loading state | done | Empty is one line, "No new notifications", with no picture. The error is "Can't load notifications" with "Check that your home server is on and connected, then try again." and Try again; the server's own text is not shown. Loading is "Loading...". A failed refresh keeps the last list and says "Could not refresh. Showing the last list." |
| Screen reader announcement of new pinned requests | partial | rows carry accessible names including "unread"; the toast and error text use the alert role. A dedicated live announcement is deferred (needs a Qt accessibility announce API in the foundation) |
| A11y: dismiss label "Dismiss: {title}", consent group "Consent actions", Allow/Deny names spell out scopes and project, alerts | done | |
| Keyboard: Up/Down between rows, Enter/Space open, Delete dismiss, `M` mark read, Tab through row, dismiss, actions | done | |
| Motion with reduced-motion | done | every duration comes from `Look`, zero when `TaosStyle.reduceMotion` |

## Decisions

| Spec item | Status | Notes |
|---|---|---|
| Three tabs (Pending (N), Archive, Withdrawn) with real tab semantics | done | waiting is the list beside one question; Answered section counts all answered decisions, shows the newest five, and offers a "Show all (N)" row to open Earlier decisions (Segmented: Answered, Withdrawn). Search looks through all loaded answered and withdrawn decisions. Both Earlier lists load further pages of 200 on scroll so history never ends silently. `--tab=pending` leaves the earlier page |
| Header, pending badge, "paused" tag | done | |
| Access requests section (chip, framework, claim, quoted reason, scope chips, consent) | done | `GET /api/agents/auth-requests?status=pending` |
| Scope requests section (chip, project, name and id, reason, one checkbox per scope, required deny reason, effective binding) | done | `GET /api/agents/scope-requests?status=pending`; legend "Scopes to grant", labels "Grant {scope}" |
| 409 on approve: refetch, the card disappears | done | any failed consent call refetches the list |
| Decision card: agent badge, Blocking badge, relative time (mixed formats), question, gate details, context, notes | done | `GateGrantDetails` ported; the new look shows the agent's name and picture, large question and choices, one note field opened by "Add a note", and Deny and Approve as a cross and a tick; the project id and the type label are no longer shown |
| single_select, multi_select, approve_deny, free_text | done | Other row with a textarea (20000), answer note (500), submit rules as the web app |
| Recommended tag and rationale | done | |
| Answer POST with `error ?? detail` text | done | the controller's `{"error"}` sentence is shown verbatim; `source:"native"` is sent and `answered_by` is left empty, but the controller records `in_app` for every session answer (`decisions.py:691-700`), so the native source is not visible afterwards |
| Add note (500, Enter submits) | done | |
| Archive and Withdrawn cards, lazy supersession history, "No earlier versions." | done | `decisions.history` on first expand |
| States: Loading on first load only, silent refresh, empty states, failed refresh keeps the list | done | |
| Live: `decision.answered`, `decision.note`, `decision.withdrawn`, plus `notification.added`; refetch on window focus | done | `notification.added` is added because the controller emits no event when a decision or request is created |
| Focus moves to the next pending card after an answer | done | |
| Device-bearer phone build hides gate answering | not applicable | the app uses a session; the controller refuses gate answers from a device bearer with its own 409 text, which is shown |
| Typed-but-unsent text is the only local state; nothing cached across launches | done | |
| Desktop master-detail layout | deferred | optional in the spec; single column used on every width |
| Shell badge for the pending count | deferred | spec says "if one is added"; `LiveQuery` count is available to the shell |
| Chosen question survives loading; earlier decisions one source | done | `ensureSelection` waits until access, scope and pending have loaded or failed, and never replaces an `answered:` key; Up and Down stay in a text field and in the list; the waiting header carries the count; 36 px beside the question, 20 on a phone, 8 px under the Segmented |

## Shared

| Item | Status | Notes |
|---|---|---|
| Foundation API changes | none | `Taos.http` is used for the consent, project, vocabulary and request-list routes, `decisions.list/history` and `notifications.*` ops for the rest |
| Decisions answer through `decisions.answer` op | not used | the op drops `other` when `value` is a string and cannot send `source`; the answer goes through `Taos.http` with the web body plus `source` |
| Inter | partial | declared as the family; not installed on the test host, so screenshots show the fallback face. Bundle the font files with the shell theme |
| Glass | partial | tint, veil, hairlines and a window backdrop are drawn; the blur comes from the compositor and does not render offscreen |

## Notes for whoever extends this

- Lists are a `Flickable` with a `Column` and a `Repeater`, not a `ListView`: rows change height while their consent block loads, and a `ListView` was seen to spin in its refill loop on that. The counts involved are small (pinned requests plus at most 100 rows).
- `LiveQuery` hands lists to QML as sequence wrappers, not JS arrays (`Array.isArray` is false). `Logic.arr()` normalises them; do the same for any new list field.
- `native/apps/CMakeLists.txt` is a top-level project that adds `native/qt` as a subdirectory and builds `my.taos.notifications` and `my.taos.decisions`; another native app builder may add the same file, merge the two lists of `add_subdirectory`.
- Tests: `tst_apps_logic` (routing, store, JS helpers), `tst_apps_ui` (both apps against `tests/fake_apps_controller.py`), `tst_apps_real` (skipped unless `TAOS_REAL_URL` is set). Screenshots: `tests/shots.sh`.
