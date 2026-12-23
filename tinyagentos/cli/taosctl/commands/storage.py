"""taosctl storage -- see drives, adopt one, choose where content lands."""
from __future__ import annotations

from urllib.parse import quote

NOUN = "storage"


def register(subparsers) -> None:
    p = subparsers.add_parser(NOUN, help="Storage areas: drives and where content lives")
    verbs = p.add_subparsers(dest="verb", required=True, metavar="<verb>")

    verbs.add_parser("list", help="List this machine's drives").set_defaults(func=_list)

    ap = verbs.add_parser("adopt", help="Adopt an already-mounted drive (no mount, no format)")
    ap.add_argument("id", help="Area id (filesystem UUID) from `storage list`")
    ap.add_argument("--name", required=True, help="Name for the area")
    ap.add_argument("--content", required=True,
                    help="Comma-separated kinds: models, model-archive, backups, media")
    ap.set_defaults(func=_adopt)

    hp = verbs.add_parser(
        "set-home", help="Choose where NEW data of a kind lands",
        description="Choose where NEW data of a kind lands. models and model-archive take "
                    "effect at once. backups and media are recorded but not active yet: "
                    "taOS does not put them there yet.")
    hp.add_argument("kind", help="models, model-archive, backups or media")
    hp.add_argument("area_id", help="An adopted area id")
    hp.set_defaults(func=_set_home)

    verbs.add_parser("content", help="Show each content kind's home and roots").set_defaults(func=_content)


def _list(args, client):
    return client.get("/api/storage/areas")


def _adopt(args, client):
    kinds = [k.strip() for k in args.content.split(",") if k.strip()]
    return client.post(f"/api/storage/areas/{quote(args.id, safe='')}/adopt",
                       json={"name": args.name, "content": kinds})


def _set_home(args, client):
    return client.put(f"/api/storage/content/{quote(args.kind, safe='')}",
                      json={"area_id": args.area_id})


def _content(args, client):
    return client.get("/api/storage/content")
