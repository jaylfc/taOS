"""taosctl observatory -- watch the agent fleet and steer the work queue.

The Observatory backend exposes the fleet view plus the pause and concurrency
dials the dispatch loop polls each iteration. This group is the terminal/script
control surface for them, so steering the queue is a command rather than a hand
edit of a local dispatch script. Pause/throttle changes are admin-only server
side; reads require an admin session or an agent token holding
``observatory_control``.
"""
from __future__ import annotations

import argparse
from datetime import datetime

from tinyagentos.cli.taosctl import output
from tinyagentos.cli.taosctl.argtypes import positive_int, when

NOUN = "observatory"

_GLOBAL = "global"


def register(subparsers) -> None:
    p = subparsers.add_parser(NOUN, help="Watch the agent fleet and steer the queue")
    verbs = p.add_subparsers(dest="verb", required=True, metavar="<verb>")

    fp = verbs.add_parser("fleet", help="Fleet view: which agents are working and what they hold")
    fp.set_defaults(func=_fleet)

    psp = verbs.add_parser("pause-status", help="Show the current pause state")
    psp.set_defaults(func=_pause_status)

    pp = verbs.add_parser("pause", help="Pause the queue globally or for one lane")
    pp.add_argument("scope", nargs="?", default=_GLOBAL,
                    help="Lane handle, or 'global' (default) for the whole fleet")
    pp.set_defaults(func=_pause)

    rp = verbs.add_parser("resume", help="Resume the queue globally or for one lane")
    rp.add_argument("scope", nargs="?", default=_GLOBAL,
                    help="Lane handle, or 'global' (default)")
    rp.set_defaults(func=_resume)

    tsp = verbs.add_parser("throttle-status", help="Show the current concurrency caps")
    tsp.set_defaults(func=_throttle_status)

    tp = verbs.add_parser("throttle", help="Set or clear a concurrency cap")
    tp.add_argument("scope", nargs="?", default=_GLOBAL,
                    help="Lane handle, or 'global' (default)")
    cap = tp.add_mutually_exclusive_group(required=True)
    cap.add_argument("--max", dest="max_concurrent", type=positive_int,
                     help="Max cards a lane may hold in flight at once")
    cap.add_argument("--clear", action="store_true",
                     help="Clear the cap (fall back to the loop default)")
    tp.set_defaults(func=_throttle)

    sp = verbs.add_parser("search", help="Search what your agents did, newest first")
    sp.add_argument("text", help="Plain text; every word must occur")
    sp.add_argument("--agent", help="Only this agent")
    sp.add_argument("--kind", help="Only this kind of event, for example tool_call")
    sp.add_argument("--errors-only", action="store_true", help="Only failures")
    sp.add_argument("--since", type=when, help="Unix seconds, or an age: 30m, 12h, 7d")
    sp.add_argument("--until", type=when, help="Unix seconds, or an age: 30m, 12h, 7d")
    sp.add_argument("--limit", type=positive_int, help="Hits per page (default 50, at most 200)")
    sp.add_argument("--cursor", help="Go on from an earlier answer")
    # also accepted here, after the text; SUPPRESS keeps the value of the global flag
    sp.add_argument("--json", action="store_true", default=argparse.SUPPRESS, help="Machine-readable JSON output")
    sp.set_defaults(func=_search)

    fp2 = verbs.add_parser("failures", help="The same failures grouped: one line each, with a count")
    fp2.add_argument("--agent", help="Only this agent")
    fp2.add_argument("--kind", help="Only this kind of event, for example tool_result")
    fp2.add_argument("--since", type=when, help="Unix seconds, or an age: 30m, 12h, 7d")
    fp2.add_argument("--until", type=when, help="Unix seconds, or an age: 30m, 12h, 7d")
    fp2.add_argument("--cursor", help="Go on from an earlier answer")
    fp2.add_argument("--json", action="store_true", default=argparse.SUPPRESS, help="Machine-readable JSON output")
    fp2.set_defaults(func=_failures)


def _fleet(args, client):
    return client.get("/api/observatory/fleet")


def _search(args, client):
    data = client.get("/api/trace/search", params={
        "q": args.text, "agent": args.agent, "kind": args.kind,
        "errors_only": "true" if args.errors_only else None,
        "since": args.since, "until": args.until, "limit": args.limit, "cursor": args.cursor,
    })
    if args.json:
        return data
    for h in data["hits"]:
        at = datetime.fromtimestamp(h["created_at"]).strftime("%Y-%m-%d %H:%M:%S")
        what = f"{h['kind']} {h['tool']}" if h["tool"] else h["kind"]
        line = f"{at}  {h['agent']}  {what}{'  FAILED' if h['failed'] else ''}  {h['text']}"
        # the text comes from agents and tools: no escape codes into the terminal
        print("".join(c if c.isprintable() else " " for c in line))
    if not data["hits"]:
        print("(none)" if data["complete"] else "(none so far)")
    for u in data["unreadable"]:
        output.error(f"could not read {u['agent']} {u['bucket'] or ''} ({u['source']}): {u['error']}")
    if not data["complete"]:
        output.error(f"there may be more; go on with --cursor {data['next_cursor']}")
    return None


def _plain(line: str) -> str:
    """One printed line with control characters blanked: group text and
    example ids are caller-supplied and must not carry terminal escapes."""
    return "".join(c if c.isprintable() else " " for c in line)


def _merge_groups(groups: list[dict], page_groups: list[dict]) -> list[dict]:
    """Add one page's groups to the ones already held: the same failure is one line."""
    by_key = {(g["kind"], g["tool"], g.get("key", g["text"])): g for g in groups}
    for g in page_groups:
        key = (g["kind"], g["tool"], g.get("key", g["text"]))
        if key not in by_key:
            by_key[key] = dict(g, agents=list(g["agents"]), examples=list(g["examples"]))
            groups.append(by_key[key])
            continue
        held = by_key[key]
        held["count"] += g["count"]
        held["agents"] = sorted(set(held["agents"]) | set(g["agents"]))
        held["first_seen"] = min(held["first_seen"], g["first_seen"])
        held["last_seen"] = max(held["last_seen"], g["last_seen"])
        held["examples"] = (held["examples"] + [e for e in g["examples"]
                                                if e not in held["examples"]])[:3]
    return groups


def _failures(args, client):
    # A page counts only the stretch it read, so go on until the answer is
    # complete and add the counts up; the groups printed are the whole window.
    groups: list[dict] = []
    unreadable: list[dict] = []
    cursor, complete = args.cursor, False
    for _ in range(1000):
        data = client.get("/api/trace/failures", params={
            "agent": args.agent, "kind": args.kind,
            "since": args.since, "until": args.until, "cursor": cursor,
        })
        groups = _merge_groups(groups, data["groups"])
        unreadable += data["unreadable"]
        complete, cursor = data["complete"], data["next_cursor"]
        if complete:
            break
    groups.sort(key=lambda g: (-g["count"], -g["last_seen"], g["text"]))
    if args.json:
        return {"groups": groups, "complete": complete, "next_cursor": cursor,
                "unreadable": unreadable}
    for g in groups:
        at_first = datetime.fromtimestamp(g["first_seen"]).strftime("%Y-%m-%d %H:%M:%S")
        at_last = datetime.fromtimestamp(g["last_seen"]).strftime("%Y-%m-%d %H:%M:%S")
        what = f"{g['kind']} {g['tool']}" if g["tool"] else g["kind"]
        line = f"{g['count']}x  {what}  {g['text']}"
        print(_plain(line))
        print(_plain(f"     agents: {', '.join(g['agents'])}  first {at_first}  last {at_last}"
                     f"  e.g. {', '.join(g['examples'])}"))
    if not groups:
        print("(none)" if complete else "(none so far)")
    for u in unreadable:
        output.error(f"could not read {u['agent']} {u['bucket'] or ''} ({u['source']}): {u['error']}")
    if not complete:
        output.error(f"there may be more; go on with --cursor {cursor}")
    return None


def _pause_status(args, client):
    return client.get("/api/observatory/pause")


def _pause(args, client):
    return client.post("/api/observatory/pause", body={"scope": args.scope, "paused": True})


def _resume(args, client):
    return client.post("/api/observatory/pause", body={"scope": args.scope, "paused": False})


def _throttle_status(args, client):
    return client.get("/api/observatory/throttle")


def _throttle(args, client):
    # --clear and --max are mutually exclusive and one is required; a clear sends
    # an explicit null so the server drops the override.
    limit = None if args.clear else args.max_concurrent
    return client.post(
        "/api/observatory/throttle",
        body={"scope": args.scope, "max_concurrent": limit},
    )
