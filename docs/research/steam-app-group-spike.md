# Steam in a taOS app-group container (spike)

Status: Phase 1 spike (report). No product code changed. Phase 2 (Store entry, GPU choice, controller grant, library volume) is blocked on owner review of this report.

Owner request (2026-12-04): enable Steam support and make it available in the Store if possible; evaluate whether Steam must run on the host or can run in a container that can be moved around the cluster depending on GPU availability. Motivation: Wallpaper Engine via Steam, then games.

## Scope and honesty

This pass is a code-and-requirements spike from the current worktree. It does **not** include a live Steam run on taosdesktop. Reasons:

- This workspace has no Incus (`incus` not present), no `/dev/dri` nodes, and is not the taosdesktop host.
- HOST-SAFETY: never touch the owner's live session or GPUs in use; the NVIDIA GPUs on taosdesktop are reserved for AI unless the owner grants one. A real Steam/GPU measurement belongs to an owner-approved run on taosdesktop using a private headless session and an explicitly granted GPU (Intel iGPU first, per the card).

What this report *does* do: map Steam's requirements onto the existing app-group path (`native/shell/appgroups/`), identify the exact gaps, and propose the Phase 2 shape.

## Current app-group path (what exists)

Source of truth: `native/shell/appgroups/src/appgroups.cpp`, `manifest.h`, `manifest.cpp`, `README.md`, `docs/specs/tsk-ha5iau` context absent; `~/.taos-team/native/specs/container-apps.md`.

- One Incus container per app group (`user-apps` default, or `appgroup-<name>`), profile `user-apps`.
- Unprivileged: `security.privileged=false`, `security.nesting=false` by default; nesting is a per-group config toggle when any installed app declares `grants.nesting`.
- Root disk + host fonts/themes read only. Per-group grant devices added idempotently by `applyGrants()`.
- Grants today (manifest `Grants`): `network`, `gpu`, `audio`, `documents`, `downloads`, `nesting`, `camera`, `microphone`. `camera` and `microphone` are parsed but **refused at install** (`install()` returns ExitRefused).
- GPU grant (`renderNode()`): picks the **lowest** `/dev/dri/renderD*` (never a card node). Passes that single node as a `unix-char` device mounted at `/dev/dri/<name>`, uid/gid 1000, mode 0660. No NVIDIA proprietary `/dev/nvidia*` device set. No GPU choice.
- Display: Wayland socket only, proxied per session (`wl-<hash>` proxy device, listen socket under `/var/lib/taos/session`). `run()` sets `WAYLAND_DISPLAY`, `XDG_SESSION_TYPE=wayland`, `XDG_CURRENT_DESKTOP=taOS`, `DBUS_SESSION_BUS_ADDRESS`; it also applies GTK dark/light from `~/.config/taos/appearance.json`. **No X11 `DISPLAY`, no Xauthority, no Xwayland in-container.**
- Audio: PulseAudio/PipeWire-Pulse socket proxied per session (`pa-<hash>`) when `grants.audio` and the host pulse socket exists. Sets `PULSE_SERVER`.
- No `/dev/input`, no `uinput`, no `hidraw`, no evdev device grants.
- No shared-memory size knob (`/dev/shm` is the container default).
- No per-app extra disk devices/volumes managed by the engine (only documents/downloads bind mounts).
- Recipe allowlist: `apt-source`, `apt-install`, `download-tar`, `download-deb`, `symlink`, `etc-default`, `suid-helper`. No shell step. No "enable i386 multiarch" step. No "mount volume" step.
- `run()` blocks until the app exits; it takes a shared per-app lock (move takes exclusive).

## Steam requirements mapped to the app-group path

### 1) Packaging / install (Debian steam-installer, i386 multiarch)

Steam on Debian is distributed as `steam-installer` (i386) which bootstraps the Steam runtime into the user's home. A container install needs:

- i386 multiarch enabled (`dpkg --add-architecture i386 && apt-get update`). **Gap:** no recipe step can do this today; `apt-install` only installs named packages. Options: add a narrow declarative recipe op (e.g. `dpkg-arch`) or pre-bake a "games" base/profile; the op is smaller and auditable.
- 32-bit runtime libraries. For Mesa/Intel: `libgl1:i386`, `mesa-vulkan-drivers:i386`, `libvulkan1:i386`, `libgl1-mesa-dri:i386`, `libx11-6:i386`, etc. For NVIDIA: 32-bit NVIDIA user-space libraries that **match the host driver version** exactly. **Gap:** driver-version matching is host-coupled and cannot be a static manifest pin; the NVIDIA case needs a host-driver-aware install step (read the host driver version, install matching i386 userspace) or a bind-mount strategy. This is the main reason "Intel iGPU first" is the right first measurement.
- Steam installer package/source: Valve's packaging has licence/redistribution constraints; the safe path is the Debian `steam-installer` package (contrib/non-free component) or Valve's `.deb` fetched at install time from an allowlisted Valve host with a pinned checksum. **Licence:** Steam is proprietary. taOS must never bundle Steam. The Store entry installs Valve's installer into the container and the person accepts Steam's terms on first use (same pattern as schema 2 licence gate: `licence.accept` owner nonce, recorded). The manifest must carry Valve/Steam terms URLs and a clear note.
- Disk: Steam client + runtimes + one game easily exceed tens of GB. The app home (`/home/taos/apps/steam`) lives on the container root disk today; that is wrong for a movable library.

### 2) Display (Steam client is X11-oriented)

The Steam client and many games still expect X11. Current engine exposes only Wayland. Gaps/options:

- Run an in-container Xwayland (or Xvfb + a compositor) and set `DISPLAY` for Steam; keep the taOS Wayland proxy for the outer compositor path. This fits the "Xwayland for Steam's client" note in the card but requires the engine to provision/manage Xwayland or the container to start it.
- Alternatively expose the host Xwayland socket (proxy like Wayland) if the session provides one. Needs investigation on taosdesktop.
- Gamescope is a common Steam companion but adds its own nesting/GPU requirements.

Phase 1 measurement target on taosdesktop: confirm whether the Steam client starts under Xwayland with the existing Wayland-proxied session, and record which env (`DISPLAY`, `XDG_SESSION_TYPE`) is required.

### 3) GPU

- **Intel iGPU (first measurement):** single `renderD*` unix-char is the right shape. Needs Mesa i386 + Vulkan i386 inside the container. The existing `renderNode()` picks the lowest renderD*, which will select Intel when Intel is the lower-numbered node - but this is accidental, not a choice.
- **NVIDIA:** needs `/dev/nvidia0`, `/dev/nvidiactl`, `/dev/nvidia-uvm`, `/dev/nvidia-uvm-tools`, `/dev/nvidia-modeset` (as present) in addition to the render node, plus matching-version userspace libs (32-bit for Proton/Wine). The engine currently grants only one render node char device. **Gap:** no NVIDIA device-set grant, no driver-version sync.
- **GPU choice:** Phase 2 requires GPU choice at install and per launch. This means the manifest/engine must model a selectable GPU grant (which adapter/render node, and for NVIDIA which device set), not "lowest renderD*".
- **Move with cluster:** the GPU grant is host-specific. Moving the container to a machine with a different GPU (or no GPU) must be refused or re-granted explicitly. A running-game move is not live-migratable; it is stop-transfer-start (agrees with cluster/app model).

### 4) Audio

Existing Pulse proxy is the right baseline. Steam/Proton also benefit from PipeWire; the container already gets `libpulse0` and the pulse socket. Low-latency/game audio may need PipeWire native socket access later, but Pulse is enough for the spike.

### 5) Controllers (uinput / hidraw) - per-group grant, never global

**Gap (confirmed in code):** no `uinput` or `hidraw` grant type exists in `Grants`, `manifest.cpp` known-grant list, or `applyGrants()`. The only char device grant is the single GPU render node.

Needed for controllers/gamepads:

- `/dev/uinput` for virtual input (Steam Input, virtual gamepads). Requires the `uinput` kernel module and a char device grant (mode/uid/gid controlled). Security: uinput allows input injection; it must be a per-group opt-in grant, never global, and only for groups that declare it (the card states this explicitly).
- `/dev/hidraw*` for raw HID access (some controllers, Steam Controller dongle). Device set is dynamic (hotplug). Granting specific hidraw nodes is safer than broad `/dev/input` exposure; a rule-based grant (by vendor/product or by manager-mediated device list) is preferable.
- `/dev/input/event*` / js* may be needed for evdev joystick paths; again per-device, not blanket.

Design constraint: per-group grant, never global. The manifest should declare `controllers` (or `uinput`/`hidraw`) and the engine should attach only manager-approved devices for that group. This is Phase 2 work; the spike records the requirement.

### 6) Shared memory / performance

Proton/Wine and some games use large `/dev/shm`. Incus container default shm can be small (often 64M). **Gap:** no engine knob. Fix: set a container config/device limit (e.g. `limits.memory` is separate; shm is a tmpfs mount size) or mount a larger tmpfs for `/dev/shm` in the group profile/config.

### 7) Proton and pressure-vessel (nested container/runtime)

Steam's Linux runtime (pressure-vessel) uses `bwrap` (bubblewrap) which relies on unprivileged user namespaces (`CLONE_NEWUSER`). Inside an unprivileged Incus container:

- With `security.nesting=false` (default), unprivileged userns are typically unavailable; pressure-vessel/bwrap fails. Steam may fall back to older runtime modes or fail to launch games.
- With `security.nesting=true`, Incus allows nesting and (depending on kernel/AppArmor profile) userns inside the container. This weakens isolation (the group can create nested containers/namespaces). The card allows nesting as a declared grant - but it must be an explicit, per-group decision with a clear security note, not a default.
- Alternatives: run Steam with `STEAM_RUNTIME_USE_HELPER=0` / disable pressure-vessel (reduces compatibility), or use Proton-GE/outside-runtime paths; neither is a general solution.

**Security impact to record:** enabling nesting for the `games` group means that group can create nested namespaces/containers. It should not be combined with broader device grants than needed, and it remains inside the unprivileged Incus container boundary (no privileged Incus, no host uid 0 mapping beyond the container's idmap).

### 8) Anti-cheat

Kernel-level anti-cheat (EAC/BattlEye kernel modes, Vanguard, etc.) generally cannot work inside an unprivileged container and often not on Linux at all. User-space anti-cheat varies. The Store entry must state this limitation plainly: anti-cheat titles are unsupported/untested unless explicitly verified; no promise of compatibility.

### 9) Disk layout (library volume, movable)

Requirement from card: library on its own volume so the container can move while the library stays or follows.

Current engine has no volume concept; app data lives under `/home/taos/apps/<id>` on the container root disk. Needed:

- A dedicated Incus storage volume (or disk device) for the Steam library (e.g. `steam-library`), attached to the `games` group container at a stable mount point.
- Install/move semantics: moving the *app group container* to another cluster machine is stop-transfer-start of the container; the library volume must either move with it (same storage pool transfer), be reattached on the target, or remain on shared storage. This depends on cluster storage model (`project_cluster_storage_management` memory says storage roles per node). 
- The engine needs a first-class "data volume" concept (create, attach, detach, move) beyond the documents/downloads bind mounts.

### 10) Cluster movement and Pocket Commander streaming

The card asks to "stream the game to another device through the Pocket Commander engine when the GPU machine is elsewhere".

- Cluster mobility model (from memories): app groups movable by stop-transfer-start; engine/face split is for first-party native apps. Third-party apps move or stream. A Steam game is a third-party app; moving means relocating the group/container to a GPU-capable node.
- "Pocket Commander engine" is referenced by the card but there is no `pocket-commander` / `pocket commander` reference in this repo (searched `docs/`, `native/`, `app-catalog/`). The spike cannot design its API. The streaming path likely means: game renders on the GPU node running the `games` group, frames/audio/input are streamed to the device in hand (similar in spirit to the existing app-streaming/KasmVNC design in `docs/design/app-streaming.md`, but for a full desktop/game session rather than a single managed app window). This needs an owner/product decision: which streaming transport (KasmVNC-like, Sunshine/Moonlight, Steam Remote Play, or a taOS-native stream) and how Pocket Commander orchestrates it.
- Concrete gap: no game-streaming transport exists in appgroups; the existing streaming design targets containerised desktop apps via KasmVNC/agent-bridge, not GPU games.

## Wallpaper Engine via Steam (linux-wallpaperengine)

Goal: run `linux-wallpaperengine` inside the same `games` container, reading the person's Wallpaper Engine files.

- `linux-wallpaperengine` is a community Linux reimplementation that reads Wallpaper Engine assets (typically from a Steam library directory). It is not Valve software; licence/packaging must be checked before any Store entry.
- It needs the Wallpaper Engine assets on disk. If the person owns Wallpaper Engine on Steam, assets land in the Steam library (`steamapps/workshop/content/431960` / app assets). So the Steam library volume layout matters.
- It needs GPU access (OpenGL/Vulkan) and a display/output surface. For a desktop wallpaper use case, integration with the taOS compositor/wallpaper surface is a separate question (it is not "just a window"). Running it as a background process in the games group that renders to a Wayland surface may work, but the "wallpaper" output path on taOS desktop needs a defined hook.
- The spike cannot test this without a real Steam library containing Wallpaper Engine assets and a running taOS desktop session. Phase 2 should treat Wallpaper Engine as a follow-on after Steam install/library works.

## Proposed Phase 2 shape (after owner review)

1. **Manifest schema/capability additions (engine, small and declarative):**
   - `grants.controllers` (or split `uinput`/`hidraw`) - per-group, never global; engine attaches only approved device nodes. Refuse by default until a device-approval path exists.
   - GPU selection: explicit render node / adapter id (not "lowest renderD*"), plus optional NVIDIA device-set grant (`/dev/nvidia*`) when the host driver matches. "GPU choice at install and per launch".
   - A `dpkg-arch` or equivalent narrow recipe step for i386 multiarch (or a games profile that pre-enables it) - declarative, no shell.
   - Shared-memory size config for the group/container.
   - A managed library volume device (Incus storage volume) mounted into the app home / a declared path.
2. **Store entry `Steam`** (`app-catalog`/native catalog entry, kind container-desktop-app, group `games`): installs Debian `steam-installer` (or Valve installer) into the `games` group; licence required (Valve terms, accepted in Store at install). No Steam binaries bundled.
3. **Launch:** refuses without a GPU grant with a clear message (per card test). GPU choice surfaced at install and per launch.
4. **Controller grant toggle:** per-group, off by default.
5. **Library volume:** created/attached as a movable volume; move-with-cluster support defined with the cluster storage model.
6. **Xwayland:** define how Steam gets X11 (in-container Xwayland helper or host socket proxy) and add the minimal engine support.
7. **Nesting:** only if pressure-vessel is required; explicit security note; off by default.

## Tests required for Phase 2 (from card)

- Manifest grants: `gpu`, and `uinput`/`hidraw` only for the games group.
- Install creates the container and library volume.
- Launch refuses without a GPU grant with a clear message.

These are engine/manifest tests (fake incus, like existing `tst_appgroups` / manifest tests) and do not require a real GPU or the owner's session.

## Blockers / decisions for owner

- Confirm which taosdesktop GPU may be used for the first live measurement (card says Intel iGPU first; NVIDIA GPUs reserved for AI unless owner grants one).
- Approve the nesting/security tradeoff for pressure-vessel (or accept reduced Proton compatibility).
- Decide the game-streaming transport and how "Pocket Commander engine" fits (not present in repo).
- Decide Wallpaper Engine delivery: Steam-workshop asset path only, or also standalone asset import; and how it integrates with the taOS wallpaper surface.
- Confirm NVIDIA support scope for Phase 2 (driver-matched userspace is host-coupled).

## Evidence (code points)

- GPU grant is lowest `renderD*` only: `renderNode()` / `applyGrants()` in `native/shell/appgroups/src/appgroups.cpp`.
- Grants model has no uinput/hidraw: `native/shell/appgroups/src/manifest.h`, `manifest.cpp` (`known` grant list), `appgroups.cpp`.
- `security.nesting` default false, toggled per group: `ensureProfile()` / `applyGrants()`.
- Wayland-only session proxy, no X11: `Engine::run()` in `appgroups.cpp`.
- Pulse-only audio proxy: `Engine::run()` / `applyGrants()`.
- Recipe allowlist has no i386-arch / volume step: `parseStep()` in `manifest.cpp`.
- Licence gate pattern for proprietary installs: schema 2 manifest `licence.accept` owner nonce (`owner.h`, `Engine::install()`).
