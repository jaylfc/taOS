### Fixed
- version_header: VersionHeaderMiddleware is now pure ASGI (__init__/__call__) instead of BaseHTTPMiddleware, removing the extra anyio task group and memory-stream hop on every HTTP request and SSE/LLM streaming chunk; header injection behavior is unchanged.
