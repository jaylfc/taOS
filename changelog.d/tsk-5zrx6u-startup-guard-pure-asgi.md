### Fixed
- Startup guard: `_StartupGuardMiddleware` is now plain ASGI middleware instead of `BaseHTTPMiddleware`, so HTTP requests no longer each wrap in an extra anyio task group; once `_startup_complete` is True the guard adds zero per-request overhead (tinyagentos/app.py).
