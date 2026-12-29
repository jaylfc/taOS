# Parity: native Providers

Source of truth: the web app at `origin/dev` (`desktop/src/apps/ProvidersApp.tsx`) and the controller it
has to work with, `v1.0.0-beta.59` (`tinyagentos/routes/providers.py`, `routes/secrets.py`).
Code: `native/apps/providers/`, client `native/taos-client/src/providers.rs`.

Status: **first cut** (this app), **later** (not this card), **different** (on purpose).

| Web | Route | Status | Notes |
|---|---|---|---|
| Providers from the settings file and from workers | `GET /api/providers` | first cut | Three groups. The list probes every provider and can take over ten seconds: the last list stays up with "Checking...". |
| State and answer time | the same | different | "Answered" says the service answered. It never says the key works: the probe carries no key. |
| Test | `POST /api/providers/test` | different | "Check now". The web app counts "not allowed" as good and says the key works; this does not. |
| Switch on or off | `PATCH` | first cut | |
| Key | `POST`/`PUT /api/secrets` | first cut | Never shown. Replacing is followed by a `PATCH` so the controller looks again. A key other providers use too is left as it is and this provider gets its own, unless "Change it for them too" is switched on. A key kept in the settings file is shown as such and can be replaced by a stored one. |
| Edit (address) | `PATCH` | different | Always changed in place. The web app deletes and adds again, and can lose the provider. |
| Add | `POST /api/secrets`, `POST /api/providers` | different | A key that cannot be saved stops the add. A key saved by an add that then fails is removed again. A secret name already in use gets `-2`, never an overwrite. |
| Delete | `DELETE /api/providers/{name}` | different | Asks first and names the agents that use it. The saved key stays unless asked, and never goes while another provider uses it. |
| Start, stop, start by itself, minutes before it stops | `POST .../start`, `.../stop`, `PATCH` | first cut | Programs taOS looks after. |
| Models | from the list | first cut | Search, first four, then all. |
| Used by | `GET /api/agents` | native only | Agents whose chosen or permitted models are in the list. A member sees only their own. |
| Members | `is_admin` | first cut | Read only. |
| Priority | `PATCH /api/providers/{name}`, then `GET /api/providers` | first cut | Shown and editable, 1 to 999, lower goes first. The controller takes it from #5186; an older one answers "updated" and ignores it, so the window reads the list again and says "This controller cannot change the order yet. Update it first." |
| "Where do I find my key?" | | later | The web app has no addresses for it. |
| Worker install instructions | | later | |

## The same operations for agents

Every change in the window is one engine call and one or two client operations, listed here so an
agent can do the same without the window.

| Window | Engine (`ProvidersEngine`) | Client operations |
|---|---|---|
| The list | `refresh()` | `providers.list`, `providers.types`, `agents.list` |
| Check now | `check(name)` | `providers.test` |
| Use this provider | `setEnabled(name, on)` | `providers.patch` |
| Change the address | `setUrl(name, url)` | `providers.patch` |
| Change the order | `setPriority(name, 1..999)` | `providers.patch`, then `providers.list` |
| Start by itself, minutes | `setAutoManage`, `setKeepAlive` | `providers.patch` |
| Start, Stop | `start(name)`, `stop(name)` | `providers.start`, `providers.stop` |
| Add | `add({type, name, url}, key)` | `secrets.create`, `providers.add` |
| Replace the key | `replaceKey(name, key, everyone = false)` | `providers.list`, `secrets.replace` or `secrets.create`, then `providers.patch` |
| Remove | `remove(name, deleteKey)` | `providers.remove`, `providers.list`, `secrets.delete` |

Deep links: `taos-providers --provider <name>` and `--sheet add|key|address|priority|remove|form:<type>`.
