### Security
- Store service apps now listen on 127.0.0.1 and are opened through the signed-in `/apps/<id>/` address.
  Existing installs move over on the next start with the same port (a running app restarts once).
  An owner can open one app to the network with `PUT /api/apps/<id>/network` (Docker and local LXC apps).

### Fixed
- Store apps work through `/apps/<id>/`: pages, stylesheets, redirects and cookies that use root paths (`/static/...`) stay inside the app, the app's own forms post, HTTP Basic sign-in reaches the app, and WebSockets pass through with the same sign-in.
- The app, agent-dashboard and user-app proxies no longer keep cookies between requests, so one person's app sign-in is never sent on another person's request.
