### Fixed

- SecurityHeadersMiddleware emitted the browser-proxy origin twice in every frame-src Content-Security-Policy header; the proxy origin now appears once each for http and https.
