#!/usr/bin/env bash
# Build taOS amd64 ISO from official Debian 13 netinst
# Usage: build-iso.sh --netinst <debian-13-amd64-netinst.iso> --out <taos-amd64.iso>

set -euo pipefail

usage() {
    cat <<EOF
Usage: $0 --netinst <debian-13-amd64-netinst.iso> --out <taos-amd64.iso> [--unattended]

Remasters the official Debian 13 netinst ISO with taOS preseed and first-boot files.
Requires: xorriso, cpio, gzip

--unattended  VM/CI tests ONLY: append a fully automated preseed (locale en_US,
              keyboard us, guided whole-disk partitioning on the first disk, a test
              user 'tester' with password 'password', root disabled, no prompts) and
              make the auto-install boot entry the default with a short timeout.
              The default ISO stays interactive (real users pick their own disk and
              account). Never ship an --unattended ISO to a real user.
EOF
    exit 1
}

check_tool() {
    if ! command -v "$1" >/dev/null 2>&1; then
        echo "ERROR: Required tool '$1' not found in PATH" >&2
        exit 2
    fi
}

# Check required tools
check_tool xorriso
check_tool cpio
check_tool gzip

NETINST_ISO=""
OUT_ISO=""
UNATTENDED=0

while [[ $# -gt 0 ]]; do
    case $1 in
        --netinst)
            NETINST_ISO="$2"
            shift 2
            ;;
        --out)
            OUT_ISO="$2"
            shift 2
            ;;
        --unattended)
            UNATTENDED=1
            shift
            ;;
        -h|--help)
            usage
            ;;
        *)
            echo "ERROR: Unknown option: $1" >&2
            usage
            ;;
    esac
done

if [[ -z "$NETINST_ISO" || -z "$OUT_ISO" ]]; then
    echo "ERROR: Both --netinst and --out are required" >&2
    usage
fi

if [[ ! -f "$NETINST_ISO" ]]; then
    echo "ERROR: Netinst ISO not found: $NETINST_ISO" >&2
    exit 1
fi

# Absolute paths: the build changes into its temp tree further down, so a relative --netinst
# would not be found there (the boot-catalog check then skipped) and a relative --out would be
# written inside the temp tree and deleted with it.
NETINST_ISO="$(realpath -- "$NETINST_ISO")"
OUT_ISO="$(realpath -m -- "$OUT_ISO")"

# Get the directory of this script to find the taOS files
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/../.." && pwd)"

# Create temp directory
TMPDIR="$(mktemp -d)"
trap 'rm -rf "$TMPDIR"' EXIT

TREE="$TMPDIR/tree"
mkdir -p "$TREE"

log() {
    echo "[$(date '+%H:%M:%S')] $*"
}

log "Extracting ISO tree..."
xorriso -osirrox on -indev "$NETINST_ISO" -extract / "$TREE"

log "Making tree writable..."
chmod -R u+w "$TREE"

# Copy preseed.cfg to the tree so it's accessible during injection
cp "$SCRIPT_DIR/preseed.cfg" "$TREE/preseed.cfg"

# --unattended (VM/CI tests ONLY): append the fully automated preseed so the
# installer asks nothing, and make the auto-install boot entry the default with
# a short timeout. The default ISO stays interactive.

# Rewrite a Debian netinst grub.cfg for unattended boot: a short timeout, the
# first menu entry (Graphical install) as the default, and `auto=true
# priority=critical` added to that entry's kernel line so the installer runs
# straight into the automated install (the preseed.cfg in the initrd answers
# every question). The stock Debian 13 config has no `set timeout` / `set
# default` lines (GRUB shows the menu and waits) and keeps the automated-install
# entry inside a submenu, so prepend the two settings and edit the FIRST
# menuentry only; later entries (advanced / automated / expert / rescue) stay
# untouched. The EFI boot config sources /boot/grub/grub.cfg, so one file
# covers BIOS and UEFI.
taos_grub_unattended() {
    local cfg="$1"
    [[ -f "$cfg" ]] || return 1
    # Idempotent: only add the settings when they are not there yet.
    grep -q '^set timeout=' "$cfg" || sed -i '1i set timeout=3\nset default=0' "$cfg"
    # Add the automated-install kernel args to the first menuentry's linux line
    # (the line before the first `---` separator).
    sed -i '0,/ --- /s/ --- / auto=true priority=critical --- /' "$cfg"
}

if [[ "$UNATTENDED" -eq 1 ]]; then
    log "Unattended mode: appending the automated preseed (VM/CI tests only)"
    cat "$SCRIPT_DIR/preseed-unattended.cfg" >> "$TREE/preseed.cfg"

    GRUB_CFG="$TREE/boot/grub/grub.cfg"
    if [[ -f "$GRUB_CFG" ]]; then
        log "Unattended mode: making the auto-install boot entry the default (timeout 3)"
        taos_grub_unattended "$GRUB_CFG"
    else
        log "WARNING: no GRUB config at $GRUB_CFG; boot menu left as Debian ships it"
    fi
fi

# Function to inject preseed.cfg into an initrd.gz
inject_preseed() {
    local initrd_gz="$1"
    if [[ ! -f "$initrd_gz" ]]; then
        return 0
    fi
    log "Injecting preseed.cfg into $(basename "$initrd_gz")..."
    gunzip -f "$initrd_gz"
    local initrd="${initrd_gz%.gz}"
    # preseed.cfg is at the root of the extracted tree
    (cd "$TREE" && echo "preseed.cfg" | cpio -H newc -o -A -F "$initrd")
    gzip -f "$initrd"
}

log "Injecting preseed into initrd.gz files..."
inject_preseed "$TREE/install.amd/initrd.gz"
inject_preseed "$TREE/install.amd/gtk/initrd.gz"

log "Copying taOS files..."
mkdir -p "$TREE/taos"
cp "$REPO_ROOT/install.sh" "$TREE/taos/install.sh"
cp "$SCRIPT_DIR/taos-firstboot.sh" "$TREE/taos/taos-firstboot.sh"
cp "$SCRIPT_DIR/taos-firstboot.service" "$TREE/taos/taos-firstboot.service"

log "Applying taOS branding (boot menu title, installer banner; text only, no invented logos)..."
# The boot menu title and the installer banner say taOS. The Debian netinst's boot menu text
# lives in the isolinux/syslinux config and the grub config inside the tree; rewrite the visible
# strings to taOS where they exist, and set the ISO volume id so the media is recognisable. The
# distro branding branch (lead/distro-branding) carries the taos-branding package assets (issue,
# motd) for the installed system; this ISO-side branding is text only, per the brief: no invented
# logos, only the strings that already have a place in the boot and installer flow.
brand_tree() {
    local tree="$1"
    # isolinux/syslinux boot menu: the Debian netinst ships isolinux/isolinux.cfg or syslinux.cfg
    for cfg in "$tree"/isolinux/isolinux.cfg "$tree"/syslinux/syslinux.cfg "$tree"/boot/isolinux/isolinux.cfg; do
        [ -f "$cfg" ] || continue
        # the menu title and any visible "Debian" labels become taOS
        sed -i -E 's/(menu title[[:space:]]+).*/\1taOS GNU\/Linux 13 amd64 (netinst)/I' "$cfg" 2>/dev/null || true
        sed -i -E 's/(^[[:space:]]*menu begin[[:space:]]+).*/\1taOS installation/I' "$cfg" 2>/dev/null || true
    done
    # grub boot menu (grub.cfg or a custom menu entry): the visible entry text says taOS
    for gcfg in "$tree"/boot/grub/grub.cfg "$tree"/boot/grub/grub.conf; do
        [ -f "$gcfg" ] || continue
        # rewrite a menuentry label to taOS (the label is the first quoted string after menuentry)
        sed -i -E "s/(menuentry[[:space:]]+)'[^']*'/\1'taOS GNU\/Linux 13 amd64 (netinst)'/" "$gcfg" 2>/dev/null || true
    done
    # the installer banner: Debian's netinst shows a welcome; drop a taOS banner the installer and
    # first boot can show (read by the preseed late_command and taos-firstboot.sh)
    mkdir -p "$tree/taos"
    printf '%s\n' "taOS GNU/Linux 13 (trixie) netinst" > "$tree/taos/BRANDING"
    printf '%s\n' "taOS" > "$tree/taos/BRANDING_TITLE"
}
brand_tree "$TREE"

log "Regenerating md5sum.txt..."
cd "$TREE"
find . -type f ! -name "md5sum.txt" -print0 2>/dev/null | xargs -0 md5sum > md5sum.txt 2>/dev/null || true

log "Repacking ISO (replaying the original boot setup, then mapping the taOS tree)..."
# The order matters: -boot_image any replay must run BEFORE -map <tree> /. With the map first,
# xorriso discards the old session's boot image ("Discarded boot image from old session") and the
# output ISO has no El Torito catalog, so it cannot boot. Replaying first carries the Debian
# netinst's boot catalog (BIOS and, when present, the UEFI/EFI boot image) into the output; the
# map then replaces the filesystem tree with the taOS-modified one. See the El Torito test in
# tests/distro/test_iso_tooling.py, which is RED when the catalog is lost.
#
# Only demand a boot catalog when the INPUT netinst had one: a remaster must not fail just because
# the source ISO was not bootable (a hand-built fixture, or a corrupted download). The real Debian
# netinst always carries a catalog, so this guard is about not breaking non-bootable inputs.
input_has_boot=$(xorriso -indev "$NETINST_ISO" -report_el_torito plain 2>&1 || true)
input_bootable=0
if printf '%s\n' "$input_has_boot" | grep -q 'Boot record  : El Torito'; then
    input_bootable=1
fi
xorriso -indev "$NETINST_ISO" -outdev "$OUT_ISO" -boot_image any replay -map "$TREE" / -volid "taOS_13_amd64"

# Verify the boot catalog survived: an ISO without an El Torito boot catalog cannot boot, which is
# the whole point of the replay. Fail the build loudly rather than ship an unbootable ISO (only
# when the source was bootable: see above).
if [ "$input_bootable" -eq 1 ]; then
    log "Verifying the El Torito boot catalog survived the remaster..."
    boot_report=$(xorriso -indev "$OUT_ISO" -report_el_torito plain 2>&1 || true)
    if ! printf '%s\n' "$boot_report" | grep -q 'Boot record  : El Torito'; then
        echo "ERROR: the output ISO has no El Torito boot catalog: it would not boot." >&2
        printf '%s\n' "$boot_report" >&2
        exit 3
    fi
    if ! printf '%s\n' "$boot_report" | grep -q 'El Torito boot img'; then
        echo "ERROR: the output ISO has an El Torito catalog but no boot image." >&2
        exit 3
    fi
    log "Boot catalog verified: $(printf '%s\n' "$boot_report" | grep -c 'El Torito boot img') boot image(s) kept"
else
    log "Input netinst had no El Torito catalog: skipping the boot-catalog check (output is not bootable, as the input was not)"
fi

log "Done! Output: $OUT_ISO"
