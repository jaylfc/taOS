# Channels: parity with the web app

Web: `desktop/src/apps/ChannelsApp.tsx`. Routes: `tinyagentos/routes/channels.py`, `channels.py`,
`routes/channel_hub.py`, `routes/secrets.py`. Native: `apps/channels`.

## What the controller does (and does not)

- A saved channel is a row (`agent`, `kind`, `config`, `enabled`). Saving one does not start anything:
  connectors are started by `POST /api/channel-hub/connect`, which neither app calls. The native app
  reads `GET /api/channel-hub/status` and shows one of four states, each with an icon and a word:

  | State | When |
  |---|---|
  | On | Switched on, and the controller lists it as running. It never says whether messages get through, so the app does not say so either. |
  | Off | Switched off and not running. |
  | Needs attention | Switched on but not running, or switched off and still running (the switch does not stop a connector). |
  | Not known | The controller gave no answer about what runs. Also a web chat or webhook that is not running yet: the controller starts those with the first message. |
- No last problem is recorded anywhere, and there is no test route.
- Adding an agent's kind again replaces the row, with a new id, switched on. The native app warns, and
  switches it off again after editing one that was off.
- Secret fields hold the NAME of a secret. The web form shows them as plain text boxes labelled
  "(from Secrets)", so a token typed there is stored in the channel and shown by the web app.
- The secret store is admin only. A member sees and changes only their agents' channels.

## Features

| Web feature | Route | Native | Where / why |
|---|---|---|---|
| Title and count "n configured" | | different | Title; the groups carry the rows. |
| Add Channel button, empty state "Connect your first channel" | | done | Side column plus; the right side (a narrow window: in place of the list) says what a channel is and offers Add channel. |
| "Loading channels..." | `GET /api/channels` | different | Words and blocks in the shape of what is coming. |
| Failed read shows an empty list | | different | Says so on the right side (a narrow window: in place of the list), offers Try again, keeps the last list. |
| Row: agent, kind, enabled or disabled | `GET /api/channels` | done | Grouped under the agent; kind by its name and its own picture; state as an icon and a word. |
| Row: config values joined | | different | Not on the row: they can hold secrets. |
| Detail: agent, kind, status, configuration | `GET /api/channels` | done | Page, with the state in a sentence. Secret names only when the secret store knows them; plain text and number fields the kind declares show their value; a webhook address and any key the kind does not declare say "Set, not shown". |
| Delete with a browser confirm | `DELETE /api/channels/{agent}/{type}` | done | Remove, after a sheet that names it. |
| Add form: agent | `GET /api/agents` | done | By display name. |
| Add form: kind, Easy and Advanced groups | `GET /api/channels/types` | done | First step of the sheet, with each description. |
| Add form: fields of the kind | | done | Required, numbers and defaults honoured. Anything that is or can hold a secret, a webhook address included, is a hidden field; the form is emptied when it is saved, closed, or the person signs out. |
| Add form: built-in fallback kinds | | not built | Made-up data; a failed read says so with Try again. |
| Add errors (server text) | `POST /api/channels` | different | Own words. |
| Switch on and off | `POST /api/channels/{id}/toggle` | added | The web app has no control for it. |
| Edit | `POST /api/channels` | added | Values left alone are kept. |
| Token typed and saved in Secrets | `POST /api/secrets` | added | Administrator only, granted to no agent. A member fills in no secret field: what they type cannot be checked against a name. Replacing a token leaves the old secret in Secrets. |
| Connect and disconnect a running bot | `/api/channel-hub/connect` | not built | Not in the web app. |

## Operations for agents

| Window | Engine (`ChannelsEngine`) | Client operation |
|---|---|---|
| Open, F5, Ctrl+R | `refresh` | `channels.list`, `channels.live`, `channels.kinds`, `channels.secret_names`, `agents.list` |
| Add channel | `add` | `channels.secret_create`, `channels.add` (`channels.secret_delete` if refused) |
| Save changes | `save` | the same, plus `channels.set_enabled` if it was off |
| Switch | `setEnabled` | `channels.set_enabled` |
| Remove | `remove` | `channels.remove` |

Deep links: `--item <id>`, `--page new|new:<kind>|edit|remove` (edit and remove need `--item`).
