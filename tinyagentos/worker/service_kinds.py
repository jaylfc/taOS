"""What the worker service gate lets through for each kind of service."""
from __future__ import annotations

# kind -> (engine pairs, ctl pairs, safe action). Unknown kind allows nothing.
_CTL = (
    ("GET", "/engine/status"),
    ("GET", "/engine/ready"),
    ("POST", "/engine/load"),
    ("POST", "/engine/unload"),
    ("POST", "/engine/renew"),
)
_COMFY = (
    ("POST", "/prompt"),
    ("GET", "/history"),
    ("GET", "/history/*"),
    ("GET", "/view"),
    ("POST", "/free"),
    ("POST", "/interrupt"),
    ("GET", "/system_stats"),
    ("GET", "/object_info"),
    ("GET", "/object_info/*"),
)
_OPENAI = (
    ("GET", "/v1/models"),
    ("POST", "/v1/*"),
)
KIND_RULES: dict[str, tuple] = {
    "comfyui": (_COMFY, _CTL, "/engine/unload"),
    "comfy-ctl": ((), _CTL, "/engine/unload"),
    "strata-ctl": ((), _CTL, "/engine/load"),
    "openai-compatible": (_OPENAI, (), ""),
}
