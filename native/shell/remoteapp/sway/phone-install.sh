#!/bin/sh
# phone-install.sh <folder> <machine> <app> <title>   install the player and its button in the phone's bar
# phone-install.sh --remove                           take both away again
# Root, on the phone. Touches: two programs in /usr/local/bin, /etc/taos/waybar (originals kept beside
# them as *.before-remote-app) and nothing else.
set -eu
bar=/etc/taos/waybar; keep=before-remote-app
put_back() {
  for f in config.jsonc style.css; do
    [ ! -f "$bar/$f.$keep" ] || mv "$bar/$f.$keep" "$bar/$f"
  done
}
[ "$(id -u)" = 0 ] || { echo "root only" >&2; exit 1; }
if [ "$1" = --remove ]; then
  put_back
  rm -f /usr/local/bin/taos-remote-app /usr/local/bin/taos-remote-open
  echo removed; exit 0
fi
from=$1 machine=$2 app=$3 title=$4
# It is run and copied as root: nobody else may be able to change it meanwhile.
for f in "$from" "$from"/*; do
  [ "$(stat -c %u "$f")" = 0 ] && [ -z "$(find "$f" -maxdepth 0 -perm /022)" ] || { echo "$f must belong to root and be writable by root only" >&2; exit 1; }
done
case "$machine$app" in *[!A-Za-z0-9._-]*) echo "that is not a name" >&2; exit 2 ;; esac
case "$title" in *[!A-Za-z0-9\ ._-]*) echo "that is not a title" >&2; exit 2 ;; esac
missing=$(ldd "$from/taos-remote-app" 2>&1 | grep -iE 'not found|error' || true)
[ -z "$missing" ] || { echo "$missing" >&2; exit 1; }
old=$bar/config.jsonc
[ ! -f "$old.$keep" ] || old=$old.$keep
grep -q '"modules-left": \[\],' "$old" || { echo "this bar is not the one I know, nothing changed" >&2; exit 1; }
put_back
for f in taos-remote-app taos-remote-open; do
  install -m 755 "$from/$f" "/usr/local/bin/.$f.new"
  mv "/usr/local/bin/.$f.new" "/usr/local/bin/$f"
done
for f in config.jsonc style.css; do cp -p "$bar/$f" "$bar/$f.$keep"; done
t=$(mktemp "$bar/.new.XXXXXX")
sed -e 's|"modules-left": \[\],|"modules-left": ["custom/remote"],\n    "custom/remote": { "format": "'"$title"'\\n<span size=\\"small\\" alpha=\\"70%\\">on '"$machine"'</span>", "tooltip": false, "on-click": "/usr/local/bin/taos-remote-open '"$machine $app"'" },|' \
  "$bar/config.jsonc" >"$t"
chmod 644 "$t"; mv "$t" "$bar/config.jsonc"
printf '#custom-remote { color: rgba(255, 255, 255, 0.92); font-size: 12px; padding: 0 0 0 10px; }\n' >>"$bar/style.css"
echo installed
