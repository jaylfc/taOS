"""Run the service: `python -m image_edit` (uvicorn, configured from env)."""

from __future__ import annotations

import logging
import threading

import uvicorn

from . import weights as weights_mod
from .app import create_app
from .config import Settings

logger = logging.getLogger(__name__)

# The models beyond erase (part 3 of #4491) are listed by the service
# only when their weights are really on disk, so something has to put
# them there: this background fetch, once per weights volume (the
# download is resumable and hash-verified, like every fetch here).
# The erase weights keep their part-1 behaviour -- downloaded on the
# first erase -- and every endpoint still fetches its own weights
# lazily if a request arrives before the background fetch finishes.
_BACKGROUND_WEIGHTS = (weights_mod.U2NET, weights_mod.REALESR)


def _fetch_background_weights(settings: Settings) -> None:
    for weights in _BACKGROUND_WEIGHTS:
        try:
            weights_mod.ensure_weights(settings, weights)
        except Exception:
            logger.exception(
                "could not fetch the %s weights in the background", weights.filename
            )


def main() -> None:
    settings = Settings.from_env()
    threading.Thread(
        target=_fetch_background_weights,
        args=(settings,),
        name="image-edit-weights",
        daemon=True,
    ).start()
    uvicorn.run(create_app(settings), host=settings.host, port=settings.port)


if __name__ == "__main__":
    main()
