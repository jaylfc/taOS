### Fixed
- Converted SecurityHeadersMiddleware from BaseHTTPMiddleware to pure ASGI middleware, eliminating an extra anyio task group and stream hop per request.
