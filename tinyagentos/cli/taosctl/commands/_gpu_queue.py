"""taosctl gpu jobs|bump|devices|config -- the GPU queue (registered by commands/gpu.py).

  taosctl gpu jobs [--state queued,blocked] [--limit 50]
  taosctl gpu bump <job> [--band 1-4] [--priority -1]     (lower priority runs first; band 0 is the app's, live)
  taosctl gpu devices
  taosctl gpu config get
  taosctl gpu config set [--aging-after-s N] [--aging-after-maintenance-s N] [--max-wait-s N]
                         [--bundle-max-jobs N] [--bundle-max-s N] [--baseline-margin-mb N]
                         [--render-turn-s N] [--render-max-scene-mb N]
                         [--gpu-image-engine NAME]                                         (admin)
"""
from __future__ import annotations

from urllib.parse import quote

INT_SETTINGS = ("aging_after_s", "aging_after_maintenance_s", "max_wait_s", "bundle_max_jobs", "bundle_max_s",
                "baseline_margin_mb", "render_turn_s", "render_max_scene_mb")


def register(groups) -> None:
    jp = groups.add_parser("jobs", help="Jobs in the GPU queue (yours; all as admin)")
    jp.add_argument("--state", default=None, help="Comma separated statuses, e.g. queued,blocked")
    jp.add_argument("--limit", type=int, default=None)
    jp.set_defaults(func=_jobs)

    bp = groups.add_parser("bump", help="Move a waiting job: new band and/or priority")
    bp.add_argument("job", help="Job id")
    bp.add_argument("--band", type=int, default=None, choices=range(0, 5), metavar="0-4")
    bp.add_argument("--priority", type=int, default=None, help="Lower runs first; may be negative")
    bp.set_defaults(func=_bump)

    dp = groups.add_parser("devices", help="Cards: memory, reserved memory, resident engines, holder")
    dp.set_defaults(func=_devices)

    cp = groups.add_parser("config", help="Queue settings")
    verbs = cp.add_subparsers(dest="verb", required=True, metavar="<verb>")
    verbs.add_parser("get", help="Show the queue settings").set_defaults(func=_config_get)
    sp = verbs.add_parser("set", help="Change queue settings (admin)")
    for key in INT_SETTINGS:
        sp.add_argument("--" + key.replace("_", "-"), dest=key, type=int, default=None)
    sp.add_argument("--gpu-image-engine", dest="gpu_image_engine", default=None)
    sp.set_defaults(func=_config_set)


def _jobs(args, client):
    params = {k: v for k, v in (("state", args.state), ("limit", args.limit)) if v is not None}
    return client.get("/api/gpu/jobs", params=params or None)


def _bump(args, client):
    body = {k: v for k, v in (("band", args.band), ("priority", args.priority)) if v is not None}
    if not body:
        raise SystemExit("give --band and/or --priority")
    return client.post(f"/api/gpu/jobs/{quote(args.job, safe='')}/bump", body)


def _devices(args, client):
    return client.get("/api/gpu/devices")


def _config_get(args, client):
    return client.get("/api/gpu/queue/config")


def _config_set(args, client):
    body = {k: getattr(args, k) for k in (*INT_SETTINGS, "gpu_image_engine") if getattr(args, k) is not None}
    if not body:
        raise SystemExit("give at least one setting to change")
    return client.put("/api/gpu/queue/config", json=body)
