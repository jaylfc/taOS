"""Wire format of the cluster worker link (shared by controller and worker).

The worker opens ONE websocket to its controller; the controller sends
HTTP-shaped requests down it (design: engines-on-workers, section 3).

Control frames are small JSON text frames with a ``type``:

  hello  {nonce}                       worker -> controller, first frame
  proof  {fingerprint, signing_pubkey, signature, challenge}
                                       controller -> worker, answers hello and
                                       sends a fresh random challenge
  ready  {mac}                         worker -> controller, proof verified;
                                       mac = ready_mac(pairing key, challenge,
                                       worker name, upgrade nonce); the
                                       controller forwards nothing before it
  open   {stream, method, path, query, headers, timeout_s}
                                       controller -> worker, a request
  head   {stream, status, headers}     worker -> controller, response head
  end    {stream}                      either way, the body is complete
  cancel {stream, reason}              controller -> worker, abort upstream
  error  {stream, code}                worker -> controller, the stream failed
  more   {stream, n}                   controller -> worker, n more body frames
                                       may be sent on this stream (credit)

Bodies travel as BINARY frames: a 4-byte big-endian stream id, then at most
``MAX_FRAME - 4`` bytes, so no frame is ever over 64 KiB (never base64 in
JSON, never one large frame). Response bodies are credit-based: a stream
starts with ``stream_queue`` credits and the controller returns them with
``more`` as its caller reads, so one slow reader pauses only its own stream.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import struct
from dataclasses import dataclass
from typing import Iterator

MAX_FRAME = 64 * 1024
CHUNK = MAX_FRAME - 4
MAX_CONTROL_FRAME = 64 * 1024

DEFAULT_MAX_STREAMS = 32
DEFAULT_STREAM_QUEUE = 16
DEFAULT_BODY_CAP = 64 * 1024 * 1024

CLOSE_REPLACED = 4001     # a newer link from the same worker took over
CLOSE_PROTOCOL = 4002     # a malformed or out-of-order frame
CLOSE_PROOF = 4003        # the controller proof failed or never came
CLOSE_REVOKED = 4004      # the worker's pairing was revoked or blocked
CLOSE_CHALLENGE = 4005    # the worker did not answer the controller's challenge

SCHEME = "taos-worker"
NONCE_HEADER = "X-TAOS-Nonce"

CONTROL_TYPES = frozenset(
    {"hello", "proof", "ready", "open", "head", "end", "cancel", "error", "more"}
)

_UPGRADE_DOMAIN = b"taos-worker-link-upgrade:"
_PROOF_DOMAIN = b"taos-worker-link-proof:"
_READY_DOMAIN = b"taos-worker-link-ready:"


class FrameError(ValueError):
    """A frame that does not follow the wire rules."""


@dataclass(frozen=True)
class LinkSettings:
    """Bounds that protect a small controller's memory (settings, not literals)."""

    max_streams: int = DEFAULT_MAX_STREAMS
    stream_queue: int = DEFAULT_STREAM_QUEUE
    body_cap: int = DEFAULT_BODY_CAP

    @classmethod
    def from_server_config(cls, server_cfg: dict | None) -> "LinkSettings":
        raw = (server_cfg or {}).get("worker_link") or {}
        cap_mib = raw.get("body_cap_mib")
        return cls(
            max_streams=max(1, int(raw.get("max_streams", DEFAULT_MAX_STREAMS))),
            stream_queue=max(1, int(raw.get("stream_queue", DEFAULT_STREAM_QUEUE))),
            body_cap=(max(1, int(cap_mib)) * 1024 * 1024) if cap_mib else DEFAULT_BODY_CAP,
        )


def link_path(worker_name: str) -> str:
    """The (decoded) route path a worker's link upgrade is signed over."""
    return f"/api/cluster/workers/{worker_name}/link"


def upgrade_signed_body(nonce: str) -> bytes:
    """What the signed upgrade's body hash covers: the upgrade has no body,
    so the signature covers the domain-separated replay nonce instead."""
    return _UPGRADE_DOMAIN + nonce.encode("ascii")


def upgrade_body_hash(nonce: str) -> str:
    return hashlib.sha256(upgrade_signed_body(nonce)).hexdigest()


def session_proof_nonce(key: bytes, hello_nonce: str, upgrade_nonce: str) -> str:
    """The nonce the controller's in-session proof is signed over.

    Derived with the pairing key from both nonces of THIS link, so the
    controller's answer is link-specific: the unauthenticated HTTP
    identity-proof endpoint signs whatever nonce it is given, and an impostor
    the worker dials could otherwise fetch a valid proof for the plain hello
    nonce from the real controller. Without the pairing key it cannot know
    this one.
    """
    msg = _PROOF_DOMAIN + hello_nonce.encode("ascii") + b":" + upgrade_nonce.encode("ascii")
    return hmac.new(key, msg, hashlib.sha256).hexdigest()


def ready_mac(key: bytes, challenge: str, worker_name: str, upgrade_nonce: str) -> str:
    """The worker's answer to the controller's fresh challenge, sent in ``ready``.

    The controller picks ``challenge`` per link, so a captured upgrade replayed
    later (even to a restarted controller whose nonce cache is empty) cannot
    answer it without the pairing key.
    """
    msg = b":".join((_READY_DOMAIN + challenge.encode("ascii"), worker_name.encode("utf-8"),
                     upgrade_nonce.encode("ascii")))
    return hmac.new(key, msg, hashlib.sha256).hexdigest()


def worker_url(worker: str, service_id: str, path: str = "") -> str:
    """Build ``taos-worker://<worker>/<service-id>/<path>`` for later callers.

    The host part is case-folded by URL parsers; the controller resolves it
    back to the worker case-insensitively and refuses an ambiguous match.
    """
    if not worker or "/" in worker or not service_id or "/" in service_id:
        raise ValueError("worker and service id must be non-empty and contain no '/'")
    if path and not path.startswith("/"):
        path = "/" + path
    return f"{SCHEME}://{worker}/{service_id}{path}"


def encode_control(kind: str, **fields) -> str:
    if kind not in CONTROL_TYPES:
        raise FrameError(f"unknown control frame {kind!r}")
    return json.dumps({"type": kind, **fields}, separators=(",", ":"))


def decode_control(text: str) -> dict:
    if len(text) > MAX_CONTROL_FRAME:
        raise FrameError("control frame over 64 KiB")
    try:
        frame = json.loads(text)
    except ValueError as exc:
        raise FrameError("control frame is not JSON") from exc
    if not isinstance(frame, dict) or frame.get("type") not in CONTROL_TYPES:
        raise FrameError("control frame has no known type")
    if "stream" in frame and (not isinstance(frame["stream"], int) or isinstance(frame["stream"], bool)
                              or not 0 < frame["stream"] < 2**32):
        raise FrameError("control frame stream id out of range")
    return frame


def encode_data(stream: int, payload: bytes) -> bytes:
    if len(payload) > CHUNK:
        raise FrameError("body frame over 64 KiB")
    return struct.pack(">I", stream) + payload


def decode_data(frame: bytes) -> tuple[int, bytes]:
    if len(frame) < 4 or len(frame) > MAX_FRAME:
        raise FrameError("body frame size out of range")
    return struct.unpack(">I", frame[:4])[0], frame[4:]


def iter_chunks(data: bytes) -> Iterator[bytes]:
    for i in range(0, len(data), CHUNK):
        yield data[i:i + CHUNK]
