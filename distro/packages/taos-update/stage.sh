#!/bin/sh
# Run by distro/build-debs.sh from the repository root: one copy of every file, taken from native/update.
set -eu
stage=${1:?usage: stage.sh STAGE_DIR}
lib=$stage/usr/lib/taos/update
mkdir -p "$lib/taos_update" "$stage/usr/share/polkit-1/actions" "$stage/usr/share/polkit-1/rules.d" \
    "$stage/usr/lib/systemd/system"
install -m 0644 native/update/taos_update/*.py "$lib/taos_update/"
install -m 0644 native/update/trusted_root.json "$lib/"
install -m 0755 native/update/bin/taos-desktop-update native/update/bin/owns-seat "$lib/"
install -m 0644 native/update/polkit/org.taos.update.policy "$stage/usr/share/polkit-1/actions/"
install -m 0644 native/update/polkit/49-taos-update.rules "$stage/usr/share/polkit-1/rules.d/"
install -m 0644 native/update/systemd/taos-update-recover.service native/update/systemd/taos-update-trial.service \
    "$stage/usr/lib/systemd/system/"
