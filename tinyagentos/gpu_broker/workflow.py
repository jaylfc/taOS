"""Default text-to-image ComfyUI workflow (API format)."""
from __future__ import annotations

import random

DEFAULT_NEGATIVE = "blurry, low quality, distorted"


def parse_size(size: str) -> tuple[int, int]:
    try:
        w, h = (int(p) for p in size.lower().split("x"))
    except ValueError:
        return 512, 512
    return (w, h) if 64 <= w <= 2048 and 64 <= h <= 2048 else (512, 512)


def default_txt2img(prompt: str, checkpoint: str, size: str = "512x512", seed: int | None = None) -> dict:
    w, h = parse_size(size)
    seed = random.randint(0, 2**32 - 1) if seed is None else seed
    return {
        "3": {"class_type": "KSampler", "inputs": {
            "seed": seed, "steps": 20, "cfg": 7.0, "sampler_name": "euler", "scheduler": "normal",
            "denoise": 1.0, "model": ["4", 0], "positive": ["6", 0], "negative": ["7", 0],
            "latent_image": ["5", 0]}},
        "4": {"class_type": "CheckpointLoaderSimple", "inputs": {"ckpt_name": checkpoint}},
        "5": {"class_type": "EmptyLatentImage", "inputs": {"width": w, "height": h, "batch_size": 1}},
        "6": {"class_type": "CLIPTextEncode", "inputs": {"text": prompt, "clip": ["4", 1]}},
        "7": {"class_type": "CLIPTextEncode", "inputs": {"text": DEFAULT_NEGATIVE, "clip": ["4", 1]}},
        "8": {"class_type": "VAEDecode", "inputs": {"samples": ["3", 0], "vae": ["4", 2]}},
        "9": {"class_type": "SaveImage", "inputs": {"filename_prefix": "taos", "images": ["8", 0]}},
    }
