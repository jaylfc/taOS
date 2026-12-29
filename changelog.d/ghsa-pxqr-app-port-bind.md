### Security
- Store service apps now listen on 127.0.0.1 and are opened through the signed-in `/apps/<id>/` address.
  Existing installs move over on the next start with the same port (a running app restarts once).
  An owner can open one app to the network with `PUT /api/apps/<id>/network` (Docker and local LXC apps).
