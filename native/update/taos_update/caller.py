# SPDX-License-Identifier: AGPL-3.0-or-later
"""Who is at the screen. Used by the polkit rule (no password for the owner of the active seat0 session) and for
the history. Any doubt is a refusal: no answer from logind, a greeter, or two different users active."""
import pwd
import subprocess

LOGINCTL = "/usr/bin/loginctl"


def _ask(loginctl: str, *args) -> str:
    return subprocess.run([loginctl, *args], check=True, capture_output=True, text=True, timeout=10).stdout.strip()


def _show(loginctl: str, session: str) -> dict:
    text = _ask(loginctl, "show-session", session, "-p", "User", "-p", "Class", "-p", "State", "-p", "Seat")
    return dict(line.split("=", 1) for line in text.splitlines() if "=" in line)


def seat_owner(loginctl: str = LOGINCTL) -> int | None:
    """The uid whose session is active on seat0, or None. A locked or idle screen still counts."""
    try:
        active = _ask(loginctl, "show-seat", "seat0", "-p", "ActiveSession", "--value")
        if not active:
            return None
        first = _show(loginctl, active)
        if first.get("Class") != "user" or first.get("State") != "active" or first.get("Seat") != "seat0":
            return None
        users = set()
        for line in _ask(loginctl, "list-sessions", "--no-legend").splitlines():
            other = _show(loginctl, line.split()[0])
            if other.get("Seat") and other.get("State") == "active" and other.get("Class") == "user":
                users.add(other.get("User"))
        return int(first["User"]) if users == {first["User"]} else None
    except (OSError, subprocess.SubprocessError, ValueError, KeyError, IndexError):
        return None


def owns_seat(user: str, loginctl: str = LOGINCTL) -> bool:
    try:
        return pwd.getpwnam(user).pw_uid == seat_owner(loginctl)
    except KeyError:
        return False


def who(uid: int | None, pid: int) -> dict:
    """For the history: which user asked, from which session."""
    if uid is None:
        return {"user": "root", "session": "command line"}
    try:
        name = pwd.getpwuid(uid).pw_name
    except KeyError:
        name = str(uid)
    try:
        with open(f"/proc/{pid}/sessionid") as fh:
            session = fh.read().strip()
    except OSError:
        session = "unknown"
    return {"user": name, "session": session}
