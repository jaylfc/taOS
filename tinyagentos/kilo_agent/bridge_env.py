"""Keep the Kilo API key out of every environment except kilo-serve's env file."""
from __future__ import annotations


def is_kilo_key_name(name: str) -> bool:
    return name.upper().startswith("KILO_API_KEY")


def scrub_bridge_env(env: dict[str, str]) -> dict[str, str]:
    """Return *env* without any KILO_API_KEY* variable.

    Applied to the container creation env and to any env handed to the bridge,
    so the bridge (which talks to taOStalk and the bus) can never hold the key.
    """
    return {k: v for k, v in env.items() if not is_kilo_key_name(k)}
