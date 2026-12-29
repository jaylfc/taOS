# Parity: native Memory

Source of truth: the web app at `origin/dev` (`desktop/src/apps/MemoryApp.tsx`, `components/memory/*`,
`lib/memory.ts`, `lib/memory-api.ts`) and the routes it calls (`routes/memory_management.py`,
`routes/catalog.py`, `routes/librarian.py`, `routes/settings.py`, `routes/agents.py`) with the
`taosmd` 0.4.0 backend behind them. Field names below are the routes', not the web app's.
Code: `native/apps/memory/`, client `native/taos-client/src/memory.rs`.

Status: **done**, **different** (on purpose), **not built** (with the reason).

## Who may see what

A member reads sessions. Every other page says an administrator is needed, and the app offers a member no
change.

## Frame

| Web | Route | Status | Native |
|---|---|---|---|
| Tabs Dashboard, Sessions, Pipeline, Agents, Settings | | done | Side column: Overview, Sessions, How it works, Agents, Settings. On a phone the column is the first screen. |
| Sessions hidden without `catalog`, How it works without `pipeline`; an empty or unreadable answer shows all | `GET /api/memory/backend/capabilities` | done | Same rule. |

## Overview (web: Dashboard)

| Web | Route | Status | Native |
|---|---|---|---|
| KG Entities, triples | `GET /api/memory/stats` `kg.entities`, `kg.triples` | different | "Facts it knows". The web reads `kg_entities`, which the route never sends. |
| Vector Chunks, backend | `GET /api/memory/stats` `vector` | different | "Search index": "Not reported". The controller gives the backend no vector store, so the answer is `{}`. |
| Archive Events, size | `archive.total_events`, `archive.disk_usage_mb` | different | "Events kept". Web reads `archive_events`, never sent. |
| Catalog Sessions, date range | `GET /api/memory/catalog/stats` `total_sessions`, `days_cataloged` | different | "Sessions", with the number of days. There is no `date_range`. |
| Crystals, with lessons | `crystals` | different | "Session summaries": "Not reported" (the answer is `{}`). |
| Last Indexed | catalog `last_split_date` | different | "Last sorted day". Web reads `last_indexed`, never sent. |
| Pipeline Status chips | none | not built | No route reports stage states (`pipeline` is never in an answer). |
| Recent Errors | none | not built | No route reports them (`recent_errors` is never in an answer). |
| Refresh | the same reads | done | Refresh button, Ctrl+R, F5. |
| Loading | | done | Skeletons. |
| Failed read shows as "-" | | different | Plain words, Try again, and the last real answer stays on the screen. |
| (new) Is memory working, what needs attention, for whom | `GET /api/settings/memory-url`, `/api/agents` | different | Verdict, a list of what needs attention, and the agents. |

## Sessions

| Web | Route | Status | Native |
|---|---|---|---|
| Calendar, month before and after, today and chosen day marked | | done | Month grid; arrow keys move by day and week. |
| Calendar / Feed switch | | done | Calendar / List. List is one day's sessions without the calendar, today at first. |
| Sessions of a day | `GET /api/memory/catalog/date/{date}` | done | |
| Search box, Search, result count, Clear | `GET /api/memory/catalog/search?q=` | done | Enter or Search. The route gives at most 20 and the app says so at 20. |
| Card: topic, category, description, date, times | `topic`, `category`, `description`, `date`, `start_str`, `end_str` | different | The web prints `start_time`, which is a raw number. Times are UTC and say so. |
| Sub-sessions count and list | none | not built | No route sends `sub_sessions`. |
| Crystal Narrative | none | not built | No route sends `crystal_narrative`. |
| View raw | `GET /api/memory/catalog/session/{id}/context` `archive_lines` | different | The web waits for `raw_lines`, never sent, so it never shows. Native reads the session: who, when and the words of each event. At most 100 lines, said when reached. Secrets the archive did not redact are masked. |
| Back | | done | On a wide window the list stays beside the session. |
| "Select a date", "No sessions found", "Loading sessions" | | done | Each drawn, plus error with Try again. |
| (not on the web) | `.../catalog/range`, `.../recent`, `.../session/{id}` | not built | The web app does not use them. `taosctl catalog` does. |

## How it works (web: Pipeline)

| Web | Route | Status | Native |
|---|---|---|---|
| (no explanation) | | different | Three plain steps: sorted into sessions, given titles, summarised. |
| Processing Tier: Auto, 1, 2, 3 | none | not built | The choice is never sent to the controller. A run names the model it used and says when the controller was too small for summaries. |
| Enable crystallization switch | none | not built | Never sent either. The run result says whether summaries were skipped and why. |
| Index Yesterday | `POST /api/memory/catalog/index {date}` | done | "Sort yesterday". |
| Specific Date, Run | the same | done | |
| Date Range, end optional ("today") | `{start_date, end_date}` | different | An empty end is sent as today. The web sends only the start and the controller then sorts yesterday. |
| Rebuild Full Index, "This will reindex everything. Continue?" | `POST /api/memory/catalog/rebuild` | different | The web posts `{force:true}` to `/index`, which only sorts yesterday. Native calls the rebuild route after a question that names what is replaced (session titles, descriptions and numbers) and what stays (every kept event). |
| Pipeline History with running, done, failed | the answers | different | This window's runs. Failures are read from `split.error`, `enrich.errors`, `crystallize.errors`; the web shows every answered run as a success. |
| Buttons off while running | | done | One run at a time. No answer in time is "still running", not failed. |

## Agents

| Web | Route | Status | Native |
|---|---|---|---|
| Table: colour, name, strategy, layers, backend | `GET /api/agents`, `GET /api/agents/{name}/memory-config` | different | A list by display name. The web reads `strategy`, `layers`, `backend` from the agent list, which has none of them; native reads the memory settings of the agent that is opened; until then its row shows its memory mode. No backend column: nothing sends one. |
| "No agents found" | | done | |
| Strategy: contextual, episodic, semantic, hybrid, none | `PUT .../memory-config` | different | The choices are the service's own (`default_strategy` in the settings schema) and the stored value. |
| Active Layers: archive, catalog, vector, kg, crystal | the same | done | Switches. With none chosen the page says nothing has been chosen yet. |
| Save, Saving, Saved | the same | different | Each change is saved at once, merged into what was read. Nothing is saved over settings that could not be read, and a refused save is said. |
| Close | | done | Back / choose another agent. |

Nothing in `taosmd` 0.4.0 or the controller reads an agent's stored strategy or layers, so changing them
is only a record today. The page says so.

## Settings

| Web | Route | Status | Native |
|---|---|---|---|
| Memory model: current or "Built-in default", Change model, Use built-in default, "needs a newer taOSmd" | `GET/PUT /api/memory/model` | done | |
| Model picker | `GET /api/providers/models?refresh=true` | different | The models of the providers list (`GET /api/providers`), with search. |
| Service card: local or remote, reachable, address, name, version, tier | `GET /api/settings/memory-url`, capabilities | different | "On this controller", "On <computer name>", or "On another computer" when the controller only has a numeric address. The window never shows the address; the box that changes it starts empty. |
| Switch to remote, Connect, not reachable message | `PUT /api/settings/memory-url` | different | The controller saves an address even when nothing answers there, so the app asks first and says so afterwards with the way back. |
| Revert to local | the same, `http://localhost:7900` | done | |
| Backend Settings from the schema: switch, choice, number, text, description | `GET .../settings-schema`, `GET /api/memory/settings` | done | Titles are made from the field names (the schema has none). A time written as cron is put in words below the field. |
| "No settings available" | | done | |
| Save Settings, "Settings saved", error | `PUT /api/memory/settings` | different | Only changed fields are sent. A number outside its limits is refused before sending. A save that fails keeps what was typed (unless the answer is that only an administrator may). |
| Reload | the same reads | done | |

## For agents (the same actions without the window)

Deep links: `--page overview|sessions|how|agents|settings`, `--item <session number or agent name>`,
`--date YYYY-MM-DD`, `--query <words>`, `--sheet model|service|rebuild`.

| In the window | Engine call (`MemoryEngine`) | Client operation |
|---|---|---|
| Refresh | `refresh()` | the reads |
| Choose a day, search, read | `showDay(date)`, `search(text)`, `openSession(id)` | `memory.sessions_on`, `memory.search`, `memory.session` |
| Sort yesterday, a day, a range | `sortDay(date)`, `sortRange(from, to)` | `memory.index` |
| Rebuild | `rebuild()` | `memory.rebuild` |
| Agent strategy, layer | `setStrategy(agent, value)`, `setLayer(agent, layer, on)` | `memory.set_agent_config` |
| Memory model | `setModel(id)`, `useBuiltInModel()` | `memory.set_model` |
| Service address | `connectService(url)`, `useLocalService()` | `memory.set_endpoint` |
| Settings | `edit(key, value)`, `saveSettings()` | `memory.set_settings` |

The app never deletes a memory record.
