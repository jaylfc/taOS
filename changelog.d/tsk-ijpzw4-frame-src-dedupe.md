### Fixed

- The browser-proxy origin in the `frame-src` CSP directive was listed twice whenever the request scheme was http or https (the middleware emitted `http://`, `https://` and the request scheme for the same host:port). It now emits exactly one token per scheme; framing behaviour is unchanged (tsk-ijpzw4).
