"""Give a restored agent its new credentials.

Removing an agent revokes its local token and its model key, Restore mints new
ones and puts them into the container's settings. The agent does not read those:
its installer wrote the old values into the systemd units, into the environment
files the units name and, for some, into a settings file of the framework. Until they are replaced there, taOS answers
the agent with ``401`` for good.
"""
from __future__ import annotations

import asyncio
import logging
from weakref import WeakValueDictionary

logger = logging.getLogger(__name__)

# ``incus exec`` hands the container's settings over as environment variables,
# so no secret stands on a command line of this machine. Only our own values
# are replaced: a model key the owner put there, or a stand-in for one of the
# owner's secrets (``sk-taos-secret-``), stays.
#
# The units to restart are noted first: cut off before the restart, a second
# run finds nothing left to replace but still has to restart them. The note is
# in /run, because a restart of the container does the same.
#
# ``swap`` is called in conditions, where the shell ignores ``set -e``: every
# command that writes ends the script itself when it fails. Otherwise the agent
# would be listed as running with its old credentials.
REFRESH = r"""
set -eu
R="${TAOS_TEST_ROOT:-}"; note="$R/run/taos-new-credentials"
command -v systemctl >/dev/null 2>&1 || exit 0
fail() { echo "could not write $1"; exit 1; }
plain() { case "$1" in ''|*[!A-Za-z0-9_-]*) return 1;; esac; }
swap() {
    [ -f "$1" ] || return 1
    set -- "$1" "$1.taos-new"
    cp -p "$1" "$2" || fail "$2"
    if plain "${TAOS_LOCAL_TOKEN:-}"; then
        sed -i -E "s/^((Environment=|export )?\"?TAOS_LOCAL_TOKEN=\"?)[A-Za-z0-9_-]*/\1$TAOS_LOCAL_TOKEN/" "$2" || fail "$2"
    fi
    if plain "${LITELLM_API_KEY:-}"; then
        sed -i -E -e 's/sk-taos-secret-/<secret>/g' \
            -e "s/sk-taos(gw)?-[A-Za-z0-9_-]+/$LITELLM_API_KEY/g" -e 's/<secret>/sk-taos-secret-/g' "$2" || fail "$2"
    fi
    if cmp -s "$1" "$2"; then rm -f "$2"; return 1; fi
    # First the note, with the name of a file that other units may share.
    printf '%s\n' "$unit" ${shared:+"file $shared"} >> "$note" || fail "$note"
    mv "$2" "$1" || fail "$1"
}
mkdir -p "$R/run"
for file in "$R"/etc/systemd/system/*.service; do
    if [ ! -f "$file" ] || [ -L "$file" ]; then continue; fi
    unit="${file##*/}"
    for env in $(sed -nE 's/^EnvironmentFile=-?//p' "$file"); do
        # Two units can share a file: the second finds it done already.
        shared="$env"
        if ! swap "$R$env" && grep -qxF "file $env" "$note" 2>/dev/null; then
            echo "$unit" >> "$note" || fail "$note"
        fi
    done
    shared=""
    # Frameworks that hold the model key in settings of their own.
    case "$unit" in
        hermes-gateway.service) swap "$R/root/.hermes/config.yaml" || true;;
        nanobot-api.service) swap "$R/root/.nanobot/config.json" || true;;
    esac
    swap "$file" || true
done
[ -s "$note" ] || exit 0
tries=0
until systemctl daemon-reload 2>/dev/null; do
    tries=$((tries + 1)); [ "$tries" -lt 60 ] || { echo "systemd does not answer"; exit 1; }
    sleep 1
done
for unit in $(grep '\.service$' "$note" | sort -u); do
    if systemctl is-enabled --quiet "$unit" || systemctl is-active --quiet "$unit"; then
        systemctl restart "$unit"
    fi
done
rm -f "$note"
"""


async def refresh_credentials(container: str) -> str | None:
    """Put the values of the container's settings where its services read them,
    and restart those services. May be repeated. Returns what went wrong."""
    from tinyagentos.containers import exec_in_container

    try:
        code, output = await exec_in_container(container, ["sh", "-c", REFRESH], timeout=180)
        problem = None if code == 0 else (str(output).strip()[-300:] or f"exit code {code}")
    except Exception as exc:  # noqa: BLE001 - reported to the caller
        problem = str(exc) or type(exc).__name__
    if problem is None:
        return None
    logger.warning("restore: %s did not get its new credentials: %s", container, problem)
    return (
        "The agent is restored, but could not be given its new credentials and "
        f"does not answer yet. Start it again to repeat this: {problem}"
    )


# One refresh per container at a time: two would share its temporary files.
_refreshing: WeakValueDictionary[str, asyncio.Lock] = WeakValueDictionary()


async def bring_up(agent: dict | None, container: str) -> str | None:
    """The container of *agent* runs. If Restore left it ``stopped``, give it
    its credentials and list it as ``running``.

    Only Restore writes ``stopped``. While it stands, chat answers "is not
    running" and the heartbeat passes the agent by. It stays when this fails,
    so that Start and the next start of taOS try again.
    """
    if agent is None:
        return None
    lock = _refreshing.setdefault(container, asyncio.Lock())
    async with lock:
        # Looked at inside: the one before may have done it.
        if agent.get("status") != "stopped":
            return None
        problem = await refresh_credentials(container)
        if problem is None:
            agent["status"] = "running"
        return problem


_starting: WeakValueDictionary[str, asyncio.Lock] = WeakValueDictionary()


def restore_start(record: dict) -> asyncio.Lock:
    """Held while Restore looks whether it may start the container of *record*
    and starts it."""
    return _starting.setdefault(str(record.get("archive_id")), asyncio.Lock())


async def owner_stops(config, names: list[str]) -> None:
    """Call before the owner's Stop of the agents *names*. What is left of a
    Restore does not start them any more; a start that is under way is waited
    for, so that the Stop comes after it."""
    from tinyagentos.agent_names import RESTORE_UNFINISHED
    from tinyagentos.config import save_config_locked

    records = [a.get(RESTORE_UNFINISHED) for a in config.agents if a["name"] in names]
    waiting = [r for r in records if r and not r.get("started")]
    if not waiting:
        return
    for record in waiting:
        async with restore_start(record):
            record["started"] = True
    try:
        await save_config_locked(config, config.config_path)
    except Exception as exc:  # noqa: BLE001 - the Stop itself must go on
        logger.warning("restore: could not save that the owner stopped %s: %s", ", ".join(names), exc)


async def runs_unfinished(config, name: str) -> bool:
    """Does the container of *name* run already, listed as ``stopped``? Then
    Start has to finish the Restore; incus only says "already running"."""
    from tinyagentos.containers import kept

    if not any(a["name"] == name and a.get("status") == "stopped" for a in config.agents):
        return False
    found = await kept.lookup([f"taos-agent-{name}"])
    return isinstance(found, kept.Found) and found.status == "Running"


async def after_start(config, names: list[str], *, unpause: bool = False) -> dict[str, str]:
    """The containers of the agents *names* were started by the owner: finish
    what Restore could not, and save. Returns the warnings by agent name."""
    from tinyagentos.agent_names import RESTORE_UNFINISHED
    from tinyagentos.config import save_config_locked

    warnings, changed = {}, False
    for agent in [a for a in config.agents if a["name"] in names]:
        before = agent.get("status"), agent.get("paused")
        if warning := await bring_up(agent, f"taos-agent-{agent['name']}"):
            warnings[agent["name"]] = warning
        if unpause and agent.get("paused"):
            agent["paused"] = False
        # The owner started it. What else is left of a Restore must not start it
        # again later, when the owner may have switched it off.
        record = agent.get(RESTORE_UNFINISHED)
        if record and not record.get("started"):
            record["started"] = changed = True
        changed = changed or before != (agent.get("status"), agent.get("paused"))
    if changed:
        await save_config_locked(config, config.config_path)
    return warnings


async def after_bulk_start(config, results: dict[str, dict]) -> dict[str, dict]:
    """:func:`after_start` for "Start all": its *results* by name, with what is noted."""
    for name, result in results.items():
        if not result["success"] and await runs_unfinished(config, name):
            results[name] = {"success": True}
    started = [name for name, result in results.items() if result["success"]]
    for name, warning in (await after_start(config, started)).items():
        results[name]["warning"] = warning
    return results
