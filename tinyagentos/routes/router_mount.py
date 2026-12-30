"""Mount one route module's router on the app, importing it lazily."""
from __future__ import annotations

import importlib


def mount_router(app, module_name, csrf=None, optional=False):
    """Import one router module lazily and mount it (file-size ratchet)."""
    try:
        module = importlib.import_module(module_name)
    except ImportError:
        if optional:
            return
        raise
    app.include_router(module.router, dependencies=csrf)
