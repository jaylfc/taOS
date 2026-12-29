"""Guess what a model is for from its name (moved out of routes/models.py)."""
from __future__ import annotations


def _infer_purpose(model_name: str) -> str:
    """Guess the model's purpose from its name."""
    name = (model_name or "").lower()
    if any(k in name for k in ["embed", "e5", "bge", "nomic"]):
        return "embeddings"
    if any(k in name for k in ["sd", "stable-diffusion", "sdxl", "flux", "dreamshaper", "lcm", "pixart"]):
        return "image-generation"
    if any(k in name for k in ["whisper", "stt"]):
        return "speech-to-text"
    if any(k in name for k in ["tts", "kokoro", "piper", "bark"]):
        return "text-to-speech"
    if any(k in name for k in ["vision", "llava", "moondream", "blip"]):
        return "vision"
    if any(k in name for k in ["code", "deepseek", "qwen-coder", "codellama"]):
        return "code"
    return "chat"
