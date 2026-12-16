# taos-appgroups: desktop apps in app groups

An app group is one Incus container plus one grant set. The default group is shown as "My apps"; its container and
profile are named `user-apps`. `taos-appgroups` installs desktop apps into a group from a declarative manifest, puts a
launcher entry on the host and runs the app's window in the person's own desktop session.

    taos-appgroups ensure-default | groups | group create <name> [--display-name TEXT] | catalog | list [--available]
    taos-appgroups install <app-id> [--target group:<name>|host|worker:<name>] [--accept-host-warning]
    taos-appgroups placement set <app-id> [--gpu <pci> ...|auto] [--memory <12GiB>|none] | get [<app-id>] | clear <app-id>
    taos-appgroups move <app-id> --to group:<name>
    taos-appgroups update <app-id> [--check] | backups | backups delete <app-id> <stamp>
    taos-appgroups remove <app-id> [--purge-data] | run <app-id> [args] | status | launchers sync

Every command takes `--json`. Exit codes: 0 ok, 1 failed, 2 usage, 3 not found, 4 incus unavailable or not allowed,
5 refused (manifest, machine, policy), 6 an install step failed, 7 conflict (also: the app is running), 8 no desktop session,
9 target not available yet (`host` and `worker:` are designed but not built; they never fall back to a group), 10 needs
the person's own confirmation in the Store (a licence to accept, or an update only the publisher's feed vouches for).

## Manifest (`catalog/<id>.json`, kind `container-desktop-app`, schema 1 or 2)

Data only. `recipe` is a list of steps from a fixed allowlist: `apt-source` (https, allowlisted host, pinned key
fingerprint), `apt-install`, `download-tar` and `download-deb` (https, allowlisted host, sha256; a deb also names its
`package`), `symlink`,
`etc-default` (writes `/etc/default/<name>`, plain tokens only: how a vendor package is told not to register its own
source), `remove-apt-source` (deletes `/etc/apt/sources.list.d/<name>.sources` and `/etc/apt/apt.conf.d/52<name>-unattended-upgrades`, the two files a vendor deb writes in its postinst when `etc-default` cannot stop it), `suid-helper`. No shell. `grants` may name `network gpu gpu-compute audio documents downloads nesting camera microphone`; camera and
microphone are refused today. `launch.argv` starts with an absolute path; `window.app_id` is what the dock and window
buttons match. Optional: `limits.memory` (a cap for the group, `12GiB`; absent means none) and `default_group` (`{name, display_name}`: the group the Store preselects, made on first use). Unknown fields, ops or grants make the manifest invalid.

## Grants

Profile `user-apps`: unprivileged, no nesting, root disk, host fonts and system themes read only. Per group, from the
union of its apps: a network device, the render node of the GPU that is present (Intel, AMD or NVIDIA; the lowest `renderD*`, never a card node; no node, no GPU grant and a message), the two
shared folders (`~/Documents for apps`, `~/Downloads for apps`) when asked for, and per session a proxy to the Wayland
socket (and the pulse socket for apps with audio).

### The CUDA grant (`gpu-compute`) and placement

`gpu` is the display grant: one render node, so a window can draw. `gpu-compute` is separate and is for CUDA: for each
chosen card the group gets an Incus device `gpu-compute-<pci with dashes>` of type `gpu` with `pci=<address> uid=1000
gid=1000` (the app user), and the group's config gets `nvidia.runtime=true` and `nvidia.driver.capabilities=compute,utility`
so Incus injects the host's driver libraries. Only the named card is passed through: a second NVIDIA card on the machine
is not visible in the group. The key is read when the container starts, so a group with no installed apps is restarted
once (nothing of the person's runs there); a group that already has apps is never restarted under them: the command says
so and the card shows up after the group is restarted. `nvidia.runtime` needs an unprivileged container (the groups are).

Which card: `taos-appgroups placement set <app-id> --gpu 0000:01:00.0` (a PCI address; `lspci` shows them), repeated for
several cards (`--gpu 0000:01:00.0 --gpu 0000:02:00.0`), or `--gpu auto` alone. Every card is checked before anything is
stored: one that is not an NVIDIA card on this computer refuses the whole change (exit 5), and `auto` mixed with cards
is a usage error (exit 2). `placement get --json` without an app lists every stored setting (`apps: {<id>: {gpus,
memory}}`) and this computer's NVIDIA cards (`cards: [{pci, uuid, name, memory_mib}]`, the uuid and name as
`nvidia-smi` gives them, empty when it gives no answer), so a settings page can match a card from the controller's list
by its uuid. With an app it returns `{id, gpus, memory, asks_for_gpu_compute, effective_gpus, manifest_memory}`. Every
command with `--json` ends with `{"event":"done","ok":...}` (and `error`, `code` when it failed). A placement file from
the first version (`{"gpu": "<pci>"}` per app) is still read.
With no setting an app gets the NVIDIA card with the most video memory (`nvidia-smi`). If memory cannot be read and
there is more than one card, nothing is guessed: the app gets no CUDA card and a message names the command above. A
container's devices are shared by its apps, so a group holds one device per distinct card its gpu-compute apps chose, and
the placement can only limit which cards the group can see, not separate two apps inside one group (use two groups
for that). Settings live in `<data>/placement.json`; changing one re-applies the group at once (the device is hot-plugged,
a stale device for a card nobody chose any more is removed).

`--memory 12GiB` (or `limits.memory` in a manifest) sets Incus `limits.memory` on the group. There is no cap unless
someone sets one; a group holds the largest cap of its apps, `--memory none` lifts the manifest's cap for one app, and a
cap this program set is removed again when no app asks for it.

## Suggested group

A manifest with `default_group` is installed into that group when no `--target` is given; the group is created (with
its display name) if it is missing, after the licence gate. Only that path creates it: `--target group:<that name>`
installs into it once it exists and is refused (exit 3) while it is missing, like any other missing group. The Store's
group picker lists the suggested group first, marked "New" until it exists, preselected; when the person keeps it the
Store runs the install without `--target`. The Store shows a `default_group` only when it passes the same check as the
manifest (a valid name that is not `default`, a display name of 1 to 40 characters).

## ComfyUI (`comfyui-desktop`)

The official Comfy Desktop app (AGPL-3.0-or-later; Comfy Org also sells a commercial licence). The deb comes from the
publisher's ToDesktop download host, pinned to one build and checked against a SHA-256 (the host is allowed for the
`/241130tqe9q3y/` path only). The deb's postinst adds the vendor's own apt source and an unattended-upgrades hook; the
recipe removes both, so updates arrive only through the catalogue. The app manages its own Python, PyTorch and ComfyUI
server at first run and needs the network. Its models stay inside the container (in the app's home); a grant for a
models folder on a storage area the person chooses is not built yet.

## Incus path

If `/var/lib/incus/unix.socket.user` is usable the engine uses it (the person's own restricted project, set up by
`incus-user`); otherwise it uses the admin socket and the default project, and `status` says isolation between people is
not enforced. Listings only show groups created by the calling account.

## Store hook

`native/apps/store/src/containerappsservice.*` runs `taos-appgroups catalog|list|install|remove|run` for catalogue
entries of kind `containerapp`. The Store UI calls `StoreEngine::install/remove/open(id)` as for any other app.

## Tests

`tst_gpucompute` covers the gpu-compute device, placement, the memory cap, the suggested group and the ComfyUI manifest.
`tst_appgroups` drives the real CLI against a fake `incus` (tests/fakeincus.sh): manifest rules, install, refusals
(checksum, key fingerprint, bad manifest), remove keeps data, listings, targets, exit codes. No container is touched.
`tst_launchdisplay` drives `run` against the fake incus with a stand-in forkproxy per proxy device (tests/fakedevices.py):
one link per launch, a killed link ends only its own app, a relaunch works, links are removed when nothing of a launch runs.

## Schema 2: licence, data, update

Schema 2 changes `licence` from a string to `{name, url, accept: required|none}`. An engine that only knows schema 1
refuses a schema 2 manifest, so it can never skip the gate. With `accept: required`, `install` refuses (exit 10, the
licence name and URL in the result, and a sentence saying the person must accept it in the Store) until the person's
confirmation arrives; the acceptance is stored in `installed.json` as `licence_accepted` {name, url, accepted_at,
accepted_by}. Schema 1 manifests keep working and need no acceptance.

### The person's confirmation (owner nonce)

No flag, environment value or text on the command line can accept a licence. The Store (the person's UI) shows the
licence, and when the person presses "I agree" it mints a single-use nonce scoped to that action and subject
(`licence.accept` for the app id, `update.unverified` for `<id>@<version>#<sha256>`), valid for two minutes, never cached
(one per press). It hands the nonce to the command in the environment variable `TAOS_OWNER_NONCE`. The engine asks the
Store over a 0600 socket in a 0700 per-user directory (`$XDG_RUNTIME_DIR/taos/`) to use the nonce up; the Store checks the
peer uid with SO_PEERCRED, the engine checks the Store's uid the same way, and the socket has no request that mints.
`accepted_by` is the account the Store runs as, taken from that answer, never from text. Without a valid nonce the
command exits 10 and prints what the person must accept. The same pattern as `native/firmware` (`owner_nonce`). Limit,
as there: a process running as the same user can still reach the socket (or serve its own); keeping an agent away from it
takes a separate uid or a sandbox that hides the directory. `--accept-licence` and `--accepted-by` are accepted on the
command line only so old callers fail with the exit 10 sentence instead of a usage error; they do nothing.

Optional fields: `package` (the apt package left installed; its version is recorded as `installed_version`), `data`
(paths in the app's home that hold its state; absent means the whole home, which is what `move` copies), `update_feed`
(`{format: "vendor-downloads-v1", url}`: the publisher's JSON of current downloads with a SHA-256 each).

## Moving an app between groups

`move` refuses a running app (it looks for processes that run with the app's home) and a destination that already holds
data for the app. It installs the app in the destination without listing it, copies the data container to container with
numeric owners and compares file count and bytes, checks the program is there with all its libraries (`ldd`; whether the
window opens is checked by whoever drives the desktop, not by this Qt Core only engine), and only then switches the index
and the launcher (`X-taOS-AppGroup`). Last, the old data is renamed to `/home/taos/apps/.backup/<id>-<stamp>` in the old
group and the old copy of the app is removed. Any failure before the switch leaves the old group untouched. Backups are
listed by `backups` and removed only by `backups delete`.

## Updates

`update <id> --check` asks the app's apt source (`apt-cache policy`) or the publisher's feed what is current; `update <id>`
installs it, never while the app runs. An apt app upgrades only its own package; the stored signing key is checked again
on every update (exactly one primary key, the pinned fingerprint), as it is when it is added. A feed app downloads the
feed's deb and installs it only if its SHA-256 equals the one in the feed, and: for the version the catalogue pins, the
feed's checksum must equal the catalogue's (a feed that disagrees is refused). For a newer version the checksum comes only
from the same publisher feed as the download, which proves nothing about who wrote the feed: `--check` reports that in
`verification` (what was and was not verified), the Store shows it and the install needs the person's own press
(`update.unverified` confirmation, exit 10 without it). It is recorded in `update_history` with who confirmed.

## Icons

The launcher's icon is the first that exists of: `icons/<id>.override.png|svg` (set with `icon set <id> <file>`, cleared with
`icon clear <id>`), `icons/<id>.png` (a file a person put there), `icons/<id>.pkg.png|svg` (taken from the app's own package
at install, on a move, and on every update: the package's `.desktop` file names it, resolved through hicolor at the largest
size then pixmaps, or the manifest's `icon.container_path`), and last the generic glyph `icons/<id>.svg`. This program only
ever writes the last two. An icon a launcher already points at (a person edited it in by hand) is adopted as the override
the first time the launcher is rewritten, so install, move, update and `launchers sync` never replace it with a worse one,
and removing an app keeps anything a person made. `list` reports the icon in use as `icon_path`; the Store shows that file.

## Launching two apps of one group

Device changes of one container (the Wayland and audio sockets that `run` adds, the grants of `install`) take a per
container lock and retry when Incus answers "ETag doesn't match", so two launches at once both succeed.

## Licence accepted later

`licence accept <id>` records the acceptance of the licence the catalogue now names, for an app installed before licences
were recorded. It installs nothing, and needs the Store's confirmation like `install`.

## Links and sign-in (the URL broker, engine part)

`browser set <app-id>|host [--group G]`, `browser get`, `browser clear [--group G]` choose where web links open: one browser
for everything, or one per group (a work group with its own Chromium keeps work logins apart). `open-url [--from <group>] <url>`
opens a link the way the desktop should: only `http(s)` links (in the chosen browser, in whatever group it lives) and the
custom schemes an installed app registers in its manifest `mime_types` (`antigravity://`, `claude://`: the link goes back to
that app, in its group). Everything else (`file:`, `javascript:`, `data:`, an unregistered scheme, control characters) is
refused with exit 5. When a web link carries `redirect_uri=http://127.0.0.1:PORT/...` and the browser lives in another
group, that one port is forwarded through a listener of this command on the host loopback: the browser's group reaches it, and it
passes on only an HTTP GET for the exact path of the `redirect_uri` (anything else gets a 404 and does not count); the app's
group is reached over a unix socket that only the person's uid can open (the proxy device sets uid and mode 0600). The
browser-side connection comes from the container runtime's proxy under another uid, so it cannot be told from another
local user: what a local user could do there is limited to that one path, once, with the app's own state/PKCE check still
to pass. Everything is removed after the callback was relayed or after `TAOS_APPGROUPS_FORWARD_SECONDS` (default 180).
A move also compares the copy by content (file count, bytes and a SHA-256 over every file's path and content) and holds a
per-app lock from before its running check until the switch, so a launch cannot slip in between. Not built yet: the shim inside each group that sends `xdg-open`,
`$BROWSER` and the portal's OpenURI to `open-url`, and the Store/Settings screens for the choices.

## Session socket devices

Each launch gives the group container proxy devices for its own session sockets: a Wayland link of its own (`wl-<session>-<launch>`, see below) and the session's audio socket (`pa-<session>`, shared by the group's apps). The session start check below also keeps a group-wide `wl-<session>`. The creating session and its runtime dir are recorded in a per-container file under `sessions/` in the data dir. A launch removes a device only if its own session made it and the socket is verifiably missing from that runtime dir; it never touches another session's devices or devices without a record. Every removal is written to the devices log under `logs/`. `taos-appgroups devices prune` lists devices whose socket this caller cannot see; `--force` removes them (owner only).

`taos-appgroups health` is the session-start check: for every app group container it verifies each session socket device's connect socket, removes the ones whose socket is gone (a reboot moved the runtime dir and the stale device would launch the app into a dead socket), and re-applies the live session's Wayland device (and the audio device when the group holds the audio grant and its pulse socket is live) so the group can show a window and play sound. The desktop session runs it at start (`taos-kwin-session` calls it before the shell begins), so a reboot heals the groups without a person doing anything. Every device the engine creates listens under the session directory (`/var/lib/taos/session`), which is the LISTEN path inside each container (every session device is `bind=container`; the host has no such directory), never under the container's `/run` (a proxy listening under `/run` dies with the container's tmpfs, which is how a reboot took a group's Wayland socket). The health check never creates that directory on the host and never touches another group's devices or sockets.

## Not responding: one display link per launch

KWin asks "not responding, Terminate?" when a person closes a window whose app no longer answers its ping
(`KillPingTimeout`, 5 s by default). On Terminate, `kwin_killer_helper` sends SIGABRT and then SIGKILL to the pid KWin
holds for the window. That pid comes from the Wayland socket's peer credentials, and for an app in a group the peer is
the incus `forkproxy` of the proxy device, not the app. A window rule, an environment variable or `wp_security_context_v1`
cannot change that pid (the security context gives an app id for interface filtering only). When the group shared one
proxy, one frozen app took every window of the group with it, and the dead proxy refused every relaunch.

So every `run` gets its own Wayland proxy device, `wl-<session hash>-<launch id>`. The app's processes carry the launch
marker `TAOS_APPGROUPS_LAUNCH=<launch id>` in their environment. While the app runs, `run` checks once a second
(`TAOS_APPGROUPS_SUPERVISE_MS`) that the launch's forkproxy is still in the host's process table. The check starts when the
device is added, before the app starts. When the proxy is missing on two checks in a row, KWin's Terminate has landed on it.
`run` then ends that launch inside the group: SIGKILL to every process with the marker, found through `/proc/*/environ` as
root in the container, because a frozen or stopped app never acts on SIGTERM. It removes the dead device, logs
`display link lost` in the devices log, and exits 1 with `"terminated": "display_link_lost"` in its `--json` result. The
group's other apps keep their own links, and a relaunch gets a fresh one. A process table that cannot be read, or a proxy
never seen, counts as unknown, and the app is left running.

When a launch ends normally, its device is removed if no process with its marker is left. Otherwise it stays for the
processes still using it, and a later launch removes it once the supervising `run` is gone (recorded pid and start time)
and nothing of the launch runs. Per-launch devices belong to the `run` that made them: tools that rebuild a group's
display link must leave devices with a `launch` record alone.
