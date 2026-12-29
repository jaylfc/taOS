### Security
- Store service apps now listen on 127.0.0.1 and are opened through the signed-in `/apps/<id>/` address.
  Existing installs move over on the next start with the same port (a running app restarts once).
  An owner can open one app to the network with `PUT /api/apps/<id>/network` (Docker and local LXC apps).
  If an app could not be moved, the owner gets a notification that names it and says why. A paused app has to be resumed first, then restart taOS.

- Apps never receive a cookie that taOS sets, and pages from another address or port can no longer send requests through your signed-in session to Store apps, chat, canvases and agent terminals.
- **Know the limit.** Install only apps you trust. An app opened to the network with `lan: true` can be used by anyone on that network without signing in to taOS. A browser also sends its cookies to every port of the same address, so when you open such an app directly, the app can receive your taOS sign-in and act as you. The same holds for an app opened at `127.0.0.1` or `localhost` with its own port on the taOS machine itself. Open apps through taOS (`/apps/<id>/`) to avoid this.
- Behind a reverse proxy, keep the `Host` header or send `X-Forwarded-Host`; otherwise chat, canvases, terminals and app sockets are refused.

### Fixed
- Store apps work through `/apps/<id>/`: pages, stylesheets, redirects and cookies that use root paths (`/static/...`) stay inside the app, the app's own forms post, HTTP Basic sign-in reaches the app, and WebSockets pass through with the same sign-in.
- The app, agent-dashboard and user-app proxies no longer keep cookies between requests, so one person's app sign-in is never sent on another person's request.
