// SPDX-License-Identifier: AGPL-3.0-or-later
#include "shim.h"

namespace TaosAppGroups {

QByteArray shimScript()
{
    return QByteArrayLiteral(R"SHIM(#!/bin/bash
# taos-shim 1
# Sends links to the taOS desktop, which opens them in the browser or app the person chose (Settings, Default apps).
# Installed and kept up to date by taos-appgroups. Edits made here are replaced; the old file is kept as <name>.pre-taos.
me=${0##*/}
port=${TAOS_OPENURL_PORT:-17690}
say() { printf '%s: %s\n' "$me" "$*" >&2; }
if [ "$me" = gio ]; then
  if [ "${1:-}" = open ]; then shift; else exec /usr/bin/gio "$@"; fi
fi
case "${1:-}" in
  -h|--help) echo "usage: $me URL..."; exit 0 ;;
esac
if [ $# -eq 0 ]; then say "usage: $me URL"; exit 1; fi
status=0
for url in "$@"; do
  case "$url" in
    *[[:cntrl:]]*) say "taOS will not open a link with control characters in it"; status=4; continue ;;
    [A-Za-z]*:*) ;;
    *) say "taOS opens links only, not files or paths ($url)"; status=3; continue ;;
  esac
  if ! { exec 3<>"/dev/tcp/127.0.0.1/$port"; } 2>/dev/null; then
    say "cannot reach the taOS link service from here, so this link was not opened: $url"
    status=4
    continue
  fi
  printf 'OPEN %s\n' "$url" >&3
  reply=""
  IFS= read -r -t 15 reply <&3
  exec 3>&- 3<&-
  case "$reply" in
    OK*)
      msg=${reply#OK}; msg=${msg# }
      case "$msg" in asking*) say "taOS is asking which app should open this link; choose one on your desktop" ;; esac ;;
    ERR*)
      rest=${reply#ERR }; say "${rest#* }"; status=4 ;;
    *)
      say "taOS did not answer, so this link was not opened: $url"; status=4 ;;
  esac
done
exit $status
)SHIM");
}

QStringList shimNames()
{
    return {QStringLiteral("taos-open-url"), QStringLiteral("xdg-open"), QStringLiteral("sensible-browser"),
            QStringLiteral("x-www-browser"), QStringLiteral("www-browser"), QStringLiteral("gnome-open"), QStringLiteral("gio")};
}

QByteArray shimDesktopEntry()
{
    return QByteArrayLiteral(
        "# taos-shim\n[Desktop Entry]\nType=Application\nName=Links (taOS)\nComment=Opens links in the app chosen in taOS Settings\n"
        "Exec=/usr/local/bin/taos-open-url %u\nNoDisplay=true\nTerminal=false\n"
        "MimeType=x-scheme-handler/http;x-scheme-handler/https;\nX-taOS-Shim=1\n");
}

QByteArray shimMimeapps()
{
    return QByteArrayLiteral(
        "# taos-shim: web links go to taOS, which opens the browser the person chose\n[Default Applications]\n"
        "x-scheme-handler/http=taos-open-url.desktop\nx-scheme-handler/https=taos-open-url.desktop\n");
}

QByteArray shimProfile()
{
    return QByteArrayLiteral("# taos-shim\nexport BROWSER=/usr/local/bin/taos-open-url\n");
}

} // namespace TaosAppGroups
