"""``generate_image`` for agents, via the existing skill-exec path.

Flag off: the old blocking image tool, unchanged. Flag on: submit an async GPU
queue job and return its id; the controller posts the image into the chat.
"""
from __future__ import annotations

from tinyagentos.gpu_broker.service import get_broker, queue_enabled


async def generate_image_skill(args: dict, request) -> dict:
    if not queue_enabled():
        from tinyagentos.tools.image_tool import execute_image_generation
        return await execute_image_generation(
            prompt=args.get("prompt", ""), size=args.get("size", "512x512"), steps=args.get("steps", 4),
            model=args.get("model") or None, guidance_scale=float(args.get("guidance_scale", 7.5)),
            negative_prompt=args.get("negative_prompt", ""), seed=args.get("seed"))
    broker = await get_broker(request.app)
    if broker is None:
        return {"success": False, "error": "GPU queue is on but image engines are not configured"}
    chat_ref = args.get("chat_ref") or None
    from tinyagentos.gpu_broker.broker import JobError
    try:
        job_id = await broker.submit(prompt=args.get("prompt", ""), size=args.get("size", "512x512"),
                                     chat_ref=chat_ref, agent=args.get("agent_name"),
                                     user_id=getattr(request.state, "user_id", None),
                                     app=args.get("app") or None)
    except JobError as exc:
        return {"success": False, "error": str(exc)}
    where = "here" if chat_ref else "(no chat_ref given, so it will only be saved; poll the job)"
    return {"success": True, "job_id": job_id, "status": "queued",
            "message": f"I'll post it {where} when it's ready."}
