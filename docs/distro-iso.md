# taOS amd64 Installer ISO

## What this ISO is

The taOS amd64 installer ISO is a remastered **official Debian 13 (trixie) netinst ISO** with:
- A taOS preseed file (`preseed.cfg`) for unattended base installation
- A first-boot systemd oneshot unit (`taos-firstboot.service`) that runs the taOS installer on first boot
- The taOS install script (`install.sh`) and first-boot script embedded in the ISO

This is a **rootless build** — it uses `xorriso` to remaster the official netinst ISO, never `live-build` or `debootstrap`. The build runs unprivileged in CI.

## What the installer asks (interactive)

The Debian installer will prompt for:
- **Partitioning** — fully interactive, no preseed. The target machine may hold other operating systems or data disks (e.g., BitLocker). No partman keys are preseeded.
- **Locale and keyboard** — not preseeded
- **Hostname** — not preseeded
- **Root password** — not preseeded
- **First user account** — not preseeded

## What the installer does NOT ask (preseeded)

- Task selection: `standard` + `ssh-server` (no desktop task)
- Extra packages: `curl`, `ca-certificates`, `sudo`, `git` (needed for first boot)
- Package upgrade: `full-upgrade`
- Popularity contest: opted out

## What first boot does

On first boot after installation completes:
1. The `taos-firstboot.service` oneshot runs (condition: `/var/lib/taos/firstboot.done` does not exist)
2. It waits for network (`After=network-online.target`, `Wants=network-online.target`)
3. Runs the embedded taOS install script at `/usr/local/share/taos/install.sh` with `TAOS_DESKTOP=local`
4. Logs to `/var/log/taos-firstboot.log`
5. On success:
   - Creates `/var/lib/taos/firstboot.done`
   - Disables the first-boot service so it doesn't run again
6. On failure:
   - Exits non-zero, leaves the service enabled for retry on next boot
   - Writes the failing step to the log

The installer runs as root (the install scripts require root for package installation, systemd unit management, etc.).

## Building the ISO locally

### Prerequisites

- `xorriso`
- `cpio`
- `gzip`
- Official Debian 13 amd64 netinst ISO (download from debian.org)

### Build command

```bash
cd distro/iso
./build-iso.sh --netinst /path/to/debian-13-amd64-netinst.iso --out taos-amd64.iso
```

### What the build script does

1. Verifies required tools (`xorriso`, `cpio`, `gzip`) are in PATH (exits 2 if missing)
2. Extracts the ISO tree with `xorriso -osirrox on -indev <in> -extract / <tmp>`
3. Makes the tree writable (`chmod -R u+w`)
4. Injects `preseed.cfg` into `install.amd/initrd.gz` (and `install.amd/gtk/initrd.gz` when present) using the Debian-documented method:
   - `gunzip` the initrd
   - `echo preseed.cfg | cpio -H newc -o -A -F initrd`
   - `gzip` the initrd back
5. Copies the repo's `install.sh`, `taos-firstboot.sh`, `taos-firstboot.service` into `<tree>/taos/`
6. Applies taOS branding (text only): rewrites the isolinux/syslinux and grub boot-menu labels to
   taOS where they exist, drops `<tree>/taos/BRANDING` and `<tree>/taos/BRANDING_TITLE`, and sets
   the ISO volume id to `taOS_13_amd64`. No invented logos; the installed-system branding assets
   (issue, motd) live on the `lead/distro-branding` branch as the `taos-branding` package.
7. Regenerates `md5sum.txt`
8. Repacks the ISO replaying the original boot setup, THEN mapping the taOS tree:
   - `xorriso -indev <in> -outdev <out> -boot_image any replay -map <tree> / -volid taOS_13_amd64`
   - The order matters: `-boot_image any replay` must run BEFORE `-map <tree> /`. With the map
     first, xorriso discards the old session's boot image and the output ISO has no El Torito boot
     catalog, so it cannot boot. The replay carries the Debian netinst's boot catalog (BIOS and,
     when present, the UEFI/EFI boot image) into the output.
   - The build then verifies the El Torito boot catalog survived (`xorriso -indev <out> -report_el_torito
     plain`) and exits 3 if it did not, rather than shipping an unbootable ISO. (Skipped when the
     input netinst had no catalog: a remaster must not fail just because the source was not bootable.)
9. All temp directories under `mktemp -d`, cleaned up by `trap`

No `sudo` is used anywhere in the build process.

## First boot

On first boot after the Debian base install, `taos-firstboot.service` (a oneshot, condition
`/var/lib/taos/firstboot.done` absent) runs `/usr/local/sbin/taos-firstboot`, which:

1. installs the taOS controller from the latest taOS release (the embedded `install.sh`, run with
   `TAOS_DESKTOP=local`);
2. downloads the native desktop bundle (the rolling `native-latest` prerelease asset
   `taos-native-*-amd64.tar.zst`), verifies its sha256, and extracts it into `/` (landing the
   relocatable `/opt/taos` runtime);
3. runs the post-install steps and sets the desktop session to KWin from Debian 13 (the preseed
   installed `kwin-wayland` and the minimal KDE session pieces, no full KDE desktop).

It logs to `/var/log/taos-firstboot.log`. On success it creates the done marker and disables the
service. On failure it leaves a clear message on the console (`/dev/console` and `/run/endboot`)
and exits non-zero WITHOUT the done marker, so the service retries on the next boot. Network
install only: nothing secret, no hostname, no IP, no account is baked into the ISO.
