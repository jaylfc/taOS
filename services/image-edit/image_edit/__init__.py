"""taOS image-edit service (part 1 of #4491: erase, CPU only).

A small standalone FastAPI service that replaces the archived
IOPaint back end. It runs in its own venv/container (installed by a
later part of #4491); this package is the service itself.
"""

__version__ = "0.1.0"
