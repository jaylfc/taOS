#!/bin/bash
# Maintenance step stop-artifacts-refresh.
# TAOS-MAINT-STEP-VERSION: 1
# TAOS-MAINT-STEP-RECHECK: always
#
# Run ONLY by /usr/local/sbin/taos-maint, as root, from a root-only staged copy
# whose sha256 is listed in the release-signed manifest. Never run from the git
# tree. Verbs: check | apply | verify | rollback.
#
# Refreshes the two root-owned graceful-stop artifacts a service-user controller
# cannot write itself:
#   - the stop script (the unit's ExecStop target) in /usr/local/bin, and
#   - the no-drain drop-in next to the unit, derived from the unit's own
#     ExecStop lines (clear ours, keep the operator's).
#
# System scope only. The step runs as root; the service user owns
# ~/.local/bin and ~/.config/systemd/user and could swap a folder or file there
# for a link between commands (mkdir -p, mktemp + mv, and above all cp -p in
# rollback), so root would write where that user chooses. It is also not needed:
# in user scope the controller can write these files itself.
#
# The step carries its own copy of the stop script (base64 below) and derives
# the drop-in from the unit it reads. It never reads, sources, or executes
# anything from the install tree: a root runner that ran the tree's code would
# execute the tree with root privileges. The only install-tree path it touches
# is the unit file, which it READS (never executes) to derive the drop-in.
#
# Inputs come from the runner (root-owned maint.conf), never from the caller:
#   TAOS_ROOT_PREFIX  TAOS_STATE_DIR
set -euo pipefail

ROOT="${TAOS_ROOT_PREFIX:-}"
BACKUP_DIR="$TAOS_STATE_DIR/stop-artifacts-refresh"
DROPIN_NAME="10-taos-no-drain-on-restart.conf"
STOP_SCRIPT_NAME="taos-graceful-stop"

say() { printf '[stop-artifacts-refresh] %s\n' "$*"; }

# The stop script this step installs, base64 of scripts/taos-graceful-stop.sh
# at the release this step ships with. tests/test_update_stop_refresh.py checks
# it stays in sync with the shipped script. Embedded so the step never reads
# the install tree.
STOP_SCRIPT_B64="IyEvYmluL2Jhc2gKIyBUcmlnZ2VycyB0YU9TIGdyYWNlZnVsIHNodXRkb3duIHZpYSBIVFRQLiBVc2VkIGJ5IHN5c3RlbWQgc3RvcC9wcmUtc2h1dGRvd24gaG9va3MuCiMgU3VjY2VlZHMgZXZlbiBpZiB0aGUgQVBJIGlzIHVucmVhY2hhYmxlIHNvIHdlIGRvbid0IGJsb2NrIHN5c3RlbSByZWJvb3QuCiMKIyAtLW1heC10aW1lIGlzIGRlbGliZXJhdGVseSBzaG9ydDogdGhpcyBydW5zIG9uIGV2ZXJ5IGBzeXN0ZW1jdGwgcmVzdGFydGAsIGFuZAojIGlmIC9hcGkvc3lzdGVtL3ByZXBhcmUtc2h1dGRvd24gZXZlciBoYW5ncyAoaXQgaGFzKSwgYSBsb25nIHRpbWVvdXQgc3RyYW5kcyB0aGUKIyBzZXJ2aWNlIGluIGBkZWFjdGl2YXRpbmdgIHdpdGggdGhlIHBvcnQgZGVhZCBmb3IgbWludXRlcyDigJQgd2hpY2ggYWxzbyBtYWtlcyB0aGUKIyBpbi1hcHAgVXBkYXRlIGFwcGVhciB0byBmYWlsLCBzaW5jZSBpdCByZXN0YXJ0cyB0aGUgc2VydmljZS4gRHJhaW5pbmcgbXVzdCBiZQojIGJlc3QtZWZmb3J0IGFuZCBxdWljazsgYW55dGhpbmcgc2xvd2VyIGJlbG9uZ3MgaW4gYW4gYXN5bmMgYmFja2dyb3VuZCB0YXNrLgojCiMgSG9ub3VyIHRoZSBjb25maWd1cmVkIGNvbnRyb2xsZXIgcG9ydDogc3lzdGVtZCBwYXNzZXMgVEFPU19QT1JUIGludG8gdGhpcwojIGhvb2sncyBlbnZpcm9ubWVudCAoc2VlIGluc3RhbGwtc2VydmVyLnNoKSwgc28gYSBjdXN0b20tcG9ydCBpbnN0YWxsIGRyYWlucwojIHRoZSByaWdodCBvcmlnaW4gaW5zdGVhZCBvZiBhIGhhcmRjb2RlZCA2OTY5IHRoYXQgd291bGQgc2lsZW50bHkgbm8tb3AuCiMKIyBEZWR1cGU6IGJvdGggdGhlIHVuaXQgRXhlY1N0b3AgYW5kIHRhb3MtcHJlLXNodXRkb3duLnNlcnZpY2UgY2FsbCB0aGlzIHNjcmlwdAojIG9uIGEgcmVib290LiBXcml0ZSBhIHN0YW1wIG9uIHN1Y2Nlc3Mgc28gYSBzZWNvbmQgaW52b2NhdGlvbiB3aXRoaW4gNjBzIGlzCiMgYSBuby1vcCwgYXZvaWRpbmcgYSBkb3VibGUgYWdlbnQgcHJlcGFyZS1zaHV0ZG93biBwYXNzLgojCiMgVGhlIHN0YW1wIGlzIGEga2lsbCBzd2l0Y2gsIHNvIGl0IGhhcyB0byBsaXZlIHdoZXJlIG9ubHkgdGhpcyBzZXJ2aWNlIGNhbgojIHdyaXRlIGl0LiBJdCB1c2VkIHRvIGZhbGwgYmFjayB0byAvdG1wIHdoZW5ldmVyIC9ydW4gd2FzIHVud3JpdGFibGUgKHRoYXQgaXMsCiMgb24gZXZlcnkgbm9uLXJvb3QgaW5zdGFsbCksIGFuZCAvdG1wIGlzIHdvcmxkLXdyaXRhYmxlOiB0aGUgc3RpY2t5IGJpdCBibG9ja3MKIyBkZWxldGluZyBhbm90aGVyIHVzZXIncyBmaWxlLCBub3QgY3JlYXRpbmcgb25lLiBBbnkgbG9jYWwgdXNlciBjb3VsZCBwbGFudCB0aGUKIyBzdGFtcCwga2VlcCBpdCBmcmVzaCBmcm9tIGNyb24sIGFuZCBwZXJtYW5lbnRseSBzdXBwcmVzcyB0aGUgZHJhaW4g4oCUIHNpbGVudGx5LAojIGJlY2F1c2UgdGhlIHNjcmlwdCBiZWxpZXZlcyBhIHNpYmxpbmcgaW52b2NhdGlvbiBhbHJlYWR5IHN0YW1wZWQuIE9uIGhhcmR3YXJlCiMgd2l0aCB0aGlzIGZpbGVzeXN0ZW0ncyB3cml0ZWJhY2sgaGlzdG9yeSwgc2tpcHBpbmcgdGhlIGRyYWluIGlzIHRoZSB3b3JzdAojIGF2YWlsYWJsZSBmYWlsdXJlLiBDYW5kaWRhdGUgZGlyZWN0b3JpZXMsIGJlc3QgZmlyc3Q6CiMgICAxLiAkUlVOVElNRV9ESVJFQ1RPUlkg4oCUIHNldCBieSBzeXN0ZW1kIGZyb20gUnVudGltZURpcmVjdG9yeT10YW9zICgwNzUwKToKIyAgICAgIC9ydW4vdGFvcyBmb3IgdGhlIHN5c3RlbSB1bml0LCAkWERHX1JVTlRJTUVfRElSL3Rhb3MgZm9yIHRoZSB1c2VyIHVuaXQuCiMgICAyLiAvcnVuL3Rhb3Mg4oCUIHRoZSBzYW1lIGRpcmVjdG9yeSB3aGVuIHRoZSByZWJvb3QgaG9vayBydW5zIG91dHNpZGUgdGhlCiMgICAgICB1bml0OyBSdW50aW1lRGlyZWN0b3J5UHJlc2VydmU9eWVzIGtlZXBzIGl0IGFjcm9zcyBhIHJlc3RhcnQuCiMgICAzLiAkVEFPU19JTlNUQUxMX0RJUi9kYXRhIOKAlCB0aGUgbm8tc3lzdGVtZCBub2h1cCBpbnN0YWxsOyBhbHJlYWR5IDA3MDAuCiMgICA0LiB0aGUgY2hlY2tvdXQncyBkYXRhLyDigJQgd2hlbiB0aGUgc2NyaXB0IGlzIHJ1biBzdHJhaWdodCBvdXQgb2YgYSBzb3VyY2UgdHJlZS4KIyBJZiBub25lIG9mIHRoZW0gcXVhbGlmaWVzIHdlIGRyb3AgdGhlIGRlZHVwZSBhbmQgZHJhaW4gdHdpY2UgcmF0aGVyIHRoYW4gdHJ1c3QKIyBhIHN0YW1wIGFueW9uZSBjb3VsZCBoYXZlIHdyaXR0ZW4uCgojIFBvcnRhYmxlIChubyBHTlUtb25seSBgc3RhdGApOiBhIGRpcmVjdG9yeSB3ZSBjYW4gd3JpdGUgaW50byB0aGF0IG5laXRoZXIgdGhlCiMgZ3JvdXAgbm9yIG90aGVyIHVzZXJzIGNhbiB3cml0ZSB0by4KIwojIGxzIC1sZCBhcHBlbmRzIGEgdHJhaWxpbmcgYCtgIHRvIHRoZSBtb2RlIHN0cmluZyB3aGVuIHRoZSBlbnRyeSBjYXJyaWVzIGEKIyBQT1NJWCBBQ0wgKHN5c3RlbWQncyBSdW50aW1lRGlyZWN0b3J5TW9kZSBkb2VzIG5vdCBzdHJpcCBhIHByZS1leGlzdGluZyBvbmUsCiMgYW5kIHNvbWUgaGFyZGVuaW5nIHByb2ZpbGVzIHNldCBkZWZhdWx0IEFDTHMgb24gL3J1biksIHNvIGEgZGlyZWN0b3J5IHdob3NlCiMgbnVtZXJpYyBtb2RlIGlzIDA3NTAgY2FuIHN0aWxsIGdyYW50IHdyaXRlIHRvIGEgZ3JvdXAgb3IgIm90aGVyIiB0aHJvdWdoIGFuCiMgQUNMIGVudHJ5IHRoZSBwbGFpbiBtb2RlIGJpdHMgZG9uJ3Qgc2hvdyAtLSBpdCB3b3VsZCByZW5kZXIgYXMKIyBgZHJ3eHIteC0tLStgIGhlcmUuIFdlIHJlamVjdCBhbnkgYCtgLW1hcmtlZCBtb2RlIG91dHJpZ2h0IHJhdGhlciB0aGFuCiMgc2hlbGxpbmcgb3V0IHRvIGBnZXRmYWNsYCB0byBpbnNwZWN0IHdoaWNoIGdyYW50czogdGhhdCBiaW5hcnkgaXNuJ3QKIyBndWFyYW50ZWVkIGluc3RhbGxlZCBvbiBldmVyeSB0YXJnZXQgKG1pbmltYWwgY29udGFpbmVyL2VtYmVkZGVkIGltYWdlcyBpbgojIHBhcnRpY3VsYXIpLCBhbmQgYSBtaXNzaW5nLWJpbmFyeSBmYWlsdXJlIGhlcmUgbXVzdCBub3Qgc2lsZW50bHkgZmFsbAojIHRocm91Z2ggdG8gYSB3b3JzZSBkZWZhdWx0LiBUaGlzIGlzIGNvYXJzZXIgdGhhbiBzdHJpY3RseSBuZWNlc3NhcnkgLS0gYQojIGRpcmVjdG9yeSB3aXRoIG9ubHkgYSByZXN0cmljdGl2ZSBBQ0wgaXMgcmVqZWN0ZWQgdG9vIC0tIGJ1dCBhIGZhbHNlCiMgbmVnYXRpdmUgb24gdGhpcyBjaGVjayBpcyB0aGUgQ1dFLTczMiBEb1M7IGEgZmFsc2UgcG9zaXRpdmUganVzdCBtZWFucyB0aGUKIyBjYW5kaWRhdGUgbG9vcCBkcmFpbnMgdHdpY2UsIHdoaWNoIHRoZSBzY3JpcHQgYWxyZWFkeSB0b2xlcmF0ZXMuIElmIGEKIyBwbGF0Zm9ybSBpcyBrbm93biB0byBzZXQgZGVmYXVsdCBBQ0xzIG9uIFJ1bnRpbWVEaXJlY3RvcnksIHRoZSBkdXJhYmxlIGZpeAojIGlzIHN0aWxsIGF0IHRoZSBpbnN0YWxsZXIvc3lzdGVtZC11bml0IGxldmVsLCBub3QgZGV0ZWN0ZWQgaGVyZS4Kc3RhbXBfbW9kZV9pc19wcml2YXRlKCkgewogICAgY2FzZSAiJDEiIGluCiAgICAgICAgIyBkcnd4ci14LS0tOiBjaGFycyA1LTcgYXJlIHRoZSBncm91cCBiaXRzLCA4LTEwIHRoZSBvdGhlciBiaXRzLgogICAgICAgID8/Pz8/dyp8Pz8/Pz8/Pz93KikgcmV0dXJuIDEgOzsKICAgICAgICAjIHRyYWlsaW5nICcrJyBtYXJrcyBhIFBPU0lYIEFDTCBvbiB0aGUgZW50cnkgLS0gc2VlIGNvbW1lbnQgYWJvdmUuCiAgICAgICAgKispIHJldHVybiAxIDs7CiAgICBlc2FjCiAgICByZXR1cm4gMAp9CgpzdGFtcF9kaXJfaXNfcHJpdmF0ZSgpIHsKICAgIFsgLWQgIiQxIiBdICYmIFsgLXcgIiQxIiBdIHx8IHJldHVybiAxCiAgICBzdGFtcF9tb2RlX2lzX3ByaXZhdGUgIiQobHMgLWxkICIkMSIgMj4vZGV2L251bGwgfCBhd2sgJ3twcmludCAkMX0nKSIKfQoKIyBzeXN0ZW1kIGhhbmRzIG92ZXIgYSBjb2xvbi1zZXBhcmF0ZWQgbGlzdCB3aGVuIHNldmVyYWwgUnVudGltZURpcmVjdG9yeT0gYXJlCiMgZGVjbGFyZWQ7IG91cnMgaXMgYSBzaW5nbGUgZW50cnksIGJ1dCB0YWtlIHRoZSBmaXJzdCBkZWZlbnNpdmVseS4KU1RBTVBfRklMRT0iIgpmb3Igc3RhbXBfZGlyIGluIFwKICAgICIke1JVTlRJTUVfRElSRUNUT1JZJSU6Kn0iIFwKICAgIC9ydW4vdGFvcyBcCiAgICAiJHtUQU9TX0lOU1RBTExfRElSOi0kSE9NRS90aW55YWdlbnRvc30vZGF0YSIgXAogICAgIiQoZGlybmFtZSAiJDAiKS8uLi9kYXRhIgpkbwogICAgaWYgWyAtbiAiJHN0YW1wX2RpciIgXSAmJiBzdGFtcF9kaXJfaXNfcHJpdmF0ZSAiJHN0YW1wX2RpciI7IHRoZW4KICAgICAgICBTVEFNUF9GSUxFPSIkc3RhbXBfZGlyL3ByZXBhcmUtc2h1dGRvd24uc3RhbXAiCiAgICAgICAgYnJlYWsKICAgIGZpCmRvbmUKCiMgT25seSBkcmFpbiBvbiBhIHJlYWwgc3lzdGVtIHNodXRkb3duL3JlYm9vdC9oYWx0L3Bvd2Vyb2ZmL2tleGVjLiBzeXN0ZW1kCiMgcXVldWVzIGEgc2h1dGRvd24udGFyZ2V0L3JlYm9vdC50YXJnZXQvaGFsdC50YXJnZXQvcG93ZXJvZmYudGFyZ2V0L2tleGVjLnRhcmdldAojIGpvYiB3aGlsZSBvbmUgaXMgaW4gcHJvZ3Jlc3MsIHNvIGEgY29udHJvbGxlciByZXN0YXJ0IChgc3lzdGVtY3RsIHJlc3RhcnRgLAojIHRoZSBpbi1hcHAgUmVzdGFydCBidXR0b24sIGFuIHVwZGF0ZSByZXN0YXJ0KSB3aGljaCBoYXMgbm8gc3VjaCBqb2IgbXVzdCBOT1QKIyBkcmFpbjogYWdlbnRzIGtlZXAgdGhlaXIgd29yayBhY3Jvc3MgYW4gdXBkYXRlLiB0YW9zLXByZS1zaHV0ZG93bi5zZXJ2aWNlCiMgcmVtYWlucyB0aGUgc2luZ2xlIGRyYWluIGVudHJ5IHBvaW50IGZvciByZWFsIHJlYm9vdHMgKHNlZSBzeXN0ZW1kL3Rhb3MtcHJlLXNodXRkb3duLnNlcnZpY2UpLgojIFdoZW4gc3lzdGVtZCBpcyB1bmF2YWlsYWJsZSBvciB0aGUgcXVlcnkgZmFpbHMgd2UgZHJhaW4gYW55d2F5LCBwcmVzZXJ2aW5nIHRoZQojIHByZS1maXggYmVoYXZpb3VyIGZvciBuby1zeXN0ZW1kIGluc3RhbGxzIGFuZCBuZXZlciBzaWxlbnRseSBzdXBwcmVzc2luZyB0aGUgZHJhaW4uCnNodXRkb3duX3F1ZXVlZCgpIHsKICAgIGxvY2FsIGpvYnMKICAgIGNvbW1hbmQgLXYgc3lzdGVtY3RsID4vZGV2L251bGwgMj4mMSB8fCByZXR1cm4gMAogICAgam9icz0kKHN5c3RlbWN0bCBsaXN0LWpvYnMgLS1uby1wYWdlciAtLW5vLWxlZ2VuZCAyPi9kZXYvbnVsbCkgfHwgcmV0dXJuIDAKICAgIHByaW50ZiAnJXNcbicgIiRqb2JzIiB8IGdyZXAgLXFFICdcYihzaHV0ZG93bnxyZWJvb3R8aGFsdHxwb3dlcm9mZnxrZXhlYylcLnRhcmdldFxiJwp9CgppZiAhIHNodXRkb3duX3F1ZXVlZDsgdGhlbgogICAgZXhpdCAwCmZpCgppZiBbIC1uICIkU1RBTVBfRklMRSIgXSAmJiBbIC1yICIkU1RBTVBfRklMRSIgXTsgdGhlbgogICAgIyBUaGUgc3RhbXAgY2FycmllcyBpdHMgb3duIGVwb2NoLiBgc3RhdCAtYyAlWWAgaXMgR05VLW9ubHk6IG9uIG1hY09TL0JTRCBpdAogICAgIyBlcnJvcnMgb3V0LCB0aGUgYHx8IGVjaG8gMGAgdGhlbiBtYWRlIGV2ZXJ5IHN0YW1wIGxvb2sgYW5jaWVudCwgYW5kIHRoZQogICAgIyBkZWR1cGUgbmV2ZXIgZmlyZWQgYXQgYWxsLgogICAgc3RhbXBfZXBvY2g9JChoZWFkIC1uIDEgIiRTVEFNUF9GSUxFIiAyPi9kZXYvbnVsbCkKICAgIGNhc2UgIiRzdGFtcF9lcG9jaCIgaW4KICAgICAgICAnJyB8ICpbITAtOV0qKSBzdGFtcF9lcG9jaD0wIDs7CiAgICBlc2FjCiAgICAjIEEgZnV0dXJlLWRhdGVkIGVwb2NoIChSVEMtbGVzcyBQaXMgcm91dGluZWx5IHN0ZXAgdGhlIGNsb2NrIGZvcndhcmQgYnkKICAgICMgbWludXRlcyB0byBob3VycyBvbiB0aGUgZmlyc3QgTlRQIHN5bmMgYWZ0ZXIgYSBwb3dlciBjdXQpIG11c3Qgbm90CiAgICAjIGRlZHVwZSBpbmRlZmluaXRlbHk6IHdpdGhvdXQgdGhlIGxvd2VyIGJvdW5kLCBhIG5lZ2F0aXZlIHN0YW1wX2FnZSBpcwogICAgIyBhbHdheXMgIi1sdCA2MCIgYW5kIHRoZSBkcmFpbiBzdGF5cyBzdXBwcmVzc2VkIHVudGlsIHRoZSB3YWxsIGNsb2NrCiAgICAjIGNhdGNoZXMgdXAgdG8gc3RhbXBfZXBvY2ggKyA2MCAtLSBvbiB0aGUgZXhhY3QgZmFpbHVyZSBtb2RlIHRoaXMgZGVkdXBlCiAgICAjIGV4aXN0cyB0byBwcmV2ZW50LgogICAgc3RhbXBfYWdlPSQoKCAkKGRhdGUgKyVzKSAtIHN0YW1wX2Vwb2NoICkpCiAgICBpZiBbICIkc3RhbXBfYWdlIiAtZ2UgMCBdICYmIFsgIiRzdGFtcF9hZ2UiIC1sdCA2MCBdOyB0aGVuCiAgICAgICAgZXhpdCAwCiAgICBmaQpmaQoKaWYgY3VybCAtZnNTIC1YIFBPU1QgLS1tYXgtdGltZSAyNSAiaHR0cDovL2xvY2FsaG9zdDoke1RBT1NfUE9SVDotNjk2OX0vYXBpL3N5c3RlbS9wcmVwYXJlLXNodXRkb3duIjsgdGhlbgogICAgIyBPbmx5IGEgc3VjY2Vzc2Z1bCBwcmVwYXJlIGVhcm5zIHRoZSBkZWR1cGUgc3RhbXA7IGEgZmFpbGVkIGF0dGVtcHQgbXVzdAogICAgIyBub3QgbGV0IHRoZSBuZXh0IGludm9jYXRpb24gc2tpcCBkcmFpbmluZy4KICAgIGlmIFsgLW4gIiRTVEFNUF9GSUxFIiBdOyB0aGVuCiAgICAgICAgKHVtYXNrIDA3NzsgZGF0ZSArJXMgPiAiJFNUQU1QX0ZJTEUiKSAyPi9kZXYvbnVsbCB8fCB0cnVlCiAgICBmaQpmaQpleGl0IDAK"

stop_script_body() { printf '%s' "$STOP_SCRIPT_B64" | base64 -d; }

# Derive the no-drain drop-in from the unit's ExecStop lines. Mirrors
# _dropin_text in tinyagentos/routes/settings.py: clear our ExecStop, put back
# every other ExecStop the operator added (an empty ExecStop= clears them all).
# Prints the drop-in text, or nothing when the unit has no ExecStop of ours.
dropin_for_unit() {
    local unit="$1"
    [[ -f "$unit" ]] || return 0
    python3 -I - "$unit" "$STOP_SCRIPT_NAME" <<'PY'
import re, sys
unit_path, stop_name = sys.argv[1], sys.argv[2]
text = open(unit_path, encoding="utf-8", errors="replace").read()
mine, others = [], []
# A line that ends in a backslash goes on (comment lines in between are skipped
# by systemd); keep such a command whole. Same pattern as in routes/settings.py.
for m in re.finditer(r"(?m)^[ \t]*ExecStop=((?:.*\\\n(?:[ \t]*[#;].*\n)*)*.*)$", text):
    command = m.group(1).strip()
    (mine if stop_name in command else others).append(command)
if not mine:
    sys.exit(0)
lines = ["[Service]", "ExecStop="] + [f"ExecStop={c}" for c in others]
out = ("# Written by the taOS updater: a controller restart must not drain the agents.\n"
       "# Delete this file to restore the old behaviour.\n" + "\n".join(lines) + "\n")
sys.stdout.write(out)
PY
}

# Write content to dest atomically (temp + rename). The content always ends
# with a newline (the stop script and the drop-in both do), so printf '%s\n'
# reproduces it byte-for-byte; printf '%s' would drop the final newline.
write_file() {
    local dest="$1" content="$2" mode="$3"
    local tmp
    tmp="$(mktemp "$(dirname "$dest")/.$STOP_SCRIPT_NAME.XXXXXX")"
    printf '%s\n' "$content" > "$tmp"
    chmod "$mode" "$tmp"
    mv -f "$tmp" "$dest"
}

# The backup names this step writes, and nothing else: a rollback must only
# ever put back what THIS run backed up, never a leftover of an older one.
backup_names() {
    printf '%s\n' \
        "$STOP_SCRIPT_NAME.bak" "$STOP_SCRIPT_NAME.absent" \
        "$DROPIN_NAME.bak" "$DROPIN_NAME.absent"
}

# Start each apply from an empty backup dir (only the four names above), so a
# rollback of this run cannot restore a .bak an older run left behind.
reset_backups() {
    rm -rf "$BACKUP_DIR"
    mkdir -p "$BACKUP_DIR"
    chmod 700 "$BACKUP_DIR"
}

# Backup an existing file before replacing it; record absence for rollback.
backup_existing() {
    local dest="$1"
    if [[ -f "$dest" ]]; then
        # Named .bak only when the copy is whole: rollback trusts that name.
        local bak="$BACKUP_DIR/$(basename "$dest").bak"
        cp -p "$dest" "$bak.part"
        mv -f "$bak.part" "$bak"
    else
        : > "$BACKUP_DIR/$(basename "$dest").absent"
    fi
}

# System scope: the unit and stop script under $ROOT (production: /).
system_unit="$ROOT/etc/systemd/system/tinyagentos.service"
system_script="$ROOT/usr/local/bin/$STOP_SCRIPT_NAME"
system_dropin_dir="$ROOT/etc/systemd/system/tinyagentos.service.d"

# 0 when the scope's artifacts are already current: the stop script matches the
# embedded body, and the drop-in matches the derivation. A drop-in that is no
# longer needed (the unit has no stop line of ours) but is still installed is
# NOT current: apply retires it, so check must ask for it too.
scope_current() {
    local unit="$1" script="$2" dropin_dir="$3"
    [[ -n "$unit" && -f "$unit" ]] || return 1   # no unit of ours: nothing to do
    local want_script
    want_script="$(stop_script_body)"
    if [[ -f "$script" ]]; then
        [[ "$(cat "$script")" == "$want_script" ]] || return 1
    else
        return 1
    fi
    local want_dropin
    want_dropin="$(dropin_for_unit "$unit")"
    local dropin="$dropin_dir/$DROPIN_NAME"
    if [[ -n "$want_dropin" ]]; then
        [[ -f "$dropin" && "$(cat "$dropin")" == "$want_dropin" ]] || return 1
    elif [[ -f "$dropin" ]]; then
        return 1   # stale drop-in: the unit has no stop line of ours any more
    fi
    return 0
}

check() {
    # Nothing installed at all (fresh tree): nothing to refresh, succeed.
    if [[ ! -f "$system_unit" ]]; then
        say "no installed unit found; nothing to refresh"
        return 0
    fi
    if scope_current "$system_unit" "$system_script" "$system_dropin_dir"; then
        say "stop artifacts already current"
        return 0
    fi
    say "system scope is not current"
    return 1
}

refresh_scope() {
    local unit="$1" script="$2" dropin_dir="$3"
    [[ -f "$unit" ]] || return 0
    local dropin="$dropin_dir/$DROPIN_NAME"
    local want_script want_dropin changed=0
    want_script="$(stop_script_body)"
    want_dropin="$(dropin_for_unit "$unit")"

    # The stop script.
    if [[ ! -f "$script" || "$(cat "$script")" != "$want_script" ]]; then
        backup_existing "$script"
        mkdir -p "$(dirname "$script")"
        write_file "$script" "$want_script" 0755
        say "refreshed the stop script $script"
        changed=1
    fi

    # The drop-in: written when the unit has our ExecStop, retired when it no
    # longer does.
    if [[ -n "$want_dropin" ]]; then
        if [[ ! -f "$dropin" || "$(cat "$dropin")" != "$want_dropin" ]]; then
            backup_existing "$dropin"
            mkdir -p "$dropin_dir"
            write_file "$dropin" "$want_dropin" 0644
            say "refreshed the drop-in $dropin"
            changed=1
        fi
    elif [[ -f "$dropin" ]]; then
        # The unit no longer has our ExecStop: retire our drop-in so it does
        # not keep clearing an ExecStop that is no longer there.
        backup_existing "$dropin"
        rm -f "$dropin"
        say "retired the drop-in $dropin (the unit has no stop script line)"
        changed=1
    fi

    # systemd re-reads its files, but only when something was written or
    # removed (what the maint README promises).
    if (( changed )); then
        # Without it systemd keeps the old drop-in: fail, so the runner rolls back.
        systemctl daemon-reload || { say "systemctl daemon-reload failed"; return 1; }
    fi
}

apply() {
    reset_backups
    if [[ -f "$system_unit" ]]; then
        refresh_scope "$system_unit" "$system_script" "$system_dropin_dir"
    else
        say "no installed unit found; nothing to refresh"
    fi
}

verify() {
    if [[ -f "$system_unit" ]] && scope_current "$system_unit" "$system_script" "$system_dropin_dir"; then
        say "stop artifacts verified current"
        return 0
    fi
    say "stop artifacts are not current"
    return 1
}

rollback() {
    # Restore the previous stop script and drop-in, or remove what we created.
    # Only the four names this step's own backups carry (reset_backups emptied
    # the dir at apply), so an older run's leftovers are never put back.
    local dest base dropin changed=0
    for dest in "$system_script"; do
        [[ -n "$dest" ]] || continue
        base="$(basename "$dest")"
        if [[ -f "$BACKUP_DIR/$base.bak" ]]; then
            cp -p "$BACKUP_DIR/$base.bak" "$dest"
            changed=1
        elif [[ -f "$BACKUP_DIR/$base.absent" ]]; then
            rm -f "$dest"
            changed=1
        fi
    done
    for dropin in "$system_dropin_dir/$DROPIN_NAME"; do
        [[ -n "$dropin" ]] || continue
        base="$(basename "$dropin")"
        if [[ -f "$BACKUP_DIR/$base.bak" ]]; then
            cp -p "$BACKUP_DIR/$base.bak" "$dropin"
            changed=1
        elif [[ -f "$BACKUP_DIR/$base.absent" ]]; then
            rm -f "$dropin"
            changed=1
        fi
    done
    if (( changed )); then
        systemctl daemon-reload || true
    fi
}

case "${1:-}" in
    check) check ;;
    apply) apply ;;
    verify) verify ;;
    rollback) rollback ;;
    *) echo "usage: $0 check|apply|verify|rollback" >&2; exit 64 ;;
esac
