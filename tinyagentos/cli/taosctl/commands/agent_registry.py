"""taosctl agent-registry -- inspect and govern the canonical agent registry.

Wraps the read, update, and lifecycle endpoints in
tinyagentos/routes/agent_registry.py so admins and scripts can list, inspect,
rename, revoke, and run governance transitions (approve/reject/suspend/
reactivate) on registered agent identities without the web UI. Distinct from the
``agents`` group, which drives deploy/lifecycle on /api/agents.

Moving a registry to another controller (ids unchanged): ``export`` on the
source, ``import`` on the controller, then ``mark-moved`` on the source.
``adopt`` then makes an imported row a working agent on the controller.

Skipped: POST /api/agents/registry/register, a signed-pubkey enrolment flow that
expects a cryptographically prepared payload, not a shell verb.
"""
from __future__ import annotations

import json
import os
import sys
from urllib.parse import quote

NOUN = "agent-registry"


def register(subparsers) -> None:
    p = subparsers.add_parser(NOUN, help="Inspect and govern the canonical agent registry")
    verbs = p.add_subparsers(dest="verb", required=True, metavar="<verb>")

    lp = verbs.add_parser("list", help="List registry entries (own, or all for admins)")
    lp.add_argument("--status", default=None, help="Filter by status (e.g. pending, active)")
    lp.set_defaults(func=_list)

    gp = verbs.add_parser("get", help="Get one registry entry by canonical id")
    gp.add_argument("canonical_id")
    gp.set_defaults(func=_get)

    pk = verbs.add_parser("pubkey", help="Fetch the registry signing public key")
    pk.set_defaults(func=_pubkey)

    rv = verbs.add_parser("revoked", help="Global revocation feed")
    rv.set_defaults(func=_revoked)

    iv = verbs.add_parser("inactive", help="Inactive (non-active) entries")
    iv.set_defaults(func=_inactive)

    gr = verbs.add_parser("grants", help="Active grants, optionally for one agent")
    gr.add_argument("--canonical-id", default=None, help="Narrow to a single agent")
    gr.set_defaults(func=_grants)

    up = verbs.add_parser("update", help="Update mutable metadata on an entry")
    up.add_argument("canonical_id")
    up.add_argument("--display-name", default=None)
    up.add_argument("--handle", default=None)
    up.add_argument("--role", default=None)
    up.add_argument("--capability", action="append", dest="capabilities", default=None,
                    help="capability to set (repeatable; replaces the list)")
    up.set_defaults(func=_update)

    rk = verbs.add_parser("revoke", help="Revoke an entry (sets revoked_at)")
    rk.add_argument("canonical_id")
    rk.set_defaults(func=_revoke)

    ap = verbs.add_parser("approve", help="Approve a pending agent (admin)")
    ap.add_argument("canonical_id")
    ap.set_defaults(func=_approve)

    rj = verbs.add_parser("reject", help="Reject a pending agent (admin)")
    rj.add_argument("canonical_id")
    rj.set_defaults(func=_reject)

    sp = verbs.add_parser("suspend", help="Suspend an active agent (admin)")
    sp.add_argument("canonical_id")
    sp.set_defaults(func=_suspend)

    ra = verbs.add_parser("reactivate", help="Reactivate a suspended agent (admin)")
    ra.add_argument("canonical_id")
    ra.set_defaults(func=_reactivate)

    ex = verbs.add_parser("export", help="Export this registry to move it to a controller (admin)")
    ex.add_argument("--source", default=None, help="Name recorded as the source machine "
                    "(default: this machine's host name)")
    ex.add_argument("--out", default=None, help="Write the document to this file (mode 0600)")
    ex.set_defaults(func=_export)

    im = verbs.add_parser("import", help="Import an export, canonical ids unchanged (admin)")
    im.add_argument("file", help="Export document written by `agent-registry export`")
    im.add_argument("--include-inactive", action="store_true",
                    help="Also import rows whose status is not active")
    im.add_argument("--owner-user-id", default=None,
                    help="Give every imported row this owner (a user id on this controller)")
    im.add_argument("--result-out", default=None, help="Save the per-row result to this file")
    im.set_defaults(func=_import)

    mm = verbs.add_parser("mark-moved", help="Mark rows the controller imported as moved (admin)")
    mm.add_argument("--controller", required=True, help="The controller's address")
    mm.add_argument("--result", required=True, help="Result file from `agent-registry import`")
    mm.set_defaults(func=_mark_moved)

    ad = verbs.add_parser("adopt", help="Make an imported (moved) agent a local agent, id unchanged (admin)")
    ad.add_argument("canonical_id")
    ad.add_argument("--name", default=None,
                    help="Config name, a slug (default: the slug inside the canonical id)")
    ad.add_argument("--display-name", default=None)
    ad.add_argument("--framework", default=None, help="Default: the registry row's framework")
    ad.add_argument("--model", default=None)
    ad.add_argument("--fallback-model", action="append", dest="fallback_models", default=None,
                    help="Fallback model (repeatable)")
    ad.add_argument("--memory-plugin", default=None, help="taosmd (default) or none")
    ad.add_argument("--memory-mode", default=None, help="both (default), taosmd or framework")
    ad.add_argument("--soul-md-file", default=None, help="File holding the agent's soul_md")
    ad.add_argument("--agent-md-file", default=None, help="File holding the agent's agent_md")
    ad.add_argument("--host", default=None)
    ad.add_argument("--result-out", default=None,
                    help="Write the tokens and key to this NEW file (mode 0600) and print "
                         "only a summary; without it they are printed once")
    ad.set_defaults(func=_adopt)


def _cid(args):
    return quote(args.canonical_id, safe="")


def _list(args, client):
    params = {"status": args.status} if args.status else None
    return client.get("/api/agents/registry", params=params)


def _get(args, client):
    return client.get(f"/api/agents/registry/{_cid(args)}")


def _pubkey(args, client):
    return client.get("/api/agents/registry/pubkey")


def _revoked(args, client):
    return client.get("/api/agents/registry/revoked")


def _inactive(args, client):
    return client.get("/api/agents/registry/inactive")


def _grants(args, client):
    params = {"canonical_id": args.canonical_id} if args.canonical_id else None
    return client.get("/api/agents/registry/grants", params=params)


def _update(args, client):
    # Send only supplied fields; the route's PatchRegistryRequest treats every
    # field as optional and leaves omitted ones untouched.
    body = {}
    if args.display_name is not None:
        body["display_name"] = args.display_name
    if args.handle is not None:
        body["handle"] = args.handle
    if args.role is not None:
        body["role"] = args.role
    if args.capabilities is not None:
        body["capabilities"] = args.capabilities
    if not body:
        # No fields supplied: skip the no-op PATCH and exit non-zero so scripts
        # can detect the mistake instead of getting a silent empty-body call.
        print(
            "no fields supplied; pass at least one of "
            "--display-name/--handle/--role/--capability",
            file=sys.stderr,
        )
        raise SystemExit(2)
    return client.patch(f"/api/agents/registry/{_cid(args)}", body)


def _revoke(args, client):
    return client.delete(f"/api/agents/registry/{_cid(args)}")


def _approve(args, client):
    return client.post(f"/api/agents/registry/{_cid(args)}/approve")


def _reject(args, client):
    return client.post(f"/api/agents/registry/{_cid(args)}/reject")


def _suspend(args, client):
    return client.post(f"/api/agents/registry/{_cid(args)}/suspend")


def _reactivate(args, client):
    return client.post(f"/api/agents/registry/{_cid(args)}/reactivate")


def _write_private(path: str, doc) -> None:
    # Registry rows name owners and agents: keep the file to its owner.
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as fh:
        json.dump(doc, fh, indent=2)
    os.chmod(path, 0o600)


def _read_json(path: str):
    with open(path) as fh:
        return json.load(fh)


def _export(args, client):
    params = {"source": args.source} if args.source else None
    doc = client.get("/api/agents/registry/export", params=params)
    if not args.out:
        return doc
    _write_private(args.out, doc)
    return {"written": args.out, "agents": len(doc.get("agents", [])),
            "sponsorships": len(doc.get("sponsorships", []))}


def _import(args, client):
    body = {"document": _read_json(args.file), "include_inactive": args.include_inactive}
    if args.owner_user_id:
        body["owner_user_id"] = args.owner_user_id
    result = client.post("/api/agents/registry/import", body)
    if args.result_out:
        _write_private(args.result_out, result)
    return result


def _mark_moved(args, client):
    # Only rows the controller now holds (imported now, or already identical).
    rows = _read_json(args.result).get("rows", [])
    ids = [r["canonical_id"] for r in rows if r.get("outcome") in ("imported", "unchanged")]
    return client.post("/api/agents/registry/mark-moved",
                       {"controller": args.controller, "canonical_ids": ids})


def _read_text(path):
    try:
        with open(path) as fh:
            return fh.read()
    except OSError as exc:
        print(f"cannot read {path}: {exc.strerror}", file=sys.stderr)
        raise SystemExit(2) from None


def _adopt(args, client):
    if args.result_out and os.path.lexists(args.result_out):
        # Checked before the request: the secrets exist only in its answer.
        print(f"{args.result_out} already exists; choose a new file", file=sys.stderr)
        raise SystemExit(2)
    body = {"canonical_id": args.canonical_id}
    for key in ("name", "display_name", "framework", "model", "memory_plugin",
                "memory_mode", "host"):
        if getattr(args, key) is not None:
            body[key] = getattr(args, key)
    if args.fallback_models:
        body["fallback_models"] = args.fallback_models
    if args.soul_md_file:
        body["soul_md"] = _read_text(args.soul_md_file)
    if args.agent_md_file:
        body["agent_md"] = _read_text(args.agent_md_file)
    if not args.result_out:
        return client.post("/api/agents/registry/adopt", body)
    # Create the file BEFORE asking: the secrets exist only in the answer, so
    # an unwritable path must fail while nothing has been adopted yet.
    fd = os.open(args.result_out, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w") as fh:
        try:
            result = client.post("/api/agents/registry/adopt", body)
        except BaseException:
            os.unlink(args.result_out)
            raise
        json.dump(result, fh, indent=2)
    return {"written": args.result_out, "canonical_id": result.get("canonical_id"),
            "name": result.get("name")}
