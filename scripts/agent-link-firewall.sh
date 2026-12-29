#!/usr/bin/env bash
# Let agents reach the controller over the agents' bridge through a firewall
# that is already ON. Opens exactly the two inner ports, on that card only.
# It never turns a firewall on and never touches other rules.
#
# usage: agent-link-firewall.sh <taOS install dir>
set -u
install_dir="${1:?usage: agent-link-firewall.sh <install dir>}"
PATH="$PATH:/usr/sbin:/sbin"

log()  { echo "[agent-link] $*"; }
warn() { echo "[agent-link] warning: $*" >&2; }

sudo_cmd=()
[[ "$(id -u)" != "0" ]] && sudo_cmd=(sudo -n)
as_root() { "${sudo_cmd[@]}" "$@"; }

ufw_on=0
firewalld_on=0
command -v ufw >/dev/null 2>&1 && as_root ufw status 2>/dev/null | grep -q '^Status: active' && ufw_on=1
command -v firewall-cmd >/dev/null 2>&1 && as_root firewall-cmd --state >/dev/null 2>&1 && firewalld_on=1
if (( ! ufw_on && ! firewalld_on )); then
    log "no firewall is active: nothing to open for agents"
    exit 0
fi

# The bridge is asked for as the user the controller runs as: its Incus project
# is the one agents are created in.
ask=("$install_dir/.venv/bin/python" -m tinyagentos.agent_link.bridge)
if [[ "$(id -u)" == "0" ]] && id -u taos >/dev/null 2>&1; then
    ask=(sudo -H -u taos "${ask[@]}")
fi
if ! bridges=$(cd "$install_dir" && "${ask[@]}") || [[ -z "$bridges" ]]; then
    warn "could not find the agents' bridge, so no firewall rule was added."
    warn "  once Incus answers, run: bash $install_dir/scripts/agent-link-firewall.sh $install_dir"
    exit 0
fi

while read -r card llm_port ctl_port; do
    [[ "$card" =~ ^[A-Za-z0-9_.-]+$ ]] || continue
    for port in "$llm_port" "$ctl_port"; do
        [[ "$port" =~ ^[0-9]+$ ]] && (( port > 0 )) || continue
        if (( ufw_on )); then
            if as_root ufw allow in on "$card" to any port "$port" proto tcp comment 'taOS agent link' >/dev/null; then
                log "ufw: agents on $card may reach port $port"
            else
                warn "ufw: could not allow port $port on $card"
            fi
        fi
        if (( firewalld_on )); then
            # A rule on the bridge's own address: it opens nothing anywhere
            # else, and the card stays in the zone it is in.
            address=$(ip -4 -o addr show dev "$card" | awk '{print $4; exit}' | cut -d/ -f1)
            [[ -n "$address" ]] || { warn "firewalld: $card has no address"; continue; }
            zone=$(as_root firewall-cmd --get-zone-of-interface="$card" 2>/dev/null) \
                || zone=$(as_root firewall-cmd --get-default-zone)
            rule="rule family=\"ipv4\" destination address=\"$address\" port port=\"$port\" protocol=\"tcp\" accept"
            if as_root firewall-cmd --permanent --zone="$zone" --add-rich-rule="$rule" >/dev/null \
                && as_root firewall-cmd --zone="$zone" --add-rich-rule="$rule" >/dev/null; then
                log "firewalld: agents on $card may reach $address port $port"
            else
                warn "firewalld: could not allow port $port on $card"
            fi
        fi
    done
done <<< "$bridges"
