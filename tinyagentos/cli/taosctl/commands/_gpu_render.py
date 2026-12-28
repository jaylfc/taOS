"""taosctl gpu render -- renders on the graphics queue (registered by commands/gpu.py).

  taosctl gpu render submit SCENE.blend --frames 1-250 [--width 1920 --height 1080]
                     [--samples 64] [--format png|exr] [--memory-mib N] [--max-run-s 3600]
  taosctl gpu render status <job>
  taosctl gpu render fetch <job> --out DIR
  taosctl gpu render cancel <job>
"""
from __future__ import annotations

from pathlib import Path
from urllib.parse import quote


def register(groups) -> None:
    rp = groups.add_parser("render", help="Render a scene on the graphics queue")
    verbs = rp.add_subparsers(dest="verb", required=True, metavar="<verb>")
    sp = verbs.add_parser("submit", help="Queue a render of a .blend file")
    sp.add_argument("scene", help="The .blend file, with everything packed inside it")
    sp.add_argument("--frames", required=True, help="One frame, or a range such as 1-250")
    sp.add_argument("--width", type=int, default=1920)
    sp.add_argument("--height", type=int, default=1080)
    sp.add_argument("--samples", type=int, default=64)
    sp.add_argument("--format", choices=("png", "exr"), default="png")
    sp.add_argument("--memory-mib", type=int, default=None, help="Graphics memory the scene needs")
    sp.add_argument("--max-run-s", type=int, default=3600, help="Stop it after this much rendering")
    sp.set_defaults(func=_submit)
    for verb, func, text in (("status", _status, "State, frames done and events"),
                             ("cancel", _cancel, "Stop it; the engines come back")):
        vp = verbs.add_parser(verb, help=text)
        vp.add_argument("job", help="Job id")
        vp.set_defaults(func=func)
    fp = verbs.add_parser("fetch", help="Download the finished frames")
    fp.add_argument("job", help="Job id")
    fp.add_argument("--out", required=True, help="Folder to save them in")
    fp.set_defaults(func=_fetch)


def _range(text: str) -> tuple[int, int]:
    first, _, last = text.partition("-")
    try:
        return int(first), int(last or first)
    except ValueError:
        raise SystemExit(f"--frames must be a number or a range such as 1-250, not {text!r}") from None


def _submit(args, client):
    if not Path(args.scene).is_file():
        raise SystemExit(f"no such file: {args.scene}")
    first, last = _range(args.frames)
    fields = {"first": first, "last": last, "width": args.width, "height": args.height, "samples": args.samples,
              "format": args.format, "max_run_s": args.max_run_s}
    if args.memory_mib is not None:
        fields["memory_mib"] = args.memory_mib
    return client.upload("/api/gpu/render-jobs", fields, "scene", args.scene)


def _status(args, client):
    return client.get(f"/api/gpu-queue/jobs/{quote(args.job, safe='')}")


def _fetch(args, client):
    record = client.get(f"/api/gpu-queue/jobs/{quote(args.job, safe='')}")
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    saved = []
    for artifact in record.get("result_artifacts") or []:
        dest = out / Path(artifact["name"]).name
        client.download(artifact["url"], dest)
        saved.append(str(dest))
    return {"saved": saved}


def _cancel(args, client):
    return client.delete(f"/api/gpu/jobs/{quote(args.job, safe='')}")
