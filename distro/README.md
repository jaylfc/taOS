# taOS desktop distro (Debian 13 trixie base)

One setup script is the source of truth: `sudo ./distro/setup.sh` turns a
minimal Debian 13 install into taOS, and the amd64 ISO will run the same
script. It is idempotent, so re-run it after every pull.

Packages live under `packages/<name>/` as plain dpkg-deb trees;
`build-debs.sh` builds them into `dist/` (gitignored).

| Step | Package | What it does |
|------|---------|--------------|
| 1 | taos-branding | os-release NAME/PRETTY_NAME = taOS (ID stays `debian`, VARIANT_ID=taos), console banner, motd, GRUB entry. Debian's files are diverted, regenerated on base-files updates, restored on removal. |
| 2 | taos-shell | zsh for every user (autosuggestions, syntax highlighting, fzf, zoxide, eza/bat aliases), colourful starship prompt with no Nerd Font needed, fastfetch config, gradient taOS logo in the login motd. setup.sh switches existing and new users to zsh. |
| 3 | taos-gpu | `taos-gpu` command: picks the display GPU (integrated by default, NVIDIA cards compute only), generates the /dev/dri/taos-display udev rule and the nouveau/nvidia-drm modprobe config. Choose at install with `TAOS_DISPLAY_GPU` or the prompt. |
| 4 | taos-gpu (driver) | `taos-gpu driver`: official vendor GPU drivers. An NVIDIA GPU gets NVIDIA's official driver from NVIDIA's own apt repo by default; `TAOS_NVIDIA_DRIVER=open` keeps the open-source driver, `skip` leaves it alone. AMD and Intel use the in-kernel driver with Mesa. Handles the Secure Boot key enrollment. |
| 5 | taos-tools | `taos-screenshot [--json] [--output NAME] [file.png]`: grabs the Wayland session with grim, else the console framebuffer with fbgrab. Prints the path (or one JSON object with source, width and height). |
| 6 | taos-power | `taos-power` command: a taOS machine does not sleep by default. The `always-on` profile (default without a battery) never suspends or hibernates; `battery` (default with a battery) allows suspend and changes nothing. An optional CPU tune is off unless chosen. Choose at install with `TAOS_POWER_PROFILE`. |
| 7 | taos-wallpapers | The approved taOS wallpaper set (neural, flow, mesh, terrain, fjord, dune), dark and light, pre-rendered JPEG for standard (3840x2160, 3840x2400), ultrawide (3440x1440, 3840x1200, 5120x1440) and phone (1080x2400) screens under `/usr/share/taos/wallpapers/<id>/` with an `index.json`. `taos-wallpaper list\|path` prints the best file for a size. |
| 8 | taos-desktop-session | The graphical login screen (greetd, the native greeter or gtkgreet in a cage kiosk, VT 7), the taOS desktop session on KWin, and `taos-network` (NetworkManager for Wi-Fi with safe cable handover). Installing it does not start the graphical login; `sudo taos-desktop enable` turns it on. |

## Display GPU

Policy `auto` picks an integrated GPU with a connected display, else any integrated GPU, else the boot_vga GPU, else the first GPU. A discrete NVIDIA card is never picked while an integrated GPU exists. NVIDIA cards are compute only: nouveau is blacklisted and nvidia-drm runs with modeset=0 (the proprietary driver still loads for CUDA).

    taos-gpu list [--json]       # GPUs, kind, connectors, display marker
    taos-gpu status [--json]     # policy, display GPU, compute-only GPUs
    sudo taos-gpu set-display auto|0000:00:02.0

Changes need a reboot. The future control panel reads `taos-gpu list --json` and calls `taos-gpu set-display`. The taOS session and greeter read the stable symlink `/dev/dri/taos-display` (made by a udev rule) directly and export its resolved target as `WLR_DRM_DEVICES`.

## GPU drivers

taOS offers official vendor drivers next to the open-source ones. Policy:

- NVIDIA: the official driver comes from NVIDIA's own apt repo (Debian 13, amd64 only) and is installed by default when an NVIDIA GPU is present. Open source (nouveau) is the opt-out: `TAOS_NVIDIA_DRIVER=open sudo ./distro/setup.sh`.
- An NVIDIA card that does not drive the display gets the compute profile (`nvidia-kernel-open-dkms` + `nvidia-driver-cuda`, no X server or display stack). An NVIDIA card that drives the display gets the full profile (`nvidia-open`).
- AMD and Intel: the official driver is the in-kernel one (amdgpu, i915 or xe) with Mesa, so there is nothing to install. `taos-gpu driver install amd|intel` only adds the GPU firmware package. ROCm and the Intel compute runtime are not handled yet.

    taos-gpu driver status [--json]
    sudo taos-gpu driver install nvidia [--branch 620] [--kernel open|closed] [--dry-run]
    sudo taos-gpu driver install cuda [--version 13-5]     # optional CUDA toolkit
    sudo taos-gpu driver remove nvidia                      # back to open source
    sudo taos-gpu driver set nvidia open                    # record the opt-out only

`--dry-run` prints every command it would run. The NVIDIA keyring package is checked against a pinned SHA256 before it is installed. `--branch` pins apt to one driver branch (`nvidia-driver-pinning-<branch>`). From branch 615 NVIDIA only ships open kernel modules; the open modules need a Turing or newer card, older cards need an older branch with `--kernel closed`.

Secure Boot: the driver is built locally (DKMS) and signed with a key made on your machine, which the firmware must trust once. If Secure Boot is on, the install queues that key and prints a one-time password (also saved in `/etc/taos/mok-enroll-password`). On the next reboot a blue "Perform MOK management" screen appears: choose Enroll MOK, Continue, Yes, type the password, then Reboot. If you skip the screen the NVIDIA driver will not load. With Secure Boot off nothing is needed.

`taos-screenshot` exits 1 with a clear message when there is neither a Wayland session nor a framebuffer, and never prints a path that was not written. On a display 1100 px or taller, setup.sh also sets the console font to Terminus 16x32.

## Power

A taOS machine does not sleep by default: it serves models to phones and other devices, so a suspended box is a broken box. `taos-power` has two profiles, stored as `PROFILE=` in `/etc/taos/power.conf`:

- `always-on` (default on any machine without a battery): never suspends or hibernates. It writes `/etc/systemd/logind.conf.d/50-taos-power.conf` (power key, lid switch and idle action are ignored) and `/etc/systemd/sleep.conf.d/50-taos-power.conf` (`AllowSuspend=no` and the other sleep modes). The sleep targets are not masked; removing the files undoes it.
- `battery` (default when a battery is present, scope `Device` peripherals such as a wireless mouse do not count): suspend stays allowed and nothing is tuned; taos-power only removes its own files. Phone power policy belongs to the device layer.

    taos-power status [--json]      # profile and why, tune, battery, suspend policy, CPU state, idle states
    sudo taos-power set always-on|battery
    sudo taos-power tune off|performance
    sudo taos-power set-latency 100  # microseconds, 0 = no latency hold

`always-on` on a battery device is allowed and prints a warning. The control panel will call `taos-power set` (and read `taos-power status --json`).

The CPU tune is separate and optional (`TUNE=off` by default). `performance` sets the EPP (or the governor, where there is no EPP) to `performance` on every CPU that offers it and keeps a PM QoS wake-up latency request (`LATENCY_US`, default 100) alive through the `taos-power` unit, because the request only lasts while `/dev/cpu_dma_latency` stays open. It was measured to make no difference to model decode speed on the reference desktop, which is why it is off unless you choose it. `tune off` stops the holder and writes `balance_performance` back where the CPU lists it; otherwise the kernel default returns on the next boot. It only applies under `always-on`.

## Wallpapers

Six wallpapers, each with a dark and a light variant: neural (the default), flow, mesh and terrain from the approved round 2 designs, and fjord and dune, two landscapes of soft waves. Every one comes twice: `<id>` has the taOS name in the middle, straight and with a rippled reflection, in colours of the picture; `<id>-plain` is the same picture without the name, and its `plainOf` in the index names the other one. Settings shows one tile per picture and a choice "taOS name on the wallpaper: With / Without". Every file is a JPEG named `<variant>-<WxH>.jpg` under `/usr/share/taos/wallpapers/<id>/`, in six sizes: 3840x2160 (16:9), 3840x2400 (16:10), 3440x1440 (21:9 ultrawide), 3840x1200 (32:10 ultrawide), 5120x1440 (32:9 ultrawide) and 1080x2400 (phone, portrait). Each size is drawn for its shape, not cut out of another one. `/usr/share/taos/wallpapers/index.json` lists id, title, variants and files, and names the default.

    taos-wallpaper list                                        # ids, the default is marked
    taos-wallpaper path                                        # default wallpaper, dark, 3840x2160
    taos-wallpaper path --variant light --size 1080x2400 mesh

`taos-wallpaper path` picks the file closest to the requested size (same orientation first, then nearest aspect ratio, then the smallest file that is large enough) and prints its path. It does not talk to the compositor. The originals of the first four are WebGL2 shaders (one GLSL fragment shader each, plus a wordmark signed distance field generated from text at start-up), which no compositor wallpaper tool can run, so the package ships the rendered rasters only.

## Desktop session

`taos-desktop-session` is the graphical login and the taOS desktop session on KWin. How a login runs:

1. greetd starts `/usr/lib/taos/desktop-session/greeter-native` as the `_greetd` user on VT 7. The package owns that wrapper (it is `native/shell/greeter/taos-greeter-session`). It runs the native taOS greeter inside `cage -s` with `--session-cmd /opt/taos/kwin/bin/taos-kwin-session`. When the native greeter binary is not installed (a fresh install has none), it starts the package's own gtkgreet login (`/usr/lib/taos/desktop-session/greeter`) instead, so the login is never dead.
2. After sign-in greetd starts `/usr/bin/taos-desktop-session` as the user (`/etc/greetd/environments` lists it; `/usr/share/wayland-sessions/taos-kwin.desktop` lists the session for other greeters). It runs `/opt/taos/kwin/bin/taos-kwin-session`, which sets `XDG_CURRENT_DESKTOP=taOS`, `XDG_SESSION_TYPE=wayland` and the rest, seeds the KWin defaults, starts `kwin_wayland`, and starts the taOS shell from KWin once it is up. Output goes to the journal (`journalctl -t taos-kwin-session`). There is no other desktop and no fallback.
3. Everything under `/opt/taos/kwin` comes from `native/kwin`: `distro/build-debs.sh` runs the package's `stage.sh`, which installs that tree into the package, so the repository keeps one copy of each session file. The compiled wallpaper layer (`/opt/taos/kwin/bin/taos-kwin-swaybg`) is not in the package: `distro/setup.sh` builds it with `native/kwin/swaybg/build.sh`.
4. Screenshots go through the xdg-desktop-portal and Spectacle, so the package ships the portal wiring the session needs: `/usr/share/xdg-desktop-portal/taos-portals.conf` (prefers the `kde` backend for Screenshot, ScreenCast and RemoteDesktop, `gtk` for the rest) and a user-unit drop-in for `plasma-xdg-desktop-portal-kde.service` that pins `XDG_CURRENT_DESKTOP=KDE`, the only desktop that makes portal-kde register those interfaces. Without them the session falls back to defaults that cannot serve the Screenshot portal and a capture request hangs. While the session is locked KWin refuses captures by design, and the bridge's screenshot verbs answer "screen is locked" instead of hanging on that refusal.

VT 7 carries the graphical login. VT 1 to 6 stay text consoles: Ctrl+Alt+F1..F6 always works (the greeter's cage runs with `-s`), and Ctrl+Alt+F7 returns. The login screen uses a systemd drop-in (`greetd.service.d/10-taos.conf`, `greetd --config /etc/taos/greetd/config.toml`) instead of replacing greetd's own `/etc/greetd/config.toml`, so no dpkg diversion is needed. The drop-in is linked in only by `taos-desktop enable`. **No maintainer script ever removes it**: installing, upgrading, reinstalling and removing the package leave it alone (0.1.0 removed it on `remove`, and apt removing the package because foot was removed nearly cost a machine its login). Purge clears it only when it points at a file that no longer exists. Run `sudo taos-desktop disable` before removing the package on purpose.

The package depends on no terminal and no other compositor, so removing one of those can never take the session package with it. Upgrading from 0.1.0 (the sway session) removes the sway conffiles properly (`dpkg-maintscript-helper rm_conffile`) and moves what is left of `/etc/taos/sway` and `/etc/taos/sway.d` (a modified config, the snippets the desktop installer wrote, the generated keyboard drop-in) to `/var/backups/taos-sway-session-<stamp>/`. A machine whose files were put back by hand (package gone, files loose) upgrades the same way: dpkg takes ownership of the files, and `/opt/taos/kwin/bin/taos-kwin-swaybg`, which no package owns, is left exactly as it is.

Display GPU: the session reads `/dev/dri/taos-display` (the symlink taos-gpu keeps for the chosen display GPU) and gives KWin `KWIN_DRM_DEVICES`, so a compute-only NVIDIA card is never opened for display. If the symlink is missing the session says so and KWin picks its own GPU.

    sudo taos-desktop enable     # greetd on, default target graphical (does not start it)
    sudo taos-desktop disable    # default target multi-user, greetd off (a running session stays)
    taos-desktop status          # enabled, VT, display GPU node, shell entry point

Installing the package never starts greetd, never changes the default target and does not link the taOS login config in. Caveat: Debian's own greetd package enables its stock unit on first install (Debian's default target is graphical), so at the next boot stock greetd, a text login on VT 7 and not the taOS screen, can start. If that is unwanted run `sudo taos-desktop disable` right after installing. `taos-desktop status` shows `login screen: not active` until `enable`.

## Network

`taos-desktop-session` depends on `network-manager` and `wpasupplicant` so both first installs (`distro/setup.sh`) and existing desktops updated by `taos-update` receive working Wi-Fi management. To protect existing connections on first start, the package ships `/usr/lib/NetworkManager/conf.d/50-taos.conf` (non-conffile, `unmanaged-devices=*,except:type:wifi`) and writes `/etc/NetworkManager/conf.d/50-taos.conf` in `preinst` before `network-manager` configures and starts:

- When `ifupdown`, `systemd-networkd` or `netplan` already manages a connection, `50-taos.conf` keeps NetworkManager on Wi-Fi only (`unmanaged-devices=*,except:type:wifi`), leaving configured cables, bridges, container links and tunnels untouched. With `ifupdown` alone, a real cable port that no file names is NetworkManager's. If the default route itself runs over Wi-Fi through another tool, that wireless interface is also left unmanaged.
- When no other network tool is configured, `50-taos.conf` unmanages only bridges, tunnels and container links.
- Existing user files in `/etc/NetworkManager/conf.d/` are never overwritten, and no other network service is ever stopped or restarted.

    taos-network status                         # NetworkManager state, config and taken cables
    taos-network check                          # print the plan without changing anything
    sudo taos-network setup                     # idempotent NetworkManager setup
    sudo taos-network take-cable IFACE [--only-link]  # move a DHCP cable from ifupdown to NetworkManager
    sudo taos-network undo-cable [IFACE]        # restore the backed-up ifupdown stanza and config
    sudo taos-network undo                      # remove only what taos-network setup created
    sudo taos-network adopt [--live|--finish-install]  # move the installer's ports (see below)
    taos-network port-off IFACE | port-on IFACE  # the switch of a port NetworkManager does not run (via pkexec)

**Moving the installer's ports (`taos-network adopt`).** A Debian installer leaves the cable or Wi-Fi to `ifupdown`. taOS moves it to NetworkManager without a person, so every port behaves the same in the menus:

- At the start of the computer (`taos-network-adopt.service`, before `network-pre.target`): files only. A journal is written and synced first, then the profile (0600), NetworkManager's config and last `/etc/network/interfaces`. A power cut at any step leaves one of the two ways able to run the port.
- While the computer runs (`adopt --live`, scheduled once by the package): a port with no cable moves at once; a port in use moves only when another connection carries the default route and its gateway answers. The only connection waits for the next start.
- As the last step of a first install (`adopt --finish-install`, called by `distro/setup.sh`; an image installer calls it too): the only connection moves live, with the same proof and way back.
- Proof and way back (`taos-network-verify.service`): address, default route, a fresh answer of the gateway, and name lookup if it worked before. Failing, the old files come back and `ifup` runs; the configuration is not tried again only if the old way then works.
- Carried over: `dhcp`, `static`, `inet6 auto|dhcp|static`, Wi-Fi name and password, `post-up ip addr add ADDRESS/N dev PORT` (also with `|| true`), the DHCP client id so the address stays, and `mtu` of a static stanza. `ifupdown` ignores `mtu` in a DHCP stanza, so the profile does too and the port keeps the MTU the machine gave it.
- Left alone, with the reason logged: any other line or script, bridges, bonds, VLANs, `wpa-conf`, netplan, systemd-networkd, an own `50-taos.conf`, and a port that is switched off.

**Switches.** A port NetworkManager runs is switched through it; a polkit rule lets the person at the desktop (local, active session) do that and save it without a password. A port it does not run is switched with `pkexec /usr/sbin/taos-network port-off IFACE` and `port-on IFACE` (real cable ports only, logged). Off is kept in `/var/lib/taos/network/off/` and applied at every start; the old configuration is not rewritten. Removing the package switches such ports back on and keeps a proven takeover.

`take-cable` (root) moves one DHCP cable by hand, with a 3-minute rollback timer. `undo-cable [IFACE]` (root) restores the old files of a takeover, however it was made, and stops it being repeated. `undo` restores taken cables before removing `/etc/NetworkManager/conf.d/50-taos.conf`, so no interface is left without an owner.

The older `os-build/` tree (Armbian per-board images) predates this and is
not used by the desktop distro.
