"""The controller posts a finished image into the originating chat.

The model is unloaded while the job runs, so it can never be what posts this.
"""
from __future__ import annotations

import uuid
from pathlib import Path


class ChatImagePoster:
    def __init__(self, *, data_dir: Path, chat_messages, chat_channels, chat_hub):
        self._data_dir = Path(data_dir)
        self._msgs, self._chans, self._hub = chat_messages, chat_channels, chat_hub

    async def __call__(self, job: dict, image_bytes: bytes) -> None:
        up = self._data_dir / "chat-files"
        up.mkdir(parents=True, exist_ok=True)
        file_id = uuid.uuid4().hex[:12]
        stored = f"{file_id}.png"
        (up / stored).write_bytes(image_bytes)
        attachment = {"id": file_id, "filename": stored, "content_type": "image/png",
                      "mime_type": "image/png", "size": len(image_bytes), "url": f"/api/chat/files/{stored}"}
        author = job.get("agent")
        msg = await self._msgs.send_message(
            channel_id=job["chat_ref"], author_id=author or "taos", author_type="agent" if author else "system",
            content=f"Here is your image: {job.get('prompt', '')[:200]}", content_type="text",
            attachments=[attachment], metadata={"gpu_queue_job": job["id"]}, state="complete")
        await self._chans.update_last_message_at(job["chat_ref"])
        await self._hub.broadcast(job["chat_ref"], {"type": "message", "seq": self._hub.next_seq(), **msg})
