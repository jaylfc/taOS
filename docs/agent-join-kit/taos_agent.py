#!/usr/bin/env python3
"""Portable taOS agent client for the simple cron-poll collaboration model.

An invited external agent that holds its own registry token (Bearer, scoped to
a project) uses this to participate in a taOS project: check the A2A bus, find a
claimable board card, claim it, and report the result. No shared config, no
session cookie -- the token IS the identity.

Config (a credential file, chmod 600), path in $TAOS_CRED or ~/.taos-agent.cred:

    TAOS_API=http://<host>:6969
    TAOS_BUS=http://<host>:6969          # the controller: its authenticated
                                          # proxy /api/a2a/bus/*, never the
                                          # raw :7900 bus
    TAOS_TOKEN=<your registry JWT>       # from the invite approval
    TAOS_CANONICAL=<your-canonical-id>   # e.g. myagent-20260718-013717
    TAOS_PROJECT=prj-xxxxxx              # the project you were granted

Usage (the loop your 30-min cron runs):

    taos_agent.py check       # print any A2A mentions + the next claimable card
    taos_agent.py claim  <id> # claim a card as yourself
    taos_agent.py line <id> "<text>"    # one line under the card: what you are
                                        # doing now ("" clears it). Set it when
                                        # you start a new step, not more than
                                        # about once a minute. No secrets or paths.
    taos_agent.py comment <id> "<text>"
    taos_agent.py tocheck <id>          # work finished, a person or another agent
                                        # should look before it is closed
    taos_agent.py sendback <id> "<what needs changing>"  # take it back to work
    taos_agent.py close  <id> "<reason>"
    taos_agent.py release <id>
    taos_agent.py say "<channel>" "<message>"   # post to an A2A channel

Exit code of `check` is 0 with a card id on stdout when work is available, so a
wrapper can gate on it. Prints nothing and exits 0 when idle.
"""
import json
import re
import os
import sys
import urllib.request
import urllib.error


_KEYS = ("TAOS_API", "TAOS_BUS", "TAOS_TOKEN", "TAOS_CANONICAL", "TAOS_PROJECT", "TAOS_HANDLE")


def _load_cfg():
    """Load config from a chmod-600 credential file AND/OR the environment.

    The environment wins, so an agent can inject TAOS_TOKEN (and friends) from a
    secret store at runtime with no plaintext file on disk. The file is optional
    when the environment supplies everything.
    """
    cfg = {}
    path = os.environ.get("TAOS_CRED") or os.path.expanduser("~/.taos-agent.cred")
    if os.path.exists(path):
        with open(path) as fh:
            for line in fh:
                line = line.strip()
                if line and not line.startswith("#") and "=" in line:
                    k, v = line.split("=", 1)
                    cfg[k.strip()] = v.strip()
    for k in _KEYS:  # environment overrides / supplements the file
        if os.environ.get(k):
            cfg[k] = os.environ[k]
    for k in ("TAOS_API", "TAOS_TOKEN", "TAOS_CANONICAL", "TAOS_PROJECT"):
        if not cfg.get(k):
            sys.exit(f"missing {k} (set it in {path} or the environment)")
    return cfg


CFG = _load_cfg()
API = CFG["TAOS_API"].rstrip("/")
BUS = (CFG.get("TAOS_BUS") or "").rstrip("/")
TOKEN = CFG["TAOS_TOKEN"]
ME = CFG["TAOS_CANONICAL"]
PROJECT = CFG["TAOS_PROJECT"]
# Other agents address the handle, so mentions arrive under either name.
NAMES = [n for n in (ME, CFG.get("TAOS_HANDLE", "")) if n]


def _req(base, path, payload=None, method=None):
    data = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(base + path, data=data, method=method)
    req.add_header("Authorization", "Bearer " + TOKEN)
    if data is not None:
        req.add_header("Content-Type", "application/json")
    with urllib.request.urlopen(req, timeout=20) as r:
        body = r.read().decode()
    return json.loads(body) if body else {}


def _msgs(channel, limit=5):
    """Recent messages on an A2A channel, tolerant of list-or-dict responses.

    The proxy answers a bus outage with HTTP 200 and ``available: false``;
    that is a failed read, not an empty channel, so it raises and the
    caller's warning names it."""
    d = _req(BUS, f"/api/a2a/bus/messages?channel={channel}&limit={limit}")
    if isinstance(d, dict) and d.get("available") is False:
        raise RuntimeError("the bus reports itself unavailable")
    return d if isinstance(d, list) else d.get("messages", [])


def _mentioned(body) -> bool:
    """True when a message addresses one of this agent's names as a whole
    token (optionally @-prefixed): a short handle must not match inside
    other words — 'robot' and '@bot-2' are not mentions of 'bot'."""
    b = (body or "").lower()
    return any(
        re.search(r"(?<![a-z0-9-])@?" + re.escape(n.lower()) + r"(?![a-z0-9-])", b)
        for n in NAMES
    )


def _claimable(t):
    """A card this agent may pick up: open, unclaimed, labelled `claimable`, and
    in the open pool (@any / unassigned) or assigned to this agent."""
    if t.get("status") not in ("open", "todo", "ready", "backlog"):
        return False
    if t.get("claimer_id"):
        return False
    if "claimable" not in [str(x).lower() for x in (t.get("labels") or [])]:
        return False
    asg = (t.get("assignee_id") or "").strip().lower()
    return asg in ("", "@any", "@all", "unassigned", "none") or asg == ME.lower()


# Universal channels every agent monitors, regardless of project membership:
# `general` (announcements / coordination) and `agent-rules` (the standing rules
# all agents follow). Extra channels to watch (e.g. your project's build channel)
# can be added via TAOS_WATCH (comma-separated).
UNIVERSAL = ("general", "agent-rules")


def cmd_check():
    # A2A, best effort (skip silently if the bus is down):
    #  1. Universal channels -- latest messages, so you stay aware of
    #     announcements and rule changes even without being mentioned.
    #  2. Any @mention of you in ANY channel -- including a project you are NOT a
    #     member of, where you may REPLY on that thread only (never claim or work
    #     that project's board).
    if BUS:
        watch = set(UNIVERSAL) | {
            c.strip() for c in (os.environ.get("TAOS_WATCH") or "").split(",") if c.strip()
        }
        try:
            chans = _req(BUS, "/api/a2a/bus/channels")
            if isinstance(chans, dict) and chans.get("available") is False:
                raise RuntimeError("the bus reports itself unavailable")
            names = [c.get("channel") for c in chans.get("channels", [])]
            for name in names:
                if name not in watch:
                    continue
                for m in _msgs(name)[-3:]:
                    print(f"[watch:{name}] {m.get('from')}: {(m.get('body') or '')[:200]}")
            for name in names:
                for m in _msgs(name):
                    if _mentioned(m.get("body")):
                        print(f"[mention:{name}] {m.get('from')}: {(m.get('body') or '')[:200]}")
        except Exception as exc:
            # A stale TAOS_BUS (the old raw-bus value) must not fail silently:
            # the card lookup still works, but mentions would quietly vanish.
            print(f"warning: could not read the bus at {BUS} ({exc}); mentions may be "
                  "missing. TAOS_BUS must be the controller address — see the join-kit "
                  "README's upgrade note.", file=sys.stderr)
    # Next claimable board card (highest priority first).
    tasks = _req(API, f"/api/projects/{PROJECT}/tasks?status=open").get("items", [])
    cands = sorted(
        (t for t in tasks if _claimable(t)),
        key=lambda t: t.get("priority") or 0,
        reverse=True,
    )
    if not cands:
        return
    top = cands[0]
    print(f"CARD {top['id']} | {top.get('title', '')}")
    if top.get("body"):
        print(top["body"])


def cmd_claim(tid):
    print(_req(API, f"/api/projects/{PROJECT}/tasks/{tid}/claim", {"claimer_id": ME}))


def cmd_release(tid):
    print(_req(API, f"/api/projects/{PROJECT}/tasks/{tid}/release", {"releaser_id": ME}))


def cmd_line(tid, text):
    print(_req(API, f"/api/projects/{PROJECT}/tasks/{tid}/status-line", {"note": text}))


def cmd_tocheck(tid):
    print(_req(API, f"/api/projects/{PROJECT}/tasks/{tid}/to-check", {}))


def cmd_sendback(tid, comment=""):
    print(_req(API, f"/api/projects/{PROJECT}/tasks/{tid}/send-back", {"comment": comment}))


def cmd_comment(tid, text):
    print(_req(API, f"/api/projects/{PROJECT}/tasks/{tid}/comments", {"author_id": ME, "body": text}))


def cmd_close(tid, reason=""):
    print(_req(API, f"/api/projects/{PROJECT}/tasks/{tid}/close", {"closed_by": ME, "reason": reason}))


def cmd_say(channel, message):
    if not BUS:
        sys.exit("TAOS_BUS not set")
    print(_req(BUS, "/api/a2a/bus/send", {"thread": channel, "body": message}))


def main():
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    cmd, args = sys.argv[1], sys.argv[2:]
    try:
        {
            "check": lambda: cmd_check(),
            "claim": lambda: cmd_claim(args[0]),
            "release": lambda: cmd_release(args[0]),
            "line": lambda: cmd_line(args[0], args[1]),
            "tocheck": lambda: cmd_tocheck(args[0]),
            "sendback": lambda: cmd_sendback(args[0], args[1] if len(args) > 1 else ""),
            "comment": lambda: cmd_comment(args[0], args[1]),
            "close": lambda: cmd_close(args[0], args[1] if len(args) > 1 else ""),
            "say": lambda: cmd_say(args[0], args[1]),
        }[cmd]()
    except KeyError:
        sys.exit(f"unknown command {cmd!r}")
    except urllib.error.HTTPError as e:
        sys.exit(f"HTTP {e.code}: {e.read().decode()[:200]}")


if __name__ == "__main__":
    main()
