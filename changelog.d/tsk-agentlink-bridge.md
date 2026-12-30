### Fixed
- Creating an agent on a fresh Debian 13 or Fedora install no longer fails
  with "Proxy devices are forbidden". New agents reach taOS over the
  machine's own Incus bridge: the controller listens on the bridge card for
  the two agent ports (7838 for models, 6972 for the controller), and two
  small forwarders inside the agent keep `127.0.0.1:4000` and
  `127.0.0.1:6969` working as before. No Incus permission is added for the
  `taos` user and no project setting is changed. On the bridge only a running
  agent of yours is answered, and a key or agent token must be that agent's
  own. A machine that already allows proxy devices falls back to them if the
  bridge route cannot be made.
- `taos worker convert-to-lxc` stops before it deletes anything when the agents
  could not be created again (the Incus project forbids proxy devices, or
  Incus cannot say).
### Changed
- The installer, when ufw or firewalld is already active, allows the two agent
  ports on the agents' bridge only. It never turns a firewall on. If you
  enable a firewall later, run the installer again (the command in the README);
  it does this step by itself.
- New agents get MAC and IPv4 filtering on their network card where Incus
  accepts it.
- Upgrade note: agents you already have keep their proxy devices and are not
  touched. If ufw or firewalld is on and you update from inside the app, run
  the installer again (the command in the README) once before creating an
  agent: an update does not run the firewall step, the installer does.
- Upgrade note, going back: an agent created by this release (its record says
  `link: network`) has no route to the controller on 1.0.0-beta.64 or older.
  Stay on this release to keep using it. Only on a machine that already allows
  Incus proxy devices can you instead go back and create the agent again.
