"""taosctl shared_folders -- inspect and manage shared folders."""
from __future__ import annotations

from pathlib import PurePosixPath
from urllib.parse import quote

NOUN = "shared_folders"
_BASE = "/api/shared-folders"


def register(subparsers) -> None:
    p = subparsers.add_parser(NOUN, help="Inspect and manage shared folders")
    verbs = p.add_subparsers(dest="verb", required=True, metavar="<verb>")

    lp = verbs.add_parser("list", help="List the folders you are a member of")
    lp.add_argument("--agent-name", default=None, help="Only folders this agent is a member of")
    lp.add_argument("--all", action="store_true", help="Also folders you manage as owner or admin")
    lp.set_defaults(func=_list)

    gp = verbs.add_parser("get", help="Get one shared folder by id")
    gp.add_argument("id", help="Folder id")
    gp.set_defaults(func=_get)

    cp = verbs.add_parser("create", help="Create a shared folder")
    cp.add_argument("name", help="Folder name")
    cp.add_argument("--description", default="", help="Short description")
    cp.add_argument("--agents", default=None, help="Comma-separated agent names or ids")
    cp.set_defaults(func=_create)

    rp = verbs.add_parser("rename", help="Rename a shared folder; members and files stay")
    rp.add_argument("id", help="Folder id")
    rp.add_argument("name", help="New name")
    rp.set_defaults(func=_rename)

    dp = verbs.add_parser("delete", help="Move a shared folder to the bin")
    dp.add_argument("id", help="Folder id")
    dp.set_defaults(func=_delete)

    bp = verbs.add_parser("bin", help="List shared folders in the bin")
    bp.set_defaults(func=_bin)

    sp = verbs.add_parser("restore", help="Bring a shared folder back from the bin")
    sp.add_argument("id", help="Folder id")
    sp.set_defaults(func=_restore)

    fp = verbs.add_parser("files", help="List files in a shared folder")
    fp.add_argument("name", help="Folder name or id")
    fp.add_argument("--path", default=None, help="A folder inside ('' for the top, with folders)")
    fp.set_defaults(func=_files)

    op = verbs.add_parser("read", help="Save one file from a shared folder")
    op.add_argument("name", help="Folder name or id")
    op.add_argument("file", help="Path of the file inside the folder")
    op.add_argument("--out", default=None, help="Where to save it (default: its name, here)")
    op.set_defaults(func=_read)

    # POST /api/shared-folders/{name}/upload -- skipped (file upload / multipart)

    mp = verbs.add_parser("members", help="List the members of a shared folder")
    mp.add_argument("folder_id", help="Folder id")
    mp.set_defaults(func=_members)

    ap = verbs.add_parser("grant", help="Add a member or change what a member may do")
    ap.add_argument("folder_id", help="Folder id")
    ap.add_argument("agent_name", help="Agent name or id (with --person: a person)")
    ap.add_argument("--person", action="store_true", help="The member is a person")
    ap.add_argument("--permission", default="readwrite", help="view or change (readwrite)")
    ap.add_argument("--subfolder", default=None, help="Change only inside this folder, view the rest")
    ap.add_argument("--owner", action="store_true", help="Make this person an owner")
    ap.set_defaults(func=_grant)

    xp = verbs.add_parser("revoke", help="Remove a member")
    xp.add_argument("folder_id", help="Folder id")
    xp.add_argument("member", nargs="+", metavar="MEMBER",
                    help="an agent's name, or person|agent|unknown and the id 'members' lists")
    xp.set_defaults(func=_revoke)

    wp = verbs.add_parser("set-owner", help="Give a shared folder to one person (administrators)")
    wp.add_argument("folder_id", help="Folder id")
    wp.add_argument("username", help="User name of the owner")
    wp.set_defaults(func=_set_owner)

    ap2 = verbs.add_parser("attach", help="Show a shared folder inside a container taOS made")
    ap2.add_argument("folder_id", help="Folder id")
    ap2.add_argument("agent", help="The agent whose container gets the folder")
    ap2.set_defaults(func=_attach)

    ap3 = verbs.add_parser("detach", help="Take a shared folder out of a container taOS made")
    ap3.add_argument("folder_id", help="Folder id")
    ap3.add_argument("agent", help="The agent whose container had the folder")
    ap3.set_defaults(func=_detach)


def _folder(ref: str, *rest: str) -> str:
    return "/".join([_BASE, quote(ref, safe=""), *rest])


def _list(args, client):
    params = {}
    if args.agent_name:
        params["agent_name"] = args.agent_name
    if args.all:
        params["all"] = "true"
    return client.get(_BASE, params=params or None)


def _get(args, client):
    # No single-folder GET route exists; fetch the list and filter by id.
    rows = client.get(_BASE, params={"all": "true"})
    for row in rows or []:
        if str(row.get("id")) == str(args.id):
            return row
    raise SystemExit(f"no shared folder with id: {args.id}")


def _create(args, client):
    body = {"name": args.name, "description": args.description}
    if args.agents:
        body["agents"] = [a.strip() for a in args.agents.split(",")]
    return client.post(_BASE, body=body)


def _rename(args, client):
    return client.patch(_folder(args.id), body={"name": args.name})


def _delete(args, client):
    return client.delete(_folder(args.id))


def _bin(args, client):
    return client.get("/api/shared-folders/bin")


def _restore(args, client):
    return client.post(_folder(args.id, "restore"))


def _files(args, client):
    params = None if args.path is None else {"path": args.path}
    path = _folder(args.name, "files")
    if params and not args.path:  # the client drops empty values; keep this one
        return client.get(path + "?path=", params=None)
    return client.get(path, params=params)


def _read(args, client):
    dest = args.out or PurePosixPath(args.file).name
    client.download(_folder(args.name, "files", quote(args.file, safe="/")), dest)
    return {"saved": dest}


def _members(args, client):
    return client.get(_folder(args.folder_id, "access"))


def _grant(args, client):
    if args.person:
        body = {"member_type": "person", "member_id": args.agent_name}
    else:
        body = {"agent_name": args.agent_name}
    body["permission"] = args.permission
    if args.subfolder is not None:
        body["subfolder"] = args.subfolder
    if args.owner:
        body["owner"] = True
    return client.post(_folder(args.folder_id, "access"), body=body)


def _revoke(args, client):
    kinds = ("person", "agent", "unknown")
    if len(args.member) > 2 or (len(args.member) == 2 and args.member[0] not in kinds):
        raise SystemExit("revoke ID AGENT_NAME, or revoke ID person|agent|unknown MEMBER_ID")
    return client.delete(_folder(args.folder_id, "access",
                                 *(quote(part, safe="") for part in args.member)))


def _set_owner(args, client):
    return client.put(_folder(args.folder_id, "owner"), body={"username": args.username})


def _attach(args, client):
    return client.post(_folder(args.folder_id, "containers"),
                       body={"agent": args.agent})


def _detach(args, client):
    return client.delete(_folder(args.folder_id, "containers", quote(args.agent, safe="")))
