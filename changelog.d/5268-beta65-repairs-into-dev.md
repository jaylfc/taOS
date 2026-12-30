### Security
- The taOS Agent chat, which can act on the whole system, and its file uploads are administrator only. Household members and agent tokens could use them.
- On a single-password install the signed-in owner can again install and change apps, read notifications and see the dashboard activity.
- An agent token can no longer approve or deny a request for more access, or answer a card in Decisions. A grant on a project is approved only by the project's owner or an administrator. Pairing a new taOSc device is approved from a signed-in screen.
- The live chat connection now follows the same membership rule as the rest of chat. Only the author or an administrator can delete a message there.
- Agent tokens can no longer use Mail, including `taosctl mail` run with an agent's token. A grant for agents will come separately.
- A signed-in person can no longer post into a channel they cannot read.
- The dashboard activity list shows your own notifications only.
- The taOS Agent's model key, chat canvas edit tokens and MCP environment values are no longer returned when read.
- **Sharing.** Only the owner of an agent or project, or an administrator, can share it. A share counts while its sender owns the thing; older shares made by somebody else stop working by themselves.
- **Shared folders.** Every folder has an owner. Other household members no longer see, read, change or delete it, and giving an agent access needs control of the folder and of the agent. New: take access away again (`taosctl shared_folders revoke`) and, for administrators, hand a folder to its person (`taosctl shared_folders set-owner`). Folders from before the update stay with the administrator; agents keep the access they had.
- **Project cards.** Reopening a card follows the same rule as closing it: the agent holding it, the author of an unclaimed card, the project lead, the owner or an administrator.
- **Data directory.** Configuration, databases, tokens and logs can be read by the account taOS runs as and no other account on the machine. Older installs are corrected at the next start, and the log names what was changed. Model servers and the memory service keep their access.
- Store service apps now listen on 127.0.0.1 and are opened through the signed-in `/apps/<id>/` address.
  Existing installs move over on the next start with the same port (a running app restarts once).
  An owner can open one app to the network with `PUT /api/apps/<id>/network` (Docker and local LXC apps). An app's own manifest cannot make that choice.
  If an app could not be moved, the owner gets a notification that names it and says why. A paused app has to be resumed first, then restart taOS.
- Apps never receive a cookie that taOS sets, and pages from another address or port can no longer send requests through your signed-in session to Store apps, chat, canvases and agent terminals.
- **Know the limit.** Install only apps you trust. An app opened to the network with `lan: true` can be used by anyone on that network without signing in to taOS. A browser also sends its cookies to every port of the same address, so when you open such an app directly, the app can receive your taOS sign-in and act as you. The same holds for an app opened at `127.0.0.1` or `localhost` with its own port on the taOS machine itself. Open apps through taOS (`/apps/<id>/`) to avoid this.
- Behind a reverse proxy, keep the `Host` header or send `X-Forwarded-Host`; otherwise chat, canvases, terminals and app sockets are refused.
- The backup download (Settings > Backup & Restore) no longer contains secrets from the configuration: provider keys, tokens, passwords, webhook addresses, environment and header values, and keys written inside an address or a command. When in doubt a value is left out, so keep your own copy of your keys.
  Settings > Backup & Restore now says what a backup leaves out.
- Restoring a backup keeps a key saved on this machine only for an entry whose name and address are unchanged. Any other entry comes back without its key, and the answer names it so you can enter the key again. Backups made with an earlier version still restore, but they contain your keys: delete old copies you do not need, and replace keys from a backup you have shared.
- A phone or other paired device shows only the agents of the person it is paired to. Agents that belong to nobody show on an administrator's device.
- The settings export leaves keys and passwords out by the same rules as the backup.

### Changed
- An app package now needs an id of up to 64 lower-case letters, digits, dots, underscores or hyphens. A refused package no longer changes anything on disk.
- Members who used the taOS Agent or the AI helpers in the studio apps now need the administrator.

### Fixed
- Store apps work through `/apps/<id>/`: pages, stylesheets, redirects and cookies that use root paths (`/static/...`) stay inside the app, the text of its scripts is left as it is, the app's own forms post, HTTP Basic sign-in reaches the app, and WebSockets pass through with the same sign-in. Pictures written into a page (`data:` addresses in `srcset`) stay whole, and an app that is still starting, or stops in the middle of a page, gives a clear message instead of a server error.
- The app, agent-dashboard and user-app proxies no longer keep cookies between requests, so one person's app sign-in is never sent on another person's request.
