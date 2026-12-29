#!/bin/sh
# SPDX-License-Identifier: AGPL-3.0-or-later
# Fake taos-appgroups for the Graphics cards & memory tests. It records every argv line in $FAKE_APPGROUPS_LOG and
# answers only the forms the real CLI takes (native/shell/appgroups/src/main.cpp):
#   groups --json | list --json | placement get --json
#   placement set <app-id> [--gpu <pci> ...|--gpu auto] [--memory <n>MiB|<n>GiB|none|default] --json
#   placement clear <app-id> --json
# Any other form fails like the real CLI does with a form it does not know: usage on stderr, exit 2, no JSON line.
# FAKE_APPGROUPS_NO_PLACEMENT: a CLI from before the placement verb (every placement form is unknown).
# FAKE_APPGROUPS_REFUSE=<text>: placement set refuses with that error (exit 2 with a JSON answer, as a real usage error).
# FAKE_APPGROUPS_NO_CARDS: placement get lists no cards (the driver named none). FAKE_APPGROUPS_BUSY: the group's
# device lock is held after the setting was written (exit 7).
# FAKE_APPGROUPS_COMFY_MEMORY=<limit>: the limit set for comfy (8GiB).
# FAKE_APPGROUPS_RESTART: placement set answers restart_needed. FAKE_APPGROUPS_INCUS_DOWN: saved, not applied (exit 4).
[ -n "$FAKE_APPGROUPS_LOG" ] && printf '%s\n' "$*" >> "$FAKE_APPGROUPS_LOG"
usage() { printf '%s\n' 'usage: taos-appgroups <command> [--json]' >&2; exit 2; }
done_fail() { printf '{"event":"done","ok":false,"code":%s,"error":"%s"}\n' "$1" "$2"; exit "$1"; }
pci_ok() { printf '%s' "$1" | grep -Eq '^[0-9a-f]{4}:[0-9a-f]{2}:[0-9a-f]{2}\.[0-7]$'; }
known_app() { case "$1" in comfy|firefox|notes) return 0 ;; esac; return 1; }
case "$1" in
  groups)
    [ "$*" = "groups --json" ] || usage
    printf '%s\n' '{"event":"done","ok":true,"groups":[{"name":"user-apps","display_name":"My apps","state":"running","default_memory":"8GiB","apps":["firefox","notes"]},{"name":"studio","display_name":"Studio","state":"stopped","default_memory":"","apps":["comfy"]}]}'
    exit 0 ;;
  list)
    [ "$*" = "list --json" ] || usage
    printf '%s\n' '{"event":"done","ok":true,"apps":[{"id":"comfy","name":"Comfy Studio","group":"studio","installed":true,"grants":{"gpu_compute":true}},{"id":"firefox","name":"Firefox","group":"user-apps","installed":true,"grants":{"gpu_compute":false}},{"id":"notes","name":"Notes","group":"user-apps","installed":true,"grants":{}}]}'
    exit 0 ;;
  placement)
    [ -n "$FAKE_APPGROUPS_NO_PLACEMENT" ] && usage
    case "$2" in
      get)
        [ "$*" = "placement get --json" ] || usage
        if [ -n "$FAKE_APPGROUPS_NO_CARDS" ]; then
          printf '%s\n' '{"event":"done","ok":true,"apps":{},"cards":[]}'; exit 0
        fi
        # this computer's NVIDIA cards: the two-mixed fixture's NVIDIA card and the one-NVIDIA fixture's card
        printf '%s\n' '{"event":"done","ok":true,"apps":{"comfy":{"gpus":["0000:01:00.0"],"memory":"'"${FAKE_APPGROUPS_COMFY_MEMORY:-8GiB}"'"}},"cards":[{"pci":"0000:01:00.0","uuid":"GPU-9f8e7d6c-0000-4000-8000-00000000b002","name":"NVIDIA RTX A4000","memory_mib":16376},{"pci":"0000:02:00.0","uuid":"GPU-1a2b3c4d-0000-4000-8000-00000000a001","name":"NVIDIA GeForce RTX 3060","memory_mib":12288}]}'
        exit 0 ;;
      clear)
        [ $# -eq 4 ] && [ "$4" = "--json" ] || usage
        known_app "$3" || done_fail 3 "no app called $3"
        printf '{"event":"done","ok":true,"id":"%s","gpus":[],"memory":""}\n' "$3"
        exit 0 ;;
      set)
        [ $# -ge 3 ] || usage
        app="$3"; shift 3
        gpus=""; auto=""; mem=""; json=""
        while [ $# -gt 0 ]; do
          case "$1" in
            --gpu) [ $# -ge 2 ] || usage
                   if [ "$2" = auto ]; then auto=1; else pci_ok "$2" || usage; gpus="$gpus $2"; fi
                   shift 2 ;;
            --memory) [ $# -ge 2 ] || usage
                      printf '%s' "$2" | grep -Eq '^(none|default|[1-9][0-9]{0,6}(MiB|GiB))$' || usage
                      mem="$2"; shift 2 ;;
            --json) json=1; shift ;;
            *) usage ;;
          esac
        done
        [ -n "$json" ] || usage
        [ -n "$gpus$auto$mem" ] || done_fail 2 "placement set needs --gpu and/or --memory"
        [ -n "$auto" ] && [ -n "$gpus" ] && done_fail 2 "--gpu auto is the default card: it cannot be combined with chosen cards"
        known_app "$app" || done_fail 3 "no app called $app"
        [ "$app" != comfy ] && [ -n "$gpus$auto" ] && done_fail 5 "$app does not ask for the gpu-compute grant, so it has no CUDA card to choose"
        [ -n "$FAKE_APPGROUPS_REFUSE" ] && done_fail 2 "$FAKE_APPGROUPS_REFUSE"
        [ -n "$FAKE_APPGROUPS_BUSY" ] && done_fail 7 "another taos-appgroups is changing appgroup-studio; try again in a moment"
        [ -n "$FAKE_APPGROUPS_INCUS_DOWN" ] && done_fail 4 "the setting is saved, but incus cannot be reached to apply it"
        restart=false; [ -n "$FAKE_APPGROUPS_RESTART" ] && restart=true
        printf '{"event":"done","ok":true,"id":"%s","memory":"%s","restart_needed":%s}\n' "$app" "$mem" "$restart"
        exit 0 ;;
    esac
    usage ;;
esac
usage
