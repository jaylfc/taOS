### Fixed

- The desktop shell no longer hits the authenticated backend before sign-in: the server notification feed, the bell-open refresh fetch, and the real-time event stream (SSE) now wait for LoginGate to confirm an authenticated session, so an unauthenticated load or the moment after a logout no longer fires GET /api/notifications or opens EventSource /api/events/stream against a 401, and both tear down cleanly on logout and reconnect on the next login (tsk-jbr7cm).
