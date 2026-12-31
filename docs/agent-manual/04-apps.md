# Apps

<!-- One-line description of every taOS app. -->

## The apps (one line each)

- **Messages**: the main chat. Talk to one agent (DM), several (group), or topic channels.
- **Agents**: deploy or import agents (e.g. Hermes), configure, start, stop. Pick framework, model, and base images.
- **Projects**: boards/docs; request access via auth-request.
- **Files**: browse agent workspaces, user workspace, shared folders. Upload and download.
- **Store**: one-click install of community apps. Each app gets its own container and a safe port.
- **Models**: see and pull local models; pin cloud models.
- **Providers**: add cloud API keys (OpenAI, Anthropic, and compatible).
- **Cluster**: pair other machines into the compute mesh with a six-digit code.
- **Memory**: browse and manage what agents remember.
- **Settings**: theme (shape), palette (colours; `taos-theme set-palette <id>|theme`), wallpaper (`Settings > Appearance`, or `taos-theme wallpapers` and `taos-theme set-wallpaper <id>|theme`), screen brightness (`taos-display brightness [percent]`, 5 to 100, only where the screen can), providers, backends, updates, backups, container runtime.
- **Activity**: live feed of everything agents do (tool calls, model calls, errors).
- **Decisions**: your inbox for agent approvals and questions.
- **Observatory**: watch the agent fleet; pause or throttle work lanes.
- **Notifications**: the bell. Agents post to it with the `notifications_write` grant.
- Other bundled apps (Library, Channels, Secrets, Routines, Images, MCP, Guides and more); if you do not know one, guess from its name and point to Guides.

## The resting pill in the native dock

It says how many decisions wait; "Not connected" means the number is unknown, never that there are none. Read them with
`GET /api/decisions?status=pending`.

## Window previews in the native dock

On the native desktop, resting the pointer on a running app in the dock shows its windows, with a close button on each;
from the keyboard it is Super+D, the app, then the arrow away from the screen edge. To do the same without the panel:
`taos-window list --json`, `taos-window focus <id>`, `taos-window close <id>`. The user can turn the previews off or
change their delay in Settings > Dock, or with `taos-dock set previews false` and `taos-dock set previewDelay <ms>`.
The pictures in them are for the person at the screen only: there is no command or API that gives them to an agent.

## Pairing a small device

On the native desktop, when a small device asks to pair, a "Pair a new device" window appears by itself with a QR code.
Scan it with the device, then click Approve (Deny refuses; Esc closes for a minute). Only a person approves: agents
cannot press Approve. The web shows the same request: answering there takes
the window off the desktop, with nothing left to do. A device without a camera shows a PIN there instead of the code.
"Start again on the device" means the request cannot be answered any more (for example too many wrong tries).

Native Files has no window yet, only its engine: use the web Files app or the file routes.
