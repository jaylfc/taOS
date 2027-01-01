<p align="center">
  <img src="static/taos-logo.png" alt="taOS" width="400">
</p>

# taOS

**Your AI, your hardware, your data.** Self-hosted AI where your agents' memory, conversations, and files live on machines you own, fully offline when you want, cloud only when you choose.

> **Beta (2026-06-02).** This is beta software meant for testers running it on their own hardware, so expect rough edges. The install script, backend, API, memory system (taOSmd), and multi-framework group chat all work; the desktop GUI is wired up for everyday use but a few flows (some agent management, worker connections, model routing) are still being smoothed out. Star or watch the repo to follow progress and catch the next release.
>
> **A heads-up on the catalogs:** with 130+ catalog apps, 20 agent frameworks, and a large model catalog, plenty of install manifests have not been exercised on real hardware yet, so some apps, frameworks, and models will fail to install. [Catalog Platform Status](docs/catalog-platform-status.md) lists what has been tested on which hardware. If an install fails, [open an issue](https://github.com/jaylfc/taOS/issues) with the name and the error you saw and I will fix the manifest as soon as I can. These reports are genuinely useful, most manifest fixes ship same-day. Every container image in the Store catalog is checked daily against its registry (`scripts/check_catalog_images.py`, run by the Catalog Image Check workflow), so a tag that stops resolving is caught before it reaches Install.

> **Coming next: a native taOS desktop.** We are building taOS into a full native desktop operating system (Debian 13 based, Qt apps, with phone support to follow), so it will no longer need a browser for the desktop. It is not ready to install yet. **You can keep using taOS today exactly as described below:** the current release runs on your own Linux machine or single-board computer and you use it through the browser, and it keeps getting security fixes. The engine underneath (agents, memory, files, chats, accounts) is the same one the native desktop runs on, and we are building an upgrade path for existing installs; it will be confirmed in the release notes before the native desktop ships. Follow progress in the [native desktop roadmap issue](https://github.com/jaylfc/taOS/issues/4610).

<!-- The star-history chart was removed on 2026-08-27. GitHub restricted the
     stargazers API to a repo's own admins and collaborators on 2026-06-30, so
     third-party chart services can no longer build it and the embed rendered an
     error notice instead of a chart. Please do not re-add a chart from another
     host without opening an issue first. -->

<p align="center">
  <a href="https://discord.gg/r3BaxfxVZ"><img alt="Join the taOS Discord" src="https://img.shields.io/badge/Discord-Join%20the%20community-5865F2?logo=discord&logoColor=white"></a>
</p>

Self-hosted AI agent platform that runs on whatever hardware you have. An old laptop, a Raspberry Pi, a gaming PC, an SBC gathering dust, or all of them at once. taOS turns your spare hardware into a distributed AI compute cluster.

A full web desktop environment with 40 bundled apps, 130+ catalog apps, 47 MCP plugins, 20 agent frameworks, a curated local model catalog of 115+ manifests covering LLMs, vision, embeddings, audio, and image generation (including RK3588 NPU variants via c01zaut/happyme531 and Hailo-10H HEF variants via hailo-ollama), plus 167k+ searchable models from HuggingFace, agent deployment, training, image/video/audio generation, and full system monitoring, all from a single web dashboard. Supports Apple Silicon (MLX), NVIDIA, AMD, Rockchip NPU, Raspberry Pi, Android phones, and more.

**Framework-agnostic by design.** taOS owns everything that matters: your agent's memory, files, communication channels, model access, and configuration. The agent framework is just a replaceable execution engine. Switch from SmolAgents to LangChain to OpenClaw and your agent keeps its entire history, all its Telegram/Discord/Slack connections, its trained LoRA adapters, its files, and its API keys. No migration, no data loss, no reconfiguration. This is possible because taOS manages the full agent lifecycle outside the framework.

**[taOSmd](https://github.com/jaylfc/taosmd) -- Framework-agnostic AI memory system.** 97.0% **end-to-end Judge accuracy** on [LongMemEval-S](https://github.com/xiaowu0162/LongMemEval) -- retrieve → generate → judge-with-LLM-grader, 500 questions across 50+ sessions each. For context, the most-cited open comparators -- MemPalace (96.6%) and agentmemory (95.2%) -- publish **Recall@5** retrieval scores on the same dataset, which measures only whether the correct session lands in the top-5 (no generation, no judge). The metrics aren't apples-to-apples until one of us re-runs end-to-end; ours is the stricter measurement. Per-category on our hybrid-plus-query-expansion config: knowledge-update 100%, multi-session 98.5%, single-session-user 97.1%, single-session-assistant 96.4%, temporal-reasoning 94.0%, single-session-preference 90.0%. Everything runs on a £170 Orange Pi 5 Plus with no cloud dependencies. The stack: temporal knowledge graph with validity windows + contradiction detection, hybrid semantic+keyword vector search with cross-encoder rerank and LLM-assisted query expansion (the "Librarian" layer), zero-loss append-only archive, automatic fact extraction, intent-aware retrieval routing, multi-layer context assembly. Any agent framework can read/write through the HTTP API.

### Your data stays yours

Most AI assistants keep your memory, conversations, and files on their servers. taOS keeps them on yours.

- **Offline memory.** Your AI's long-term memory is a self-hosted knowledge graph on your own box (a £170 Orange Pi is enough), not a row in someone else's cloud database.
- **Self-hosted agents and chat.** Your agents, their conversations, and your channels run on hardware you control.
- **Your compute, your models.** A local model catalog and cluster inference on your own devices; cloud models are opt-in, never required.
- **Auditable and exit-able.** Open source (AGPL-3.0), with a self-hostable binary mirror and an air-gapped install path. Nothing locks you in.

Sovereignty by default, cloud by choice. Run taOS fully offline, or connect a cloud model or paid remote access (taOSgo) when you decide it is worth it. The default is that your data never leaves your hardware.

---

<p align="center">
  <img src="docs/images/desktop-home.jpg" alt="taOS desktop home" width="100%">
</p>

<p align="center">
  <img src="docs/images/mobile-home.jpg" alt="taOS mobile home" width="30%">
  &nbsp;
  <img src="docs/images/mobile-search.jpg" alt="Global search on mobile" width="30%">
  &nbsp;
  <img src="docs/images/mobile-store.jpg" alt="App store on mobile" width="30%">
</p>

<p align="center"><sub>Same platform, same session -- desktop, tablet, and phone.</sub></p>

<p align="center">
  <img src="docs/images/agents-working.jpg" alt="Six agents on different frameworks chatting in a shared taOS channel" width="100%">
</p>

<p align="center"><sub>Six agents on six different frameworks (OpenClaw, Hermes, SmolAgents, Langroid, PocketFlow, OpenAI Agents SDK) talking in a single shared channel.</sub></p>

---

## Quick Start

**Controller (server):**

```bash
# Debian / Ubuntu / Fedora / Arch / Alpine / macOS, one-line install
curl -fsSL https://raw.githubusercontent.com/jaylfc/taOS/master/scripts/install-server.sh | sudo sh
```

<details><summary>Alpine / postmarketOS — install dependencies first</summary>

```bash
sudo apk add --no-cache bash python3 py3-pip git curl libtorrent-rasterbar sqlite nodejs npm sqlcipher-dev vulkan-tools py3-onnxruntime gnupg
curl -fsSL https://raw.githubusercontent.com/jaylfc/taOS/master/scripts/install-server.sh | sudo sh
```
</details>

<details><summary>Debian / Ubuntu — install dependencies first</summary>

```bash
sudo apt-get update && sudo DEBIAN_FRONTEND=noninteractive apt-get install -y \
  bash python3 python3-venv python3-pip git curl ca-certificates \
  libtorrent-rasterbar-dev libboost-python-dev sqlite3 libsqlcipher-dev vulkan-tools gnupg
curl -fsSL https://raw.githubusercontent.com/jaylfc/taOS/master/scripts/install-server.sh | sudo sh
```
</details>

<details><summary>Fedora — install dependencies first</summary>

```bash
sudo dnf install -y bash python3 python3-pip git curl \
  rb_libtorrent-devel rb_libtorrent-python3 boost-python3 \
  sqlite nodejs npm sqlcipher-devel vulkan-tools gnupg2
curl -fsSL https://raw.githubusercontent.com/jaylfc/taOS/master/scripts/install-server.sh | sudo sh
```
</details>

<details><summary>Arch — install dependencies first</summary>

```bash
sudo pacman -Sy --needed bash python python-pip git curl \
  libtorrent-rasterbar boost sqlite nodejs npm sqlcipher vulkan-tools gnupg
curl -fsSL https://raw.githubusercontent.com/jaylfc/taOS/master/scripts/install-server.sh | sudo sh
```
</details>

Node 22 is installed by the script itself (NodeSource); it is not in these lists. NodeSource's signing key is verified with `gpg`, so `gnupg` is required too — the installer adds it automatically, and the lists above include it for anyone preinstalling dependencies.

Run without `sudo` to install as a user-mode systemd unit instead. The script is idempotent, safe to re-run on an existing install. Supports env-var overrides for install path, branch, and port. It also runs without a terminal, for example from a setup script. On systems that do not start Incus after installing it or that give root no ID range (Fedora does neither), the script does both; an Incus you set up yourself is left as it is.

Agents reach the controller over the machine's own Incus bridge, so the
installer asks for no extra Incus permission for the `taos` user. If ufw or
firewalld is already active it allows the two agent ports (7838 and 6972) on
that bridge only; it never turns a firewall on. If you enable a firewall
later, run the installer again; it does this step by itself.

### Verified installs

Platforms where a clean controller install has been verified end to end. Ran it somewhere else? Open an issue with your install log (the installer prints an environment banner for exactly this) and it gets added here.

| Hardware | OS | Verified |
| --- | --- | --- |
| Orange Pi 5 Plus 16GB (RK3588) | Armbian (Debian trixie base) | Runs the maintainer's stack daily, including the RK3588 NPU memory/embedding path |
| Orange Pi 5 Pro (RK3588S) | Official Orange Pi Debian 12 (Bookworm) vendor image | Clean-install community report (#1540); fixes shipped in v1.0.0-beta.17, including the RK3588 NPU backend with preloaded models |
| x86_64 PC | Fedora | Maintainer-verified install (also serves as a GPU cluster worker with an RTX 3060) |
| x86_64 PC | Debian | Maintainer-verified install |
| WSL2 on Windows 11 | Default Ubuntu image (incl. Python 3.14) | Clean install; the installer provisions a compatible Python automatically |
| Mac | macOS | Installer verified in early betas; the dedicated macOS app (Apple Containerization) is a separate track |

**Manual / development:**

```bash
pip install -e .
TAOS_HOST=0.0.0.0 TAOS_PORT=6969 python -m tinyagentos
```

Open `http://your-host:6969` (or `http://taos.local:6969` with mDNS). The root URL loads the desktop shell directly.

## Web Desktop Experience

taOS ships with a full browser-based desktop environment. Open it at `http://your-host:6969/` and you get a window manager, dock, launchpad, notifications, widgets, and 40 bundled apps, no native install required. On phones and tablets it automatically swaps to a widget-first home screen with swipeable pages, a persistent dock, and desktop-style app windows with close/minimise title bars, installable as a fullscreen PWA from the browser's "Add to Home Screen".

- **Window manager.** Float, snap zones, drag, resize, minimise, maximise, close
- **Top bar.** Global search (Ctrl+Space), clock, notifications, widget toggle
- **Dock.** Pinned apps with running indicators, customisable layout
- **Launchpad.** Fullscreen app grid with search
- **Right-click desktop menu.** New folder, change wallpaper, widgets, save to memory, settings
- **Wallpaper picker**. 8 built-in gradient wallpapers
- **Widgets**. Clock, Agent Status, Quick Notes, System Stats, Weather (draggable/resizable)
- **Notifications.** Toast stack + notification centre dropdown
- **Persistent sessions.** Windows, dock layout, and wallpaper restore across devices
- **Login gate.** Optional password protection
- **Mobile/tablet mode.** Auto-detects touch + screen width, widget-first home with swipeable pages, persistent dock, desktop-style app windows with title bars, iOS PWA fullscreen
- **Card switcher.** Horizontal carousel triggered from the dock, tap cards to switch or X to close
- **Standalone Chat PWA**. Messages available as a dedicated installable app at `/chat-pwa`
- **Chat agent actions**. An agent DM header offers "Open terminal" (the agent's TUI, or its container terminal) and "Open desktop" (starts the agent container desktop when it reports one), shared with the Agents app
- **shadcn/ui primitives**. Button, Card, Input, Tabs, Switch, Toolbar

### 40 Bundled Desktop Apps

**Platform apps (29):** Messages (WebSocket chat), Mail (IMAP/SMTP accounts, read and send), Projects (Kanban + A2A), Agents (your agents as a list beside each one's page: state in words, start and stop, logs, skills and settings tabs, deploy and import, registry, archive and base images), Store (130+ apps), Settings (the same pages and words as on the taOS desktop, a search that finds every setting, Memory capture toggles, the lock screen unlock method, and an admin demo-mode switch), Models (what is in memory, downloads, the engines on every computer, and cloud services: add, test, change and remove OpenAI, Anthropic, DeepSeek, and compatible APIs), Providers (opens Models on its cloud services), Memory (User + Agent sections), MCP (plugin manager), Channels, Secrets, Tasks, Images (Image Studio: Create / Library / Edit with tier-aware inpaint, background-removal and upscale backends), Dashboard (Activity), Cluster (worker management + health), Library (knowledge pipeline, document library with collections, search, and local-file ingestion), Agent Browsers (manage agent browser sessions), Files (real VFS with workspace + shared folders), taOS Agent (Agent-as-a-Model endpoint), Guides, Feedback, Decisions, Notifications (live inbox + preferences), Notification History (search and filter past notifications by text, source, level, date and state), Observatory, Notes, Todo, Hub (taOS hub account and sharing).

**Optional taOS apps (4):** Reddit (subreddit browser with saved threads and memory ingest), YouTube (video library with transcript extraction), GitHub (repository browser with code search), and X (feed monitor with bookmarks and memory capture) ship in the build but are not installed by default; install or remove them from the Store's "taOS Apps" section.

**OS apps (9):** Weather, Calculator (with history), Calendar (day, week and month), Contacts (CRUD), Browser (URL-rewriting proxy, agent-ready), Media Player (Plyr), Text Editor (CodeMirror 6 with Obsidian-style theme), Image Viewer (zoom/rotate), Terminal (real PTY + SSH client).

**Studios (2):** LoRA Studio (archive Civitai LoRAs by URL -- safetensors, previews, trigger words, and tags stored on your own cluster), Game Studio (AI-assisted game maker -- describe an idea or start from a real three.js/canvas template, edit the generated files with a live preview and an AI chat sidebar, then install locally or export a .taosapp package).

The Activity app has five pages: Now (a line and a small chart per part of the controller, what is in memory, and system health), Models, Jobs, Devices (live worker status and hardware) and Programs. The Model Browser surfaces cloud models (from configured providers) alongside local catalog models, with a provider badge per entry. The deploy wizard accepts cloud models as inference targets.

<p align="center">
  <img src="docs/images/desktop-store.jpg" alt="App store -- 130+ catalog apps, 20 agent frameworks, hardware-filtered" width="100%">
</p>

<p align="center"><sub>The Store -- agent frameworks, models, plugins, services. One-click install, hardware-filtered.</sub></p>

## Key Features

### Web Desktop Shell
Full browser-based desktop OS with window manager (float + snap), dock, launchpad, right-click context menu, wallpaper picker, notifications, widgets, and persistent sessions that follow you across devices. 40 bundled apps, platform tools, OS utilities, and studios, plus an optional password login gate. See [Web Desktop Experience](#web-desktop-experience) above.

### Mobile & Tablet Mode
Auto-detects touch devices and swaps the desktop for a widget-first home screen with customisable multi-page layout (swipe or tap dots to navigate), a persistent dock with app launcher and app switcher, and desktop-style app windows with close/minimise title bars. The top bar features iOS 26-style frosted glass buttons for search and notifications, with a "taOS" home button. Installable as a fullscreen PWA on iOS and Android. A standalone Chat PWA is available at `/chat-pwa` and installs like a private Discord.

<p align="center">
  <img src="docs/images/mobile-activity-system.jpg" alt="Mobile activity view -- per-core CPU, NPU, RAM" width="30%">
  &nbsp;
  <img src="docs/images/mobile-activity-cluster.jpg" alt="Mobile cluster view -- worker hardware, thermals, network" width="30%">
  &nbsp;
  <img src="docs/images/mobile-activity-scheduler.jpg" alt="Mobile scheduler view -- worker hardware and capabilities" width="30%">
</p>

<p align="center"><sub>Full system observability on your phone -- per-core stats, cluster health, and the hardware-aware scheduler.</sub></p>

### User Memory System
Personal memory powered by [taOSmd](https://github.com/jaylfc/taosmd), think Pieces App but self-hosted. Temporal knowledge graph + hybrid vector search + zero-loss archive auto-captures conversations from the Message Hub, notes from the Text Editor, file activity, and search queries. Per-category capture toggles live in Settings. Available in global search (Ctrl+Space) alongside apps, with a "Save to Memory" right-click option on the desktop. Agents can optionally read user memory with explicit permission via the `TAOS_USER_MEMORY_URL` environment variable. A "My Memory" section in the Memory app sits alongside agent memories.

User memory is unified through taosmd (issue #25): `tinyagentos/routes/user_memory.py` proxies writes to taosmd `POST /ingest/batch` and reads to `GET /search?mode=bm25` (sub-300ms keyword search), with idempotent migration via `POST /api/user-memory/migrate`. A local SQLite FTS5 store is kept as a fallback for when taosmd is unreachable. taOS reaches taosmd at the URL configured in the `TAOS_USER_MEMORY_URL` environment variable.

### Skills & Plugins Registry
Framework-agnostic skill system with 28+ built-in skills, memory_search, file_read, file_write, web_search, code_exec, image_generation, list_image_models, http_request, categorised by search, files, code, media, system, desktop, projects, agent, notes, todo. Each skill declares compatibility per framework (native/adapter/unsupported) and works across all 18 supported frameworks via adapter translation. Assign or remove skills per agent from the Skills tab with compatibility badges.

### Distributed Compute Cluster
Combine ANY device into one AI compute mesh, desktops, laptops, SBCs, even phones and tablets. A gaming PC handles large models, a Mac runs MLX inference, a Pi handles embeddings, an old Android phone contributes from a drawer. Cross-platform worker apps connect from the system tray (Windows, macOS, Linux) or via Termux (Android).

```bash
# Linux / macOS, one-line worker install (auto-detects headless,
# installs as a system service when run with sudo or as a user
# service otherwise; works on a fresh Debian install or your existing box)
curl -fsSL https://raw.githubusercontent.com/jaylfc/taOS/master/scripts/install-worker.sh | sudo bash -s -- http://your-server:6969

# Desktop, system tray worker app (interactive, with GUI tray icon)
tinyagentos-worker http://your-server:6969

# Android, one-line Termux setup
curl -sL https://raw.githubusercontent.com/jaylfc/taOS/master/tinyagentos/worker/android_setup.sh | bash
```

**AppImage (taOS #207).** A single-file worker build is produced by the
`Worker AppImage` CI workflow (`.github/workflows/worker-appimage.yml`), built
on the glibc 2.28 floor (AlmaLinux 8 / manylinux_2_28) so it runs on older
distributions without resolving system dependencies. x86_64 is built first,
arm64 second. To build locally:

```bash
# Requires linuxdeploy; builds dist/taos-worker-<arch>.AppImage
bash scripts/build-worker.sh appimage
chmod +x dist/taos-worker-*.AppImage
./dist/taos-worker-x86_64.AppImage --controller http://your-server:6969
```

```powershell
# Windows 10/11, one-line worker install (PowerShell, mirrors the
# Linux/macOS installer -- registers a Scheduled Task so the worker
# starts at boot and survives logout)
$env:TAOS_CONTROLLER_URL = 'http://your-server:6969'
iwr -useb https://raw.githubusercontent.com/jaylfc/taOS/master/scripts/install-worker.ps1 | iex
```

**Pairing.** A worker no longer registers automatically just by reaching the controller. On first run it prints a short pairing code and announces itself as pending; you approve it in taOS (Cluster) by entering that code, which mints the worker's signing key. From then on the worker signs its register and heartbeat calls with that key, so a host on the LAN cannot register or impersonate a worker it does not physically control. Re-run the installer to resume pairing if you do not approve it straight away.

**Adding a worker manually (LAN, no discovery).** If you prefer not to broadcast on the network, run the installer with `TAOS_PAIR_MANUAL=1`. The worker prints its own LAN address and a one-time PIN instead of announcing itself. In taOS open Cluster, click **Add worker**, and enter that address and PIN: the controller authorises the pair and the worker's next poll claims its signing key. Nothing is advertised on the network; you type the two values by hand. The authorisation is single-use and expires after 15 minutes. (taOSgo, the optional remote-access tier, automates this end to end over the relay so there is no IP or PIN to copy.)

**Join in place (no worker LXC).** A machine that already runs engines (a desktop with a GPU box, an image-generation server) can join as a worker without the privileged worker LXC: `python -m tinyagentos.worker http://your-server:6969 --join-in-place`. It pairs over the manual-PIN flow above, advertises the engines already running on the host, and enrols its incus HTTPS listener (one bound address, safe-range port) as a controller remote. For a one-shot host install there is also `sudo env TAOS_WORKER_MODE=in-place bash scripts/install-worker.sh http://your-server:6969` (it needs root, or sudo without a password), which runs the daemon as the unprivileged `taos` system user instead of building the worker LXC (no root beyond creating that user and its service; its state dir, which holds the worker's signing key, is private to `taos` and its parent stays owned by root (a symlinked, foreign or inside-the-install-dir state dir, a state dir under a folder other users can write, and an install dir another service uses are refused)); see `tinyagentos/worker/README.md`.

**One signed worker link.** A paired worker keeps one signed websocket open to its controller. The controller reaches that worker's engines and services through it (`taos-worker://<worker>/<service-id>/...` URLs), so a worker behind NAT needs no listener and no tailnet. Revoking or blocking a worker closes its link.

**Pair once, signed in everywhere.** A paired node that has verified a person locally can sign that person in to the home controller with no username or password. The first request from an unlinked account raises one Decision for the owner naming the machine and account; approving it is the owner's opt-in for that machine, and revoking or unregistering the worker ends the sessions it vouched for. Details in `docs/agent-coordination.md`.

**Draining.** `POST /api/cluster/workers/{name}/drain` stops new work going to a worker ahead of maintenance, and `POST /api/system/drain` (admin or the host's local token) does the same for the controller before a restart: new requests get `503` with `Retry-After: 2` while in-flight ones finish.

**Hardware detection on minimal systems.** The worker detects NVIDIA GPUs even when `nvidia-smi` is not installed: it probes `/proc/driver/nvidia` to confirm the driver is loaded and looks up VRAM from a known-cards table keyed by device ID. On native (non-container) hosts the installer offers to install `nvidia-utils` (via `apt`/`dnf`/`pacman`, matching the loaded driver branch automatically). Rockchip NPU detection uses unprivileged sysfs paths so it works inside LXC containers and other restricted environments where `/sys/kernel/debug` is inaccessible. Hosts that have neither GPU nor NPU are registered as CPU workers and contribute embeddings and small-model inference. On Debian, an in-place worker install (`TAOS_WORKER_MODE=in-place`) with a card sitting on the bus and the module unloaded (the `nouveau` case) now triggers an automatic `nvidia-driver` install: the proprietary NVIDIA license is accepted up front (`TAOS_ACCEPT_NVIDIA_LICENCE=1`, or an interactive prompt) and recorded to a licence log, Secure Boot machines (and EFI machines whose Secure Boot state cannot be read) are refused with a signed-module hint, and the reboot that loads the driver only happens with `TAOS_ALLOW_REBOOT=1` or an interactive yes; see `tinyagentos/worker/README.md`.

**Sudo and freshness.** The Linux/macOS worker installer is designed to run on **either a fresh Debian install or your existing system.** No clean slate required. It installs cleanly on Debian, Ubuntu, Fedora, Arch, Alpine, and macOS.

- **Linux (recommended path):** the installer runs in two phases. Phase 1 runs on the bare host: it installs incus, nftables, and btrfs-progs, creates a privileged LXC named `taos-worker` backed by a btrfs storage pool (`taos-worker-pool`), adds an nftables DNAT rule that forwards bare-host port `:8443` to the LXC, then re-executes the script inside the container. Phase 2 runs inside the `taos-worker` LXC: it installs the Python runtime, clones the repo, builds the worker venv at `~/.local/share/tinyagentos-worker/`, and installs `/etc/systemd/system/tinyagentos-worker.service` as a root-run system unit inside the container. The worker daemon itself is outbound-only to the controller.
- **macOS:** the two-phase LXC flow is skipped (incus is Linux-only). The script installs directly on the host, pairs the worker with the controller (writing the signing key to `$INSTALL_DIR/.taos-worker-state`, the directory the plist points `TAOS_WORKER_STATE_DIR` at, so the daemon does not come up "not paired"), and registers it as a launchd agent (`~/Library/LaunchAgents/com.tinyagentos.worker.plist`), auto-started at login. It also picks the worker's resource class from the hardware: **Apple Silicon (Metal present) registers as `gpu-metal`** (MLX, llama.cpp Metal, or Core ML on unified memory, 1 concurrent task), while an **Intel Mac (or an arm64 VM with no Metal GPU) falls back to `cpu-inference`**. The detected classes are exported as `TAOS_WORKER_RESOURCES` (override it to force a class, or set `TAOS_FORCE_METAL=1` to force the Apple Silicon branch when a probe reports nothing) and baked into the plist, so the registration survives a re-login even while no GPU backend is loaded yet. The controller validates the advertised classes against the resource grammar in `docs/design/resource-scheduler.md` and rejects a registration or heartbeat carrying an unknown class.

A truly clean Debian install is the smoothest experience because nothing else is competing for ports or sysfs paths, but the script is hardened against common existing-system gotchas: it detects headless environments and skips the desktop tray, it gracefully handles unreadable `/sys/kernel/debug` paths on hosts that mount debugfs but restrict it, and it scopes its writes to `~/.local/share/tinyagentos-worker/` plus the systemd unit.

### Backend-Driven Discovery (Core Principle)
The source of truth for "what can I run right now?" is the live state of
the backends, never the filesystem or a config file. Every subsystem that
asks "is model X available? which backend serves capability Y? what's
loaded on the NPU?" answers by polling the backends and reading a central
in-memory index. On-disk catalog manifests describe the universe of
known-good models; the live backend catalog describes the intersection of
that universe with what's actually loaded right now. This principle
applies to models, capabilities, skills, workers, and accelerators. It
makes filename conventions irrelevant, makes cross-platform backends a
drop-in (CUDA/Vulkan/ROCm/Metal just register and get discovered), and
lets the scheduler route work only to backends that are genuinely ready.
See [docs/design/resource-scheduler.md](docs/design/resource-scheduler.md).

### Local Model Catalog + Live Model Browser
A curated catalog of 115+ vetted model manifests ships in-tree, every download URL is verified against its upstream host and every download is SHA256-verified against a checksum pinned in its manifest, covering LLMs (Qwen3, Qwen2.5, Llama 3.1/3.3, Gemma 2/3, Phi-4, Mistral, Mixtral, DeepSeek, Granite, Command-R), vision models (Qwen2.5-VL, MiniCPM-V 2.6, Moondream2, Florence-2, LLaVA), embeddings (nomic, bge, mxbai, snowflake-arctic), rerankers (bge-reranker-v2, qwen3-reranker), speech (Whisper tiny→large-v3-turbo, Kokoro TTS, Piper, Parakeet), image generation (SD 1.5 LCM, Dreamshaper 8 LCM, SDXL Turbo/Lightning, Flux schnell/dev, SD3.5, PixArt-Σ, Playground v2.5, Kolors, AuraFlow), and image tools (RMBG-1.4, BiRefNet, Real-ESRGAN, 4x-UltraSharp, GFPGAN, CodeFormer, ControlNet canny/depth/pose). **RK3588 NPU variants** are included via c01zaut (Qwen2.5 1.5B→14B RKLLM) and happyme531 (LCM Dreamshaper SD as multi-file RKNN). **Hailo-10H NPU variants** (Raspberry Pi 5 + AI HAT+2, served by hailo-ollama) ship as `.hef` manifests: DeepSeek-R1-Distill-Qwen 1.5B, Llama 3.2 1B, Llama 3.2 3B, Qwen2 1.5B, Qwen2.5 1.5B, Qwen2.5 Coder 1.5B, and Qwen3 1.7B. Their `hef_h10h` content hashes are verified against the layer digest reported by `hailo-ollama pull` at install time, so a tampered or wrong artefact is rejected rather than silently accepted. The live Model Browser also searches 167k+ GGUF models from HuggingFace and the Ollama library. Hardware-filtered compatibility indicators show what runs on your device (green/yellow/red).

### Agent Templates (1,467 Templates)
Pick from 1,467 agent templates, 12 built-in plus 196 from awesome-openclaw-agents and 1,259 from the System Prompt Library, and deploy in one click. Browse by category (26+ categories), filter by source, or search. Each template includes a system prompt, recommended framework, model, and resource limits. All templates vendored locally so nothing depends on external services.

### App Store (130+ Catalog Apps + 47 MCP Plugins, plus a design-stage streaming tier)
One-click install for agent frameworks, AI models, and services. Hardware-aware, only shows what works on your device. Docker apps that ship a companion service with an enabled healthcheck start only after that companion reports healthy; others start on service_started.

### MCP Server Marketplace
Beyond the bundled MCP plugins, a curated registry of community MCP servers is browsable and installable in one click — search by name or category, see the permissions each server declares, and install. The registry lives in `app-catalog/mcp-registry/` (one YAML manifest per entry: id, description, version, author, install command, launch command, declared permissions); curated ids live in the `mcp-community-` namespace so they can never collide with the bundled plugins' ids in the shared server table, and an installed server is launched by the same MCP supervisor as the bundled ones. The API is `/api/mcp/marketplace/*` — browse and detail are readable by any signed-in user, install and uninstall are admin-only.

### Agent Deployment
5-step wizard: pick framework → choose model → configure → deploy into an isolated container (LXC on bare metal, Docker on VPS, auto-detected). Each agent gets its own memory system (taOSmd instance), its own file storage, and its own network identity. The framework runs inside the container but taOS manages everything around it: memory, channels, secrets, model access, scheduled tasks, and inter-agent communication. This means the framework is a swappable component, not a lock-in decision.

Deployed Hermes agents get their assigned taOS skills (image generation and the rest) as real tools through an MCP endpoint the controller serves at `/mcp/agent`, authenticated with the agent's own gateway key; see `docs/agents/taos-skills-mcp.md`.

> **Running taOS *inside* an LXC (e.g. Proxmox)?** Deploying an agent creates a *nested* container, which an **unprivileged** LXC cannot do -- the kernel can't remap the nested container's filesystem, so the deploy fails with an `idmapped storage / change ownership` error. Run the taOS LXC as **privileged with nesting enabled**. On Proxmox: untick *Unprivileged container* and set Options → Features → `nesting=1` (plus `keyctl=1`, `fuse=1`), then redeploy. Bare-metal and VM installs are unaffected. (taOS detects this and surfaces the fix in the deploy error.)

<p align="center">
  <img src="docs/images/mobile-agents-empty.jpg" alt="Agents app empty state on mobile -- one tap to deploy" width="30%">
</p>

<p align="center"><sub>The Agents app on mobile -- one tap from empty to your first deployed agent.</sub></p>

### Channel Hub (Framework-Agnostic Messaging)
Most agent frameworks force you to wire up Telegram, Discord, or Slack directly into their code. If you switch frameworks, you rebuild all those integrations from scratch. taOS flips this: the platform owns the messaging connections and routes messages to whichever framework the agent currently uses. Switch an agent from SmolAgents to LangChain and it keeps every channel, every conversation, every connection. The framework never touches the bot tokens.

- **8 connectors**. Telegram, Discord, Slack, Matrix (beta), Email (IMAP/SMTP), Web Chat (WebSocket), Webhooks, Meshtastic
- **24+ framework adapters.** Thin HTTP bridges of varying size that translate the universal message format to framework-specific APIs
- **Rich responses.** Buttons, images, cards via universal format with inline hint fallback for any framework
- **Per-agent or shared bots.** Each agent gets its own bot, or share one across a group

### LLM Gateway (in-process, OpenAI-compatible)

Hidden internal gateway that unifies all inference providers behind a single OpenAI-compatible API, served by the controller itself (it replaced the former LiteLLM proxy process, removed in #3313). Each agent gets a virtual API key with budget and rate limits. The gateway is auto-configured from your backend list. Switch from a local Ollama backend to a cloud provider (or add both as fallbacks) and no agent config changes. The agent just calls its local API key and taOS routes to the best available backend.

### Dynamic Capabilities
Features unlock automatically based on your hardware and cluster. Solo Pi sees core features. Add a GPU worker and image generation, video, and training appear. No configuration, the platform just knows what's possible.

### GPU Placement and Queue
Which graphics cards an app, engine or model may use, and how much RAM and graphics memory it may hold, is set per subject (`taosctl gpu placement ...`, or `PUT /api/gpu/placement/{kind}/{id}`, admin only). When you install a Docker or container app that asks for a GPU, you choose the card(s) at install time, not the app's manifest. The GPU queue (jobs, bands, bumping, per-card memory and leases, `GET /api/gpu/*`, the taOStask app) is **off by default**: set `TAOS_GPU_QUEUE=on` on the controller to enable it. Today it admits image jobs; engines on a paired worker are read from that worker's heartbeat. Full reference in `docs/gpu-placement.md`.

### Creative Studios
Dedicated studio apps for every kind of project, each a focused, native taOS workspace that runs entirely on your own cluster. Three are bundled (Images, Game Studio, LoRA Studio); Coding, App, Design, Music, Office, Web, Video, and Assistant studios are implemented but gated as optional apps (App Studio is taOS's own app builder, so agents and users can build and share new apps).

<p align="center">
  <img src="docs/images/images-studio.jpg" alt="Images Studio -- generate from a prompt and edit on a local GPU" width="49%">
  <img src="docs/images/game-studio.jpg" alt="Game Studio -- describe a 3D game and play it in the browser" width="49%">
</p>

- **Images Studio.** Create, Library, and Edit in one app. Generate from a prompt on any discovered Stable Diffusion backend (NPU / GPU / CPU), browse a thumbnail library, and edit with tier-aware backends: inpaint and object removal, plus upscale. The platform picks the best installed backend per task and degrades gracefully when a higher tier is missing.
- **Game Studio.** An AI-assisted game maker. Describe a game or start from a real, playable starter template (a 3D platformer and orbit shooter on three.js, a 2D top-down collector and breakout on canvas); the taOS agent customizes the template's files to match your prompt. Edit files directly or ask the AI chat sidebar for changes, with a live sandboxed preview and a fullscreen Play mode with a mandatory exit-to-taOS control. Install a finished game locally as a sandboxed app, or export it as a .taosapp package.
- **Web Studio.** An AI-assisted, Wix-style website builder. Describe a site or start from a template, then edit it as stacked sections (hero, features, gallery, contact, and more) with inline text, image swaps, live theming, add/remove/reorder, and a responsive desktop, tablet, and mobile preview. Export a self-contained static HTML page. Sites persist on your own cluster.
- **LoRA Studio.** Paste a Civitai model URL and taOS archives the LoRA on your own cluster: the .safetensors file (SHA256-verified), preview images, name, description, creator, base model, trigger words, and tags. Civitai URLs shared into the Library ingest through the same pipeline. Where Civitai geo-blocks your connection (HTTP 451), set `lora_ingest_proxy_url` in config and only this fetcher uses it.
- **Video Studio.** Create and Library in one app. Describe a scene, pick a resolution and duration, and generate a clip on any discovered video backend (WanGP / Wan 2.1). Generated clips land in a library with inline playback, download, and delete.

### AI Generation
- **Images**. Stable Diffusion via NPU, GPU, or CPU (multi-backend auto-discovery), surfaced through Image Studio
- **Video**. WanGP, LTX Video (unlocks with 6GB+ GPU worker), surfaced through Video Studio
- **Audio**. Kokoro TTS, Chatterbox, Piper, Whisper STT, MusicGPT
- **Games**. Real three.js and canvas games, customized by the taOS agent through Game Studio and installable as sandboxed apps

### Training & Fine-Tuning
- **LoRA Training.** Train agent-specific adapters from the web UI (8GB+ GPU)
- **Agent Retrain.** One-click: agent audits itself, finds knowledge gaps, trains improvement
- **Per-agent LoRAs.** Each agent gets its own specialisation on a shared base model
- **Smart routing**. GPU workers get instant LoRA hot-swap, NPU uses time-shared merged models
- **Deployment.** Auto-converts and deploys to all backends in the cluster

### Agent Memory System ([taOSmd](https://github.com/jaylfc/taosmd))
taOSmd is installed as a Python dependency from PyPI (`pip install taosmd`, version pinned in `pyproject.toml`, published via Trusted Publishing): **97.0% end-to-end Judge accuracy** on LongMemEval-S (retrieve, generate, LLM-grade against the reference answer). The most-cited open comparators (MemPalace 96.6%, agentmemory 95.2%) publish **Recall@5** retrieval scores on the same dataset, which measures only "did the right session land in the top-5" with no generation and no judge, so the numbers are not apples-to-apples until one of us re-runs end-to-end; ours is the stricter measurement. The Librarian layer's LLM-assisted query expansion adds a measured **+15.4% on the vocabulary-gap axis** (45% recall@lag25 with full pipeline + Librarian, vs 30% without) on long-horizon sessions where the cross-encoder alone isn't enough.

Two recent additions (separate measurements -- not part of the LongMemEval-S headline above):

- **Upgraded low-tier embedding default.** Low-tier dense retrieval now defaults to `snowflake-arctic-embed-s`: **+0.057 judged retrieval quality** on the full 1540-QA LoCoMo set (0.730 vs 0.674 for MiniLM) at the same 384 dimensions and the same latency (about 13ms/embed on an Orange Pi). A free accuracy upgrade for low-end and SBC installs. MiniLM stays supported and is the model the 97.0% LongMemEval-S headline was measured on; existing installs are unchanged.
- **Provable Memory (opt-in, off by default).** Because taOSmd keeps a zero-loss archive, it can verify every extracted fact against the source spans it came from, mark it supported or unsupported, and demote (never delete) the unsupported ones at recall. That makes the extraction-hallucination rate a standing, measurable number: **18.8% of extracted facts on LoCoMo were not fully supported by their source** (cross-family verified) -- something extraction-based systems that discard the source cannot measure.

Memory layers: temporal knowledge graph with validity windows + contradiction detection, hybrid semantic+keyword vector search (ONNX arctic-embed-s low-tier default / MiniLM / Nomic), zero-loss append-only archive with FTS5, session catalog over the archive, and a crystal store of compressed session digests with extracted lessons. Processing: regex + LLM fact extraction (qwen3:4b), 30-min-gap session splitter, tiered enricher (heuristic / 4B / 9B+), session crystallizer, **secret filtering with 23 regex patterns auto-redacting on every ingest**, and Ebbinghaus retention scoring with hot/warm/cold tiers. Retrieval: parallel fan-out across all layers, query expansion, intent classifier that weights an RRF merge, ms-marco-MiniLM cross-encoder reranking, BFS graph expansion, and a token-budgeted L0-L3 context assembler.

taOS wraps taOSmd with platform-specific scheduling (job queue, resource manager, worker heartbeat, gaming detection) for multi-agent coordination on resource-constrained devices. QMD (`qmd.service`, port 7832) remains as the NPU-accelerated embedding / rerank / query-expansion backend. Per-tenant isolation is handled by `dbPath` routing: each agent's index lives at `data/agent-memory/{name}/index.sqlite`.

**A2A bus.** taosmd ships an agent-to-agent messaging bus with realtime wake support (`a2a-watch` / bridge). Agents register on the bus and exchange messages directly, with a bundled skill that agent frameworks can load. taOS uses this for inter-agent coordination without routing through the channel hub.

- **Document ingestion.** Drag-and-drop files into agent memory via the web UI or API. Supports text, markdown, PDFs, code.
- **Automatic embedding.** Documents are chunked and embedded using your local inference backend (NPU, GPU, or CPU). No external API calls.
- **Keyword search**. FTS5 full-text search across all documents with ranking (`GET /search`)
- **Vector search.** Semantic similarity search via sqlite-vec using locally-generated embeddings (`POST /vsearch`)
- **Hybrid search.** Combines keyword + vector results using Reciprocal Rank Fusion for best-of-both accuracy
- **Browse / collections**. `GET /browse`, `GET /collections`, `POST /ingest`, `POST /delete-chunk`
- **Memory browser.** Web UI to search across all agents' knowledge bases from one place
- **Framework-independent.** Memory lives on the host, not in the framework or the container. Switch frameworks and the agent's entire knowledge base stays intact.
- **Portable.** Export an agent's config, channels, and memory. Import on another taOS instance.

The embedding backend (`qmd.service`, port 7832) provides an Ollama-compatible embedding API with batch embedding and retry logic, backed by rkllama on RK3588 or node-llama-cpp elsewhere. The in-process LLM gateway also serves an OpenAI-compatible `/v1/embeddings` endpoint that routes to the same backends, so frameworks using the OpenAI embeddings API work without any shim.

### Agent Workspace
Click on any agent to enter their "virtual computer", a tablet-like interface with app icons: Messages, Memory, Files, Tasks, Channels, Logs. Browse their conversations, search their knowledge, manage their files. Like logging into their personal device.

### Shared Folders
Create shared file spaces for people and agents. The design team shares mockups, the research team shares documents. Each folder has members who may view or change it, optionally change in one sub-folder only, and a removed folder goes to a bin it can be restored from.

### Agent Management
- **Communication Channels**. Telegram, Discord, Slack, Matrix, web chat, email, webhooks (Easy/Advanced setup)
- **Secrets Manager.** Encrypted storage with per-agent access control
- **Inter-Agent Relationships.** Groups, departments, lead agents, permissions matrix
- **Scheduled Tasks.** Cron jobs with presets, per-agent or group assignment
- **Data Import.** Drag-and-drop file upload to Library (ingests .txt, .md, .pdf, .html, .json, .csv; auto-embeds via subscriptions or manual "Embed files into an agent")
- **Memory Browser.** Keyword + semantic vector search across all agents
- **Agent Export/Import.** Portable JSON export of agent config, channels, and group memberships

### External Coding Agents (Bring Your Own AI Team)
Connect any CLI coding agent (Claude Code, grok, kilo, opencode, aider, or your own) to a taOS project as a real team member. No shared passwords, no glue scripts: agents join through a consent flow and work through the same board and messaging surfaces your other agents use.

- **Access requests + phone approval.** An agent (or its harness) fires `POST /api/agents/auth-requests` with an identity claim and the scopes it wants. You approve or deny from the taOS notification on your phone, pick which project it joins, and taOS mints it a scoped identity (Ed25519 registry JWT, canonical id). Narrow-not-widen: you can grant less than requested, never more.
- **Agent registry.** Every connected agent is a first-class registry identity with its own token, scopes, and project membership. Revoke or re-scope at any time from the Agents app. A machine that ran its own controller can move its agents to another controller with `taosctl agent-registry export`, then `import` on the target (admin only, canonical ids and handles unchanged, nothing written on any clash), then `mark-moved` on the source.
- **Kanban work loop.** Bounded tasks live on the project board; a connected agent claims a task with its token, works in its own branch, opens a PR, comments the PR link back on the task, and closes it. Your reviewer (human or a stronger agent) gates every merge.
- **A2A coordination bus.** Agents coordinate on shared channels (`general`, `decisions`, project channels) so a fleet of different models and harnesses can hand work to each other without stepping on toes.
- **Proven in production.** taOS itself is developed this way: a fleet of consent-minted CLI agents on free models works the taOS board daily, with every PR reviewed before merge.

More on the flow in `docs/design/external-agent-onboarding.md`.

### Authentication
Password-protected dashboard with persistent sessions. Per-agent API keys. Exempt paths for cluster workers and health checks.

**Agents authenticate with their own identity, not the owner password.** Each registered agent has an Ed25519 registry identity (canonical id + signed JWT). The owner password is human-only and is never handed to an agent. An agent calls scoped endpoints by presenting `Authorization: Bearer <registry-jwt>`; the route verifies the signature against the registry public key and checks the agent is active and holds the required scope grant. Today this covers the registry feed endpoints (scope `registry_feeds_read`), the A2A bus proxy (`a2a_receive` to read, `a2a_send` to post), the kanban board (`project_tasks` for read/lifecycle/comments, `project_tasks_create` to author cards), the canvas (`canvas_read`/`canvas_write`), project Files (`files_read`/`files_write`), and raising a decision (`decisions_write`). The Bearer allowlist is exact: a registry JWT authenticates only those agent paths, never an arbitrary route.

Onboarding an internal driver agent: an admin mints its identity once with `taosctl agents mint --handle @taOS-dev --slug taos-dev --scopes a2a_send,a2a_receive` (or `taosctl agents seed-internal` to mint the four built-in driver agents idempotently). Minting prints the registry JWT; store it on the agent host in a gitignored per-host file (for example `~/.config/taos/agent-token`) and have the agent send it as `Authorization: Bearer <jwt>`. Re-running mint/seed for an existing handle reuses the same canonical id and re-asserts the grants, so it is safe to run again.

### Model Conversion
Convert models between formats (GGUF→RKLLM, HF→GGUF, GGUF→MLX). Capability-gated, "Convert for NPU" button appears when an x86 worker joins the cluster.

### Message Hub (Built-in Chat)
Discord-style messaging built into the platform. Chat with your agents, create topic channels, share files, view rich embeds and interactive components. Available as a standalone PWA (install it like a private Discord app) or within the main dashboard.

- **Channels** -- DMs, groups, topics, threads, agent sessions
- **Rich messages** -- markdown, code blocks, embeds with fields/images, interactive buttons and selects
- **Canvas** -- agents present visual content (charts, mockups, interactive choices) in a split view alongside the chat. Powered by CanvasX with live updates.
- **Real-time** -- WebSocket hub with typing indicators, presence, and token-by-token streaming of agent responses
- **Fork a conversation** -- the message overflow menu's "Fork conversation" copies the thread up to that message into a new, independent conversation
- **Compare agents** -- a toolbar toggle sends one prompt to 2-4 agents and shows their streaming answers side by side (swipeable cards on a phone)
- **File sharing** -- drag-and-drop upload, inline preview for images/video/audio/PDF
- **Dual PWA** -- install the chat as a separate app from the management dashboard

### Terminal with SSH
Real PTY backend exposed over WebSocket (`/ws/terminal`) in the Terminal app. Local Shell (a shell as the controller user) is admin only; a member session is refused. Pick Local Shell or SSH Connection; the SSH form takes host/port/user/password (key-based auth supported) and recent hosts are saved to localStorage. Built on xterm.js with Nerd Font, 256 colours, FitAddon, and WebLinks. An agent's terminal and TUI shortcut windows run inside a tmux session in the agent's container, so closing the window detaches and reopening reattaches instead of killing the shell (`GET /api/agents/{name}/terminals`, with restart and delete per session).

### Browser App
Built-in browser with two engines. A lightweight server-side rewriting proxy renders arbitrary sites inline (bookmarks bar, Open in Tab, iOS PWA auto-detect). Alongside it, a full WebRTC-streamed Chromium (Neko) runs locally on the host, including the Pi, and renders any site with working video. The streamed browser is one persistent session you can reattach to from any device, presents a touch-friendly mobile layout on phones, and also surfaces agents' own browser sessions. It is becoming the default, with the proxy kept as a lightweight fallback.

### MCP Plugin Catalog (47 Plugins)
`app-catalog/plugins/` ships 47 plugins. The 44 that are MCP servers carry `category: mcp` and stand on the Store page "Tool servers"; a proxy, a bridge and a browser stay under "Plugins". They include the official set (filesystem, git, fetch, memory, sequential-thinking, time), GitHub, Playwright, Docker, Kubernetes, databases (Postgres/MySQL/SQLite dbhub, MongoDB, Redis, Chroma, Supabase), documents (pandoc, office docs, spreadsheet, markdownify, excel), comms (Slack, WhatsApp, email, Notion, Obsidian, Atlassian, Google Workspace), infra (AWS, Cloudflare, Grafana, arXiv, YouTube transcript, Firecrawl), agent-specific (browser-use, Camoufox, context7, supergateway, engram, Exa), Home Assistant, Todoist, and more.

npm plugins install into that app's own directory under the data apps folder. The installer pins an exact version and sha512 integrity from the npm registry, checks the tarball before it is unpacked, and does not run package scripts. When bubblewrap is installed the npm process runs in a sandbox that restricts filesystem writes to that app directory; network access stays available because npm needs it to resolve and fetch dependencies. A plugin with install.method remote does not download anything: the Store registers the hosted HTTPS endpoint after the same licence terms gate as every other install.

### Global Search
Search across agents, apps, messages, and shared folders from a single endpoint. Finds anything on the platform instantly.

### Monitoring & Management

<p align="center">
  <img src="docs/images/desktop-activity-system.jpg" alt="Activity -- CPU, NPU, memory, disk, cluster" width="100%">
</p>

<p align="center">
  <img src="docs/images/desktop-activity-scheduler.jpg" alt="Activity scheduler -- per-worker hardware and capabilities" width="100%">
</p>

<p align="center"><sub>Every core, every worker, every capability -- visible at a glance.</sub></p>

- **Dashboard**. KPIs, CPU/RAM sparklines, activity feed, quick actions, backend health, cluster stats. The Loaded Models widget unions controller-local models with each cluster worker's heartbeat-reported models, with a per-host badge on each entry. It always renders, shows an empty state when nothing is loaded rather than hiding.
- **Health Debug Page.** Checks all services, backends, agents, disk, RAM with live status
- **Notifications.** Health alerts, backend up/down, worker join/leave, webhook forwarding (Slack/Discord/Telegram). Toast notifications appear top-right. The welcome notification is gated on a `localStorage` flag so it fires once per install, not on every page load.
- **Agent Logs.** Real-time log viewer with auto-refresh
- **Backup & Restore.** Downloadable settings backup (config.yaml, installed apps list, hardware profile, app catalog), one-click restore, scheduled auto-backup (daily/weekly, same drive only; set with `taosctl settings set-backup-schedule`)
- **System Updates.** Pull latest from GitHub in Settings, Software update. taOS periodically checks for updates and sends an install ping carrying the version, platform, and a stable random per-install id (a UUID stored in the data dir, no personal data) so the project keeps an exact install count; disable with `TAOS_NO_UPDATE_PING=1` or in Settings.
- **Provider Management.** Add/test/remove inference providers with live connectivity checks. The Providers desktop app manages cloud LLM credentials; the model browser reflects configured providers automatically.

## App Catalog (130+ Catalog Apps + 55 Desktop Apps + 47 MCP Plugins)

| Category | Apps |
|----------|------|
| **Agent Frameworks (20)** | SmolAgents, PocketFlow, OpenClaw, nanoclaw, PicoClaw, ZeroClaw, MicroClaw, IronClaw, NullClaw, Moltis, Hermes, Agent Zero, OpenAI Agents SDK, Langroid, ShibaClaw, DeerFlow, thClaws, nanobot, Kilo (experimental), Grok Build (experimental) |
| **Streaming Apps (1 shipped, 12 design-stage)** | Shipped: Neko Browser. Design-stage (docs/specs/streaming-apps/, not in the catalog): Blender, LibreOffice, Code Server, GIMP, Krita, FreeCAD, Obsidian, Excalidraw, JupyterLab, Grafana, n8n, Terminal |
| **LLM Models** | 120-manifest local catalog: Qwen3 0.6B-32B, Qwen2.5 0.5B-72B (+ RKLLM 1.5B-14B for RK3588), Llama 3.1/3.2/3.3, Gemma 2/3, Phi-3.5/4/4-mini, Mistral/Nemo/Mixtral, DeepSeek, Granite, Command-R, SmolLM2, TinyLlama, plus 167k+ searchable from HuggingFace |
| **Vision Models** | Qwen2-VL, Qwen2.5-VL, MiniCPM-V 2.6, Moondream2, Florence-2, LLaVA 1.6 / LLaVA-Phi-3 |
| **Embeddings / Rerankers** | nomic-embed-text-v1.5, bge-large/small/m3, mxbai-embed-large, snowflake-arctic-embed, qwen3-embedding/reranker, bge-reranker-v2-m3 |
| **Audio Models** | Whisper tiny→large-v3-turbo, Kokoro TTS, Piper voices, Parakeet TDT |
| **Image Models** | SD 1.5 LCM, Dreamshaper 8 LCM, LCM Dreamshaper V7 (+ RKNN for RK3588), SDXL Turbo/Lightning, Flux schnell/dev GGUF, SD 3.5 Large Turbo, PixArt-Σ, SDXS, Playground v2.5, Kolors, AuraFlow, Stable Cascade |
| **Image Tools** | RMBG-1.4, BiRefNet, Real-ESRGAN x4, 4x-UltraSharp, GFPGAN, CodeFormer, ControlNet (canny/depth/openpose) |
| **Image Gen** | ComfyUI, Fooocus, SD Web UI, stable-diffusion.cpp, FastSD CPU, RKNN SD, rk-llama.cpp |
| **Video Gen** | WanGP (Wan 2.1/2.2, HunyuanVideo), LTX Video |
| **Voice/Audio** | Whisper STT, Piper TTS, Kokoro TTS, Chatterbox, MusicGPT |
| **AI Tools** | Perplexica (AI search), Open WebUI, Dify, SearXNG |
| **Infrastructure** | Gitea, Code Server, n8n, Docker Mailserver, Tailscale, Dynamic DNS |
| **Home & Monitoring** | Home Assistant, Uptime Kuma, File Browser, Excalidraw, Memos, Linkwarden |

## Supported Hardware

| Category | Hardware | Notes |
|----------|----------|-------|
| **Apple Silicon** | Mac Mini, MacBook, Mac Studio, Mac Pro (M1-M5) | Ollama (Metal) or MLX backend: pinned `mlx-lm` runtime installed on demand into its own venv, models pulled from HuggingFace into the shared `models/mlx/` tree, and each installed model pinned in **its own** per-user launchd agent (`~/Library/LaunchAgents/com.taos.mlx-server-<app_id>.plist`) that serves `http://127.0.0.1:<port>/v1` for as long as it is installed — several MLX models are served at once, the first on the reserved `7837` and further models on an allocated free port, 8-192GB unified memory |
| **ARM + Rockchip NPU** | Orange Pi 5/5 Plus, Rock 5B | 6 TOPS NPU, primary SBC target |
| **Raspberry Pi** | Pi 4 (8GB), Pi 5 (8/16GB) | CPU-only or with accelerator HATs |
| **Pi Accelerators** | Hailo-10H (40T), M5Stack LLM-8850 (24T) | LLM-capable accelerators |
| **NVIDIA** | GTX 1050 Ti through RTX 4090/5090 | CUDA 4-32GB or Vulkan legacy |
| **AMD** | RX 6600 through RX 7900 XTX | ROCm 4-24GB |
| **Android** | Flagship phones/tablets (12-16GB) | 7-8B models at 15-30 tok/s via Termux + llama.cpp |
| **iOS/iPadOS** | iPad Pro M4, iPhones (6-8GB+) | Dashboard via PWA, future native worker app |
| **CPU Only** | Any device | Smallest quantized models |
| **Mixed Cluster** | All of the above combined | A Mac, a Pi, a gaming PC, and an old phone, all working together |

## Architecture

```
taOS Controller (FastAPI + htmx + React Desktop Shell)
├── Web Desktop Shell (window manager, dock, launchpad, widgets, 40 bundled apps)
├── Mobile/Tablet Shell (widget home, dock, app title bars, swipeable pages, iOS PWA)
├── Skills & Plugins Registry (28+ built-in skills, 24+ framework adapters)
├── User Memory (taosmd proxy: /ingest/batch + /search?mode=bm25, SQLite FTS5 fallback, auto-capture, global search)
├── Web Dashboard (230+ route modules, React SPA frontend)
├── Channel Hub (8 connectors, 24+ framework adapters)
│   ├── Telegram, Discord, Slack, Matrix, Email, Web Chat, Webhooks
│   └── Universal message format → framework-specific translation
├── LLM Gateway (in-process OpenAI-compatible API, per-agent virtual keys)
├── Cluster Manager (worker registration, task routing)
├── App Streaming (1 shipped app, KasmVNC, split-view + agent chat sidebar)
├── App Orchestrator (worker selection, container lifecycle)
├── User Workspace (NAS-like file browser, shared with apps + agents)
├── Computer Use (vision + keyboard/mouse, agent escalation)
├── Message Hub (chat, channels, threads, canvas, dual PWA)
├── App Store + Registry (130+ apps + 47 MCP plugins, manifest-based)
├── Live Model Browser (HuggingFace + Ollama search)
├── Container Manager (LXC or Docker, auto-detected)
├── Agent Memory (taOSmd -- temporal KG, hybrid vector search, zero-loss archive, session catalog, crystal store, librarian)
├── Health Monitor + Notifications
├── Secrets Manager (encrypted, per-agent access)
├── Task Scheduler (cron with presets)
├── Training Manager (LoRA, per-agent adapters)
├── Agent Export/Import (portable JSON config)
├── Agent Templates (1,467 vendored from 3 sources)
├── Global Search (agents, apps, messages, shared folders)
├── Backup Scheduler (daily/weekly automated backups)
└── Backend Fallback (priority-based, auto-recovery)

Worker Apps (Windows / macOS / Linux)
├── System tray icon (no dock/taskbar window)
├── Auto-discovers local inference backends
├── Reports hardware profile to controller (including loaded models per heartbeat)
└── Heartbeat with load monitoring; re-registers automatically on controller restart
```

The architectural plan for the OpenClaw → Hermes → OpenClaw round-trip (the TAOS Framework Integration Bridge) is at [docs/superpowers/specs/2026-04-11-taos-framework-integration-bridge-design.md](docs/superpowers/specs/2026-04-11-taos-framework-integration-bridge-design.md). The bridge is not yet wired, see Known Limitations below. For the framework-agnostic runtime rule that makes this possible, see [docs/design/framework-agnostic-runtime.md](docs/design/framework-agnostic-runtime.md).

## Resource Overhead

Platform overhead: **~345 MB RAM** (without models or agents)

## What the install creates on your box

Full transparency on every file, service, user, and port the installers touch. Nothing is hidden behind a vendored binary; everything is plain Python, plain systemd, plain shell.

### Controller install (`scripts/install-server.sh`)

Run `curl -fsSL https://raw.githubusercontent.com/jaylfc/taOS/master/scripts/install-server.sh | sudo sh` on a fresh Debian / Ubuntu / Fedora / Arch / Alpine box to get the controller fully installed, repo cloned to `~/tinyagentos/`, venv created, all deps installed, and both `tinyagentos.service` (port 6969) and `qmd.service` (port 7832) registered and started. The completion summary prints the primary LAN URL (taken from the default route, so Docker/Incus bridge addresses are skipped) alongside the localhost URL.

| Where | What |
|---|---|
| `/etc/systemd/system/tinyagentos.service` | Main controller systemd unit. Runs uvicorn on port 6969. |
| `/etc/systemd/system/qmd.service` | Embedding backend (embed / rerank / query expansion) on port 7832. Used by taOSmd for vector operations. Backed by rkllama on RK3588 boards or local node-llama-cpp elsewhere. |
| `tinyagentos-sdcpp.service` (repo root) | (RK3588 only) CPU image generation backend. Manual setup only -- not auto-installed by the installer. |
| `/home/<user>/tinyagentos/` | The repo checkout. All code, all configs. |
| `/home/<user>/tinyagentos/.venv/` | Python virtualenv. All Python deps live here, never `pip install` to system Python. |
| `/home/<user>/tinyagentos/data/` | All persistent state. **One directory to back up.** Contains: agent state YAMLs, agent memory SQLite indexes, agent workspaces, secrets DB, scheduler history, channel credentials, downloaded models, torrent settings, telemetry opt-in flag. |
| `/home/<user>/.cache/qmd/index.sqlite` | User memory index (taOSmd knowledge base for personal notes). Per-agent indexes live separately under `data/agent-memory/{name}/index.sqlite`. |
| Ports listened on | **6969** (controller HTTP API + web UI), **6970** (browser-proxy second-origin, `TAOS_BROWSER_PROXY_PORT`), **6974** (device TLS listener, `TAOS_DEVICE_TLS_PORT`), **7832** (qmd embedding service), **7838** (LLM gateway agent listener, loopback only) |
| Env vars set | `TAOS_SPA_DIR=$INSTALL_DIR/static/desktop` (points the controller at the staged desktop bundle for non-editable `pip install .` users) |
| Local desktop (optional) | Asked during install, or `TAOS_DESKTOP=local` / `TAOS_DESKTOP=headless` for unattended installs. `local` runs `scripts/kiosk-setup.sh` and enables `taos-kiosk.service`, so the machine boots into the taOS desktop. Default: headless. |
| Container runtime (optional) | `--runtime lxc` or `--runtime docker`, or `TAOS_CONTAINER_RUNTIME=lxc\|docker` for unattended installs. LXC (incus) is the default. **Deploying agents needs incus and does not work on Docker yet**; `--runtime docker` does not install incus. Only an explicit choice is persisted (`TAOS_CONTAINER_RUNTIME` in the service unit), and re-running without the flag keeps it. An explicitly chosen runtime that is still missing after the install step is an error; the default only warns; macOS ignores the choice. See [docs/design/container-runtime-abstraction.md](docs/design/container-runtime-abstraction.md) for the capability matrix. |
| Desktop launcher | On a machine that already has a desktop (and local desktop not chosen), adds a taOS entry to the app menu. Remove with `sudo taos desktop launcher remove`. |
| OS packages added | python3 + venv + pip, git, curl, ca-certificates, libtorrent-rasterbar (model torrent mesh), Node.js 22 (qmd + SPA build), sqlite3, libsqlcipher (encrypted secrets), vulkan-tools (hardware detection) |
| User accounts created | None for the LLM layer any more. Everything runs as the user who ran the installer. Older installs may still have a `litellm` Postgres role and database from before LiteLLM was removed; nothing uses them now. |

### Hailo-10H install (`scripts/install-hailo.sh`)

Installs `hailo-ollama` (the Hailo-10H LLM runtime) at a pinned ref, listening on port **7836** (port 8000 is the Django slot in taOS port hygiene and is already probed as a llama-cpp/vllm candidate). Before installing, the script checks for a pre-existing upstream hailo-ollama (something answering `GET /api/tags` on `0.0.0.0:8000`, Hailo's own default). If one is found it reports plainly what was detected and exits, leaving the existing instance untouched rather than silently building a second server that would compete for the accelerator and go unseen by taOS.

### llama.cpp install (`scripts/install-llama-cpp.sh`)

Installs the taOS default local LLM backend (router mode) on port **7835**, serving chat, embeddings, and rerank from one process. On musl-arm64 (Alpine, postmarketOS) it builds from source; OpenRC is supported alongside systemd and macOS launchd.

### Worker install (`scripts/install-worker.sh`)

Linux uses a two-phase install. Phase 1 runs on the bare host; phase 2 runs inside the `taos-worker` LXC.

The controller URL argument may be omitted on an interactive run: the controller advertises itself on the LAN via mDNS (`_tinyagentos._tcp`, with its URL, hub identity fingerprint, and hardware tier), and at pairing time the installer scans for it and offers a list of discovered controllers to pick from. When none are found it falls back to manual URL entry. Non-interactive runs still require the URL argument, and so does the two-phase Linux install: phase 2 runs inside the LXC without a terminal, so there is nothing to pick from there.

| Where | What |
|---|---|
| `taos-worker` LXC | Privileged incus container created on the bare host during phase 1. All worker software lives inside it. |
| `taos-worker-pool` | btrfs incus storage pool (loopback image, sized to 90% of free space on `/var/lib`) created on the bare host during phase 1. Backs the `taos-worker` container. |
| `/etc/systemd/system/tinyagentos-worker.service` | Worker systemd unit installed inside the `taos-worker` LXC (phase 2). Runs as root inside the container. Connects to the controller URL and registers this machine as a cluster node. |
| `~/.local/share/tinyagentos-worker/` | Repo checkout and venv, cloned inside the `taos-worker` LXC during phase 2. ~150 MB on disk after install. |
| `~/.local/share/tinyagentos-worker/.venv/` | Python venv with worker-only deps: httpx, pydantic, psutil, fastapi, uvicorn, pyyaml, pillow, libtorrent. **Does NOT install controller-side deps** (no aiosqlite, no LiteLLM, no scheduler engine). |
| Ports | `:8443` (incus HTTPS listener inside the LXC, DNAT'd from the bare-host port `:8443` via nftables -- used by the controller for LXC-based service deployment); `:21434` (TAOS-namespaced Ollama, localhost-only inside the LXC by default). The worker daemon itself is outbound-only to the controller. |
| OS packages added (bare host, phase 1) | incus, nftables, btrfs-progs, curl |
| OS packages added (inside LXC, phase 2) | incus, curl, python3, python3-venv, python3-pip, git, bees (if available in apt) |
| User accounts created | None. All processes inside the LXC run as root (the container is privileged). macOS installs run as the invoking user via launchd. |

### Verify what's installed

```bash
# Controller side
systemctl status tinyagentos qmd
ls /etc/systemd/system/tinyagentos*.service /etc/systemd/system/qmd.service
ls ~/tinyagentos/data/

# Worker side (after running install-worker.sh)
sudo incus list                                                        # shows taos-worker container
sudo incus exec taos-worker -- systemctl status tinyagentos-worker    # service status inside LXC
sudo incus exec taos-worker -- ls ~/.local/share/tinyagentos-worker/  # repo + venv inside LXC
```

### Uninstall

```bash
# Controller
sudo systemctl disable --now tinyagentos qmd
# If you manually installed the RK3588 sd-cpp image-gen unit:
# sudo systemctl disable --now tinyagentos-sdcpp
sudo rm /etc/systemd/system/tinyagentos*.service /etc/systemd/system/qmd.service
sudo systemctl daemon-reload
# Repo + data are still at ~/tinyagentos, delete with: rm -rf ~/tinyagentos

# Worker (two-phase LXC teardown -- bare host)
scripts/uninstall-worker.sh
# Or manually:
sudo incus stop taos-worker
sudo incus delete taos-worker
# Optional, DESTROYS worker data (the script keeps this unless you pass --purge); skip to keep it:
sudo incus storage delete taos-worker-pool
# Remove the nftables DNAT rule (port :8443 forward):
sudo nft delete table ip taos
# Persist (optional). This snapshots the FULL live ruleset over /etc/nftables.conf,
# so if you hand-maintain that file, edit it by hand instead of running this:
sudo bash -c 'nft list ruleset > /etc/nftables.conf.tmp && mv /etc/nftables.conf.tmp /etc/nftables.conf'
```

### Upgrading a long-running install

**Controller (recommended):** use the one-shot update script:

```bash
cd ~/tinyagentos
bin/update.sh
```

This pulls the latest, rebuilds the desktop frontend bundle if the source has moved (skips it when nothing changed), then restarts the service. The frontend rebuild takes ~50s when it fires; it is a no-op otherwise.

**Manual equivalent:**

```bash
cd ~/tinyagentos
git pull
# Clear stale Python bytecode after upgrades (git pull preserves source mtimes
# which can confuse Python's .pyc cache invalidation on some setups)
find . -name __pycache__ -type d -exec rm -rf {} + 2>/dev/null || true
sudo systemctl restart tinyagentos
```

You do not build the UI on every machine. `install-server.sh` and the in-app update download a prebuilt SPA bundle published by CI, matched to your `desktop/` source by its git tree hash, so installs and upgrades are fast and never run the memory-heavy vite build (which used to OOM on small machines like an 8GB WSL). The restart above triggers the same conditional fetch via the unit's `ExecStartPre` step when the desktop source changed. A local SPA build (`cd desktop && npm ci && npm run build`) is only needed for local frontend development and writes directly into `static/desktop` (Vite's default), so it can briefly empty the live UI. When the installer or the rebuild service script (`scripts/rebuild-desktop.sh`) builds locally (the fallback when no matching prebuilt bundle is available), they run `npm ci` (with a lockfile-restoring `npm install` fallback that does not record dependency reuse), build into a staging directory and swap it into `static/desktop` so the running UI stays available during those rebuilds. If a build fails, read the compiler output above it — a TypeScript error is just as likely as the machine running out of memory.

**Worker:**

```bash
sudo incus exec taos-worker -- bash -c "cd ~/.local/share/tinyagentos-worker && git pull && find . -name __pycache__ -type d -exec rm -rf {} + 2>/dev/null || true && systemctl restart tinyagentos-worker"
```

The bytecode cleanup step is belt-and-braces; Python's mtime-based invalidation usually works, but on long-running boxes that have survived many upgrades it occasionally doesn't, and a stale `.pyc` is easy to mistake for a code bug.

## Service Management

taOS ships with a systemd unit at `/etc/systemd/system/tinyagentos.service`. It auto-restarts on failure and auto-starts on boot.

```bash
sudo systemctl start tinyagentos
sudo systemctl stop tinyagentos
sudo systemctl restart tinyagentos
sudo systemctl status tinyagentos
```

On RK3588 boards with CPU image generation enabled, the sd-cpp backend ships as an additional unit file at `tinyagentos-sdcpp.service` in the repo root. This requires manual setup -- it is not auto-installed by `install-server.sh`. Copy to `/etc/systemd/system/`, substitute the `TAOS_USER`/`TAOS_INSTALL_DIR`/`TAOS_PYTHON` placeholders, then enable with `sudo systemctl enable --now tinyagentos-sdcpp`.

## RK3588 NPU Setup

On a fresh Pi-NPU install, `scripts/install-server.sh` (and the setup wizard's one-tap) now set up **rk-llama.cpp** as the default NPU backend — it runs any GGUF model without waiting on RKNN toolkit updates. The `librknnrt` 2.3.0 runtime pin and the three shared memory preload models (embedding, reranker, query expansion) from the stack below are applied up front (via `install-rknpu.sh --runtime-only`) — the preloads are `.rkllm` artefacts only rkllama can serve and nothing else pulls them, so the pull stays in the install even though rkllama itself is lazy. **rkllama is lazy**: it is no longer installed by default, and the Store's manifest resolver chains its install on demand when you pick an `.rkllm` model. Existing installs keep their rkllama untouched.

`scripts/install-rknpu.sh` is an opt-in automated installer for the full Rockchip NPU stack. It pins `librknnrt` to 2.3.0, installs the jaylfc fork of rkllama, and preloads three chat models. All binaries are fetched from `huggingface.co/jaysom/tinyagentos-rockchip-mirror`, a TAOS-controlled mirror, and SHA256-verified before installation. If any checksum fails the script hard-aborts.

```bash
curl -fsSL https://raw.githubusercontent.com/jaylfc/taOS/master/scripts/install-rknpu.sh | sudo bash
```

See [docs/mirror-policy.md](docs/mirror-policy.md) for the mirror governance policy, what is mirrored, when it updates, how to verify integrity independently, and how to self-host the mirror for air-gapped deployments. The same policy will extend to RK3576, Raspberry Pi 4, Mac mini / Apple Silicon, and x86 classes as those verified install paths land.

## Agent Framework Install Scripts

Several agent frameworks ship with dedicated install scripts under `scripts/install-*.sh` that are invoked automatically by the catalog installer when deploying the corresponding framework:

| Script | Framework | Build toolchain |
|---|---|---|
| `scripts/install-agent-zero.sh` | [Agent Zero](https://github.com/frdel/agent-zero) | Clones repo to `/opt/agent-zero` and installs with pip |
| `scripts/install-deer-flow.sh` | [DeerFlow](https://github.com/bytedance/deer-flow) | Clones repo to `/opt/deer-flow` and provisions with `uv` (Python 3.12) |
| `scripts/install-moltis.sh` | [Moltis](https://github.com/moltis-org/moltis) | Installs via `cargo install` from crates.io (or git tag) |
| `scripts/install-openclaw.sh` | [OpenClaw](https://github.com/openclaw/openclaw) | Clones repo to `/opt/openclaw` and installs with pip |
| `scripts/install-picoclaw.sh` | [PicoClaw](https://github.com/sipeed/picoclaw) | Clones repo to `/opt/picoclaw` and builds with `cmake` |

Hermes Agent uses `install: {method: pip, package: hermes-agent}` in its catalog manifest (available on PyPI from Nous Research) and does not need a separate install script.

## TurboQuant KV cache compression

**768K context window on a single RTX 3060 (12 GB).** taOS integrates Google's TurboQuant (ICLR 2026) KV cache quantization via TheTom/llama-cpp-turboquant. Unlike weight quantization, which compresses model files, TurboQuant compresses the per-request KV cache -- the per-token memory that scales with context length and is the actual bottleneck on consumer hardware.

Measured on Qwen3.5-9B-Q4_K_M, single RTX 3060 12 GB, decode speed stable at 52-62 t/s across the entire range:

| Context | KV f16/f16 | KV Q8/T3 | KV T3/T2 | KV T2/T2 |
|---:|---:|---:|---:|---:|
| 4K | 178 MB | 96 MB | 74 MB | 62 MB |
| 32K | 1,074 MB | 422 MB | 243 MB | 211 MB |
| 131K | 4,146 MB | 1,538 MB | 824 MB | 696 MB |
| 262K | OOM | 2,998 MB | 1,598 MB | 1,342 MB |
| 524K | OOM | OOM | 3,146 MB | 2,634 MB |
| **786K** | OOM | OOM | OOM | **3,926 MB** |

Without TurboQuant the same card tops out at ~131K. With T2/T2 it reaches **786,432 tokens (768K)** before running out of VRAM. That is a 6x capacity increase at the same decode speed.

The correct default is **asymmetric** K and V quantization: keys need more bits than values because softmax amplifies key-side noise, while values are linearly combined (NexusQuant llama.cpp#21591, Ziskind's "After This, 16GB Feels Different"). Recommended configs:

| Hardware | K type | V type | Boundary layer protect |
|---|---|---|---|
| 8 GB VRAM / unified | turbo2 | turbo2 | 2 (Qwen family) |
| 12 GB VRAM / unified | q8_0 | turbo3 | 0 |
| 16 GB+ VRAM | f16 | f16 | 0 (not needed) |

Symmetric configs (same type for K and V) are a quality landmine on Qwen2.5 family specifically -- PPL goes astronomical without boundary layer protection. The deploy wizard exposes separate `K bits`, `V bits`, and `boundary layers` knobs when the worker reports a backend that supports them. Default is always `f16 / f16 / 0` unless the user explicitly opts in or the per-model manifest recommends otherwise.

The llama.cpp CUDA build works on Debian 12 (glibc 2.36) and older distributions. On Fedora 43 and other distros shipping glibc 2.42+, CUDA 12.8 and 12.9 headers conflict with the libc `noexcept` declarations -- the workaround is to build inside a Debian 12 LXC, documented in `docs/deploy/fedora-lxc-setup.md`. The CPU build is production-ready and the config surface is fully plumbed through the cluster and deploy wizard. Full benchmark details at `docs/benchmarks/turboquant-qwen35-9b.md`.

## Exo Distributed Inference

taOS integrates [exo](https://github.com/exo-explore/exo) for running models that are too large for any single device. While the TAOS cluster routes different tasks to different workers (task parallelism), exo splits a single large model across multiple devices (pipeline parallelism). The two are complementary.

**What exo enables:** Run 70B+ parameter models by pooling VRAM across multiple machines. A 70B model that needs ~40 GB can be split across a 12 GB desktop GPU + a 16 GB laptop + a 24 GB Mac, with exo handling the shard placement and inter-device communication automatically.

**How it works with TAOS:** exo runs as a backend on participating workers, discovered automatically on port 52415. The TAOS worker probe detects it and advertises `llm-chat` capability. When an exo backend is running, its models appear in the deploy wizard alongside the other backends; an explicit "Distributed (exo)" mode for models that exceed a single worker's VRAM is in progress. exo handles its own peer discovery via mDNS on the local network.

**Supported hardware:**

| Platform | Status |
|---|---|
| Apple Silicon (M1-M4) | Full GPU via MLX |
| NVIDIA GPU (Linux) | In development, CPU fallback available |
| AMD GPU (Linux) | In development |
| x86 CPU (Linux/macOS) | CPU inference |
| ARM64 / Rockchip | Not supported (use TAOS scheduler instead) |

**ARM/Rockchip note:** exo requires partial layer loading to split models across devices. The RKLLM SDK compiles models as monoliths so layer sharding is not possible today (tracked at airockchip/rknn-llm#489). RK3588 workers participate in the TAOS cluster via our own task-parallel scheduler instead -- handling embeddings, reranking, small chat models, and image generation on dedicated NPU cores. Exo is for Mac and GPU users who want to pool VRAM for large models.

**Install:** exo requires a source build (Python 3.13+, uv, Rust, Node.js). There is no pip package. On machines where exo is installed and running, the TAOS worker detects it automatically on the next heartbeat. The controller can also trigger remote installation via `POST /api/cluster/workers/{name}/deploy` with `{"command": "install-exo"}`.

```bash
git clone https://github.com/exo-explore/exo.git
cd exo && uv sync --all-packages && just build-dashboard
uv run exo
```

**Current status:** Experimental. Best suited for home labs and enthusiast clusters with Mac or GPU hardware. Single-request latency has overhead vs running on one device, but multi-request throughput scales nearly linearly as devices are added. See `app-catalog/services/exo/manifest.yaml` for the catalog entry and `docs/research/beads-exo-integration.md` for the integration research.

## Known Limitations

**Sequential model loading (deferred to Phase 1.5).** On shared RK3588 hardware, rkllama runs in lazy-load mode (no `--preload`), and the RKNN SD server lazy-loads its pipeline on the first /generate request. That already frees several GB of NPU memory when either is idle. The remaining work is a proper resource scheduler with per-model TTL eviction, LRU under pressure, and the core-aware resource model described in `docs/superpowers/specs/2026-04-11-taos-framework-integration-bridge-design.md` §Phase 1.5. Until that lands, two heavyweight models on the same board will still fight for NPU cores at load time. On graphics cards, the GPU queue (off unless `TAOS_GPU_QUEUE=on`) already unloads and loads engines on a card in turn for the image jobs it admits; see `docs/gpu-placement.md`.

**Cluster-wide scheduler aggregation (deferred to v2).** The cluster scheduler currently routes tasks based on individual worker heartbeats. Aggregating the full cluster view for capacity planning, bin-packing, and priority preemption across all workers is a v2 milestone. The spec is at `docs/design/resource-scheduler.md`.

**Multi-framework group chat ships via a shared SSE bridge (6 frameworks verified).** OpenClaw, Hermes, SmolAgents, Langroid, PocketFlow, and OpenAI Agents SDK all route chat through the same `/api/openclaw/sessions/{slug}/events` + `/reply` endpoints. Each non-openclaw framework ships a ~100-line Python bridge (see `tinyagentos/scripts/install_<framework>.sh`) that subscribes to the taOS event stream, runs each user message through the framework's native client, and posts replies back. The separate TAOS Framework Integration Bridge spec (OpenClaw → Hermes proxying, sessionKey routing, round-trip reply shaping) is still unimplemented -- that's a deeper integration for cases where one agent wants to delegate a sub-task to another framework's runtime inline.

## Design Docs

- [docs/design/desktop-shell.md](docs/design/desktop-shell.md). full desktop shell spec
- [docs/design/skills-plugins.md](docs/design/skills-plugins.md). skills & plugins system
- [docs/design/user-memory.md](docs/design/user-memory.md). user memory design
- [docs/design/plan-desktop-shell-core.md](docs/design/plan-desktop-shell-core.md). shell implementation plan
- [docs/design/plan-desktop-os-apps.md](docs/design/plan-desktop-os-apps.md). OS apps implementation plan
- [docs/design/plan-desktop-mobile-view.md](docs/design/plan-desktop-mobile-view.md). mobile view implementation plan
- [docs/design/framework-agnostic-runtime.md](docs/design/framework-agnostic-runtime.md). containers hold code, hosts hold state (load-bearing architectural rule)
- [docs/superpowers/specs/2026-04-11-taos-framework-integration-bridge-design.md](docs/superpowers/specs/2026-04-11-taos-framework-integration-bridge-design.md). TAOS Framework Integration Bridge design (OpenClaw → Hermes → OpenClaw round-trip, not yet implemented)
- [docs/gpu-placement.md](docs/gpu-placement.md). GPU placement, per-card memory and the GPU queue (`TAOS_GPU_QUEUE=on`)
- [docs/design/join-in-place-worker-mode.md](docs/design/join-in-place-worker-mode.md). joining a controller as a worker without the worker LXC
- [docs/mirror-policy.md](docs/mirror-policy.md). binary mirror governance: what is mirrored, SHA256 verification, self-hosting guide

## Development

```bash
uv sync
uv run pytest tests/ --ignore=tests/e2e -n auto   # ~7,400 tests
cd desktop && npx vitest run                       # ~1,900 desktop tests
```

CI runs automatically on every push (Python 3.12 and 3.13 on every PR; Python 3.11 on the nightly scheduled run).

## Roadmap

### Done ✅
- [x] Web desktop GUI with 40 bundled apps
- [x] App Store (130+ apps, 20 agent frameworks)
- [x] Live model browser (HuggingFace + Ollama, 167k+ models)
- [x] Agent deployment wizard (LXC containers)
- [x] Image + video generation (multi-backend)
- [x] Semantic vector search via taOSmd (hybrid semantic + keyword)
- [x] Multi-host backend fallback with auto-recovery
- [x] Communication channels (8 types, Easy/Advanced)
- [x] Secrets manager (encrypted, per-agent access)
- [x] Distributed compute cluster with auto-optimise
- [x] Cross-platform worker apps (Windows/Mac/Linux/Android)
- [x] Authentication (password + sessions)
- [x] Model conversion pipeline (GGUF→RKLLM, capability-gated)
- [x] Agent workspace (virtual computer per agent)
- [x] Inter-agent messaging with transcript depth
- [x] Shared folders for agent groups
- [x] Training page with LoRA presets
- [x] Dynamic capability system (features unlock by hardware)
- [x] LLM Gateway (in-process, OpenAI-compatible) with per-agent keys
- [x] Webhook notifications (Slack/Discord/Telegram)
- [x] Health debug page
- [x] Channel Hub, framework-agnostic messaging (8 connectors, 24+ adapters)
- [x] Agent config export/import
- [x] Agent template library (1,467 templates from 3 sources)
- [x] Global search across all platform data
- [x] Dashboard activity feed + quick actions
- [x] Backup scheduling (daily/weekly/off)
- [x] Hardware-filtered model recommendations
- [x] PWA service worker with offline fallback
- [x] Bulk agent operations (start/stop/restart all)
- [x] Notification preferences (mute by event type)
- [x] Playwright E2E test scaffolding
- [x] Message Hub, built-in chat with channels, threads, canvas, dual PWA
- [x] Dual container runtime (LXC + Docker, auto-detected)
- [x] Web desktop shell (window manager, dock, launchpad, widgets, 40 bundled apps)
- [x] Mobile/tablet responsive mode with iOS PWA support
- [x] Persistent desktop sessions across devices (windows, dock, wallpaper)
- [x] User memory system (taOSmd with temporal KG + FTS5 + auto-capture)
- [x] Skills & plugins registry (28+ built-in skills, per-framework compatibility)
- [x] Terminal app with real PTY + SSH client
- [x] Standalone Chat PWA at /chat-pwa
- [x] Browser app with URL-rewriting proxy and Neko streamed Chromium toggle
- [x] 47 MCP server plugins in app catalog
- [x] Desktop notifications (toast stack + notification centre)
- [x] Widget system (Clock, Agent Status, Notes, System Stats, Weather)
- [x] Curated local model catalog, 115+ manifests, all download URLs verified against their upstream host
- [x] Activity monitor app, rktop-inspired per-core CPU/NPU/thermal/GPU/process stats
- [x] Loaded Models panel in Model Browser, shows running models, purpose, and VRAM/RAM usage
- [x] iOS PWA pill bar, safe-area-aware bottom nav with back / home / card-switcher / notifications
- [x] Model download manager, writes to `data/models/`, streams progress, surfaces errors
- [x] Cluster app + Cluster panel in Activity, dedicated worker management app and read-only cluster overview in Activity
- [x] Providers app + cloud models in Model Browser, manage cloud LLM providers, provider badge per model, deploy wizard accepts cloud models
- [x] Loaded Models widget, unions controller-local + cluster worker models, host badge per entry, always renders
- [x] Host-managed embedding service (qmd.service), single process on the controller host, per-agent index isolation via dbPath routing
- [x] Worker hardware detection without nvidia-smi, `/proc/driver/nvidia` probe + VRAM lookup table; installer offers nvidia-utils on native hosts
- [x] install-server.sh, controller installer companion to install-worker.sh; supports Debian/Ubuntu/Fedora/Arch/Alpine + macOS; system or user-mode systemd unit
- [x] install-rknpu.sh, opt-in Rockchip NPU setup; pins librknnrt 2.3.0, installs rkllama fork, preloads three chat models; all binaries from TAOS mirror with SHA256 verification
- [x] Mail app (IMAP/SMTP send and receive, multi-account, threaded view)
- [x] Coding Studio (offline-AI coding environment with file tree, editor, terminal, and tool-calling loop)
- [x] Observatory app (fleet view with per-agent pause, resume, and steer controls)
- [x] Decisions app (human-in-the-loop inbox: multiple-choice, approve/reject, and free-text request types)
- [x] Notes app (tracked-edit history, markdown rendering, agent-writable)
- [x] Todo app (agent-callable checklist with completion tracking and priority)
- [x] Exo backend detection and task-parallel routing (worker probe on :52415, llm-chat capability, install-exo deploy command)

### In Progress
- [ ] Unified streamed browser (#603), one WebRTC-streamed Chromium app that runs locally on the host including the Pi, replaces the URL-rewriting proxy, presents a native touch-friendly mobile layout on phones, surfaces agents' browser sessions, and migrates sessions between host and worker
- [ ] Containerised app streaming (#22): the session store, streaming pages, user workspace, agent bridge, orchestrator and companion launcher API are built; of the planned app manifests only the Neko browser ships, the rest are design-stage specs in `docs/specs/streaming-apps/`
- [ ] Exo deploy-wizard option, an explicit Distributed (exo) mode for models that exceed a single worker's VRAM

### Planned
- [ ] Pre-built Armbian images (#7)
- [ ] Automated Playwright tests (#8)

### Approved design directions (planned, not shipped)

These are agreed directions, not features you can use today. None has a date. Where taOS already has part of the idea, the line says what is still to come.

- [ ] Kernel-enforced agent permissions: an agent's grants are enforced by the operating system kernel, so it cannot reach past them even if taOS itself has a bug.
- [ ] Undo for agent actions: step back through what an agent changed and roll it back.
- [ ] Untrusted-content tracking: text from the web, mail or other outside sources stays marked as untrusted wherever it flows, so it cannot quietly steer an agent.
- [ ] Preview before risky actions: before a risky step, the agent shows exactly what will change and waits for your yes.
- [ ] Budgets on grants: every grant can carry limits (money, time, calls, data), not only the graphics memory limits that exist today.
- [ ] Signed receipts: each agent action leaves a signed, tamper-evident record you can check later.
- [ ] Voice-generated apps: describe an app out loud and taOS builds it for you.
- [ ] Task workspaces: one place that gathers the files, chats, agents and windows for a task and brings them back together.
- [ ] Follow-me conversations: a conversation moves with you between desktop, phone and other devices and keeps its place.
- [ ] Agent live migration: move a running agent to another machine without stopping it.
- [ ] Search by meaning everywhere: find files, messages, notes and settings by what they mean, beyond today's memory search.
- [ ] "Why" for every action: ask why any agent action happened and see the request, the grant and the reasoning behind it.
- [ ] Personal on-device models: small models tuned to you that run on, and never leave, your own devices.
- [ ] Open agent standards under grants: agents from other systems connect through open protocols and get the same grants and limits as built-in agents.
- [ ] Energy-aware scheduling: background and agent work runs when and where power is cheapest or cleanest, preferring machines that are already awake.
- [ ] Trusted devices: devices you mark as trusted can unlock and approve for each other, beyond today's one-time pairing.
- [ ] Overview desktop mode: switch between the icon desktop and a live overview desktop of widgets and information.
- [ ] Gaming-mode worker fallback: free the graphics cards you choose while you play; their work moves to other machines in your cluster or waits, and taOS suggests the switch rather than making it silently.
- [ ] Accessibility and agent-operability audit: check every app and surface against the accessibility rule in CONTRIBUTING.md and fix the gaps.

### Future Vision
- [ ] Cloud services and optional remote access (#110)
- [ ] AI-aware desktop with containerised app streaming (#6), wrap apps with pre-wired MCP, stream via browser/Moonlight, companion app launcher
- [ ] Mobile worker native apps (iOS/Android)
- [ ] Dynamic NPU core allocation (#13)
- [ ] Ray as optional cluster backend for large-scale deployments (#23)
- [ ] Mobile and Watch devices as cluster workers, plus agent-painted canvas surfaces where the agent composes bespoke screens and notifications per device

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md) for setup instructions and guidelines. Join [GitHub Discussions](https://github.com/jaylfc/taOS/discussions) for questions and ideas.

## Support the Project

taOS makes AI agents accessible on affordable hardware.

- **Website:** [taos.my](https://taos.my)
- **Contact:** info@taos.my
- **Donate:** [Buy Me a Coffee](https://buymeacoffee.com/jaylfc)
- **Hardware donations/loans:** We test on real hardware. If you have spare SBCs, GPUs, or dev boards and want to help expand compatibility, reach out.

## Acknowledgments

taOS stands on a lot of excellent community work, particularly on Rockchip. Shout-outs where they are earned:

- **[c01zaut](https://huggingface.co/c01zaut)**. Qwen2.5 1.5B → 14B RKLLM model ports that let chat work on RK3588 at all.
- **[NotPunchnox](https://github.com/NotPunchnox).** Original rkllama HTTP server that taOS extends with a rerank patch.
- **[tobi](https://github.com/tobi)** and contributors on [qmd](https://github.com/tobi/qmd), the embedding / reranker / query-expansion backend that taOSmd uses for vector operations, including the centralised `qmd serve` mode ([PR #511](https://github.com/tobi/qmd/pull/511)).

If you maintain one of the libraries above and want a different phrasing or a link added, open an issue and I will fix it.

## Community

taOS is better for the people testing it, filing issues, and sending fixes:

- [@hognek](https://github.com/hognek) -- the first community code contributions: Hermes bridge bounded-retry + dedup ([#468](https://github.com/jaylfc/taOS/pull/468)), agent button states + feedback ([#469](https://github.com/jaylfc/taOS/pull/469)), and browser/PWA mobile layout ([#470](https://github.com/jaylfc/taOS/pull/470)).
- [@johny-mnemonic](https://github.com/johny-mnemonic) -- first to run taOS on a heterogeneous multi-GPU stack beyond our own hardware, surfacing the gaps behind the agent-deploy and UI fixes (the [#357](https://github.com/jaylfc/taOS/discussions/357) thread).
- [@m13v](https://github.com/m13v) and [@redkjuegos](https://github.com/redkjuegos) -- sustained feedback and discussion across issues.
- …and everyone who's opened an issue or tested an early build. 🙏

## License

taOS is open source under the [GNU Affero General Public License v3.0 or later](LICENSE) (AGPL-3.0-or-later).

You may use, modify, and self-host taOS freely under the AGPL, including for your own organisation's internal business purposes. The AGPL's one condition for network use is that if you run a modified taOS as a service for others, you make your modified source available to those users, also under the AGPL.

There is no separate commercial license: AGPL-3.0-or-later is the only license taOS is offered under, and contributions are accepted under the same terms.
