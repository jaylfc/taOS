"""Incus subid preflight: does /etc/subuid + /etc/subgid grant root the range
that ``raw.idmap "both <uid> 0"`` needs?

newuidmap refuses a mapping the subid files do not permit, which leaves the
container stuck starting and the deploy reporting the opaque "Instance is not
running". Parsing the files here lets the deployer fail fast with a clear
one-line fix instead of waiting ~34s for the timeout.

These helpers live in their own module so the deployer's size ratchet is not
the only place this logic can be read and tested; ``tinyagentos.deployer``
re-exports ``_idmap_subid_range_ok`` so existing import/patch sites keep
working.
"""

from __future__ import annotations


def _subid_file_covers(lines, uid: int) -> bool:
    """Return True when any ``root:<start>:<count>`` line covers ``uid``."""
    for line in lines:
        line = line.strip()
        if not line or not line.startswith("root:"):
            continue
        parts = line.split(":")
        if len(parts) != 3:
            continue
        try:
            start = int(parts[1])
            count = int(parts[2])
        except ValueError:
            continue
        if count < 1:
            continue
        if start <= uid < start + count:
            return True
    return False


def _idmap_subid_range_ok(
    uid: int,
    *,
    subuid_path: str = "/etc/subuid",
    subgid_path: str = "/etc/subgid",
) -> bool:
    """True when /etc/subuid and /etc/subgid both grant root a range covering
    ``uid`` for ``raw.idmap "both <uid> 0"``.

    Accepts the exact single-id line ``root:<uid>:1`` and any covering
    ``root:<start>:<count>`` range. Malformed lines are ignored; a missing
    file is not ok.
    """
    for path in (subuid_path, subgid_path):
        try:
            with open(path, encoding="ascii") as fh:
                if not _subid_file_covers(fh, uid):
                    return False
        except FileNotFoundError:
            return False
    return True


def _idmap_blocked_message(uid: int) -> str:
    """The clear one-line fix the deployer returns when the subid range is missing."""
    return (
        f"Agent deploy blocked: incus maps container root to host UID "
        f"{uid} (raw.idmap 'both {uid} 0') so the trace bind-mount is "
        f"writable, but /etc/subuid and /etc/subgid do not grant root the "
        f"range root:{uid}:1, so newuidmap refuses the mapping and the "
        f"container never starts. Fix: add one line to each file -- "
        f"root:{uid}:1 -- then 'sudo systemctl restart incus' and redeploy."
    )


def idmap_preflight_error(
    remote: str | None,
    uid: int,
    range_ok,
) -> str | None:
    """Return the block message when a LOCAL non-root deploy lacks the subid
    range, else ``None`` (proceed).

    ``range_ok`` is the deployer's ``_idmap_subid_range_ok`` (a one-arg callable
    taking the uid), so the deployer's existing patch point on
    ``tinyagentos.deployer._idmap_subid_range_ok`` keeps working: the deployer
    passes its own (possibly stubbed) function in. A root controller maps
    uid 0 -> 0 and needs no subid range, and a remote deploy has no local
    subid files to check, so both skip the guard.
    """
    if remote or uid == 0:
        return None
    if not range_ok(uid):
        return _idmap_blocked_message(uid)
    return None


def hermes_pin_env(framework: str | None, hermes_tag: str | None, hermes_commit: str | None) -> dict[str, str]:
    """The HERMES_TAG / HERMES_COMMIT env passthrough for a Hermes profile import.

    When the agent config carries a framework version (a Hermes profile import
    asking for the exact version the profile came from), install that exact
    Hermes instead of the default pin. install_hermes.sh reads HERMES_TAG /
    HERMES_COMMIT from the container env, falling back to its built-in default
    pin when unset. Empty for any other framework or when no pin is set.
    """
    if framework != "hermes":
        return {}
    env: dict[str, str] = {}
    if hermes_tag:
        env["HERMES_TAG"] = hermes_tag
    if hermes_commit:
        env["HERMES_COMMIT"] = hermes_commit
    return env