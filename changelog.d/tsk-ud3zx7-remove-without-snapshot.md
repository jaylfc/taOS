### Fixed

- **Agents can be removed and restored again on every install.** On installs
  where the container service does not allow snapshots (seen on Debian 13),
  Remove answered with an error and left the agent stopped but still listed.
  Remove now keeps the stopped container itself as the archive: it stays off,
  also after a restart of the machine, and Restore brings the same container
  back with its files. Remove no longer changes any setting of the container
  service. Where snapshots work, archiving is as before.
- **A failed Remove no longer leaves an agent stopped as if nothing had
  happened.** The agent is started again, or, if its access had already been
  withdrawn, listed as failed with "Removing did not finish. Try Remove again."
  If the container service does not answer, nothing is changed.
- **Restore** of a half made agent brings it back as failed without starting it,
  and a restore that fails keeps the archive so that it can be tried again.
  Restoring an agent that never had a container now says so.
- **A restore that is interrupted**, for example by a restart of the service, can
  be run again, also several times in a row. If the container's autostart cannot
  be put back, the agent is restored, the answer carries a warning, and taOS
  tries again at its next start. Restore now also works when the container is in
  another project than the default one.
- **Deleting an archive for good while it is being restored** no longer leaves an
  agent without its container: the two take turns, and a restored agent stays.
- **Removing two agents at the same time:** when one of the two fails, the other
  no longer comes back into the list.
- **Purging** an archive that never had a container no longer deletes the
  container of a later agent with the same name.

### Changed

- The internal name of a removed agent stays taken until the archive is purged.
  A new agent with the same name is shown with the name you typed and gets the
  next free internal name, for example `gardener-2`. JSON import refuses the
  name.
- Nothing to do on upgrade: existing archives load, restore and purge as
  before. To go back to an earlier version, restore or purge kept containers
  first: an earlier version cannot restore them.
- A restore that is cut off, for example by a power cut, no longer brings an agent back that cannot answer: its container gets the new model key before the agent is listed again. When a key does not reach the container, the answer of the restore says so.
- Removing, restoring and deleting for good now take turns, so two of them at the same moment cannot leave an archived agent running or without its marks. A start of taOS no longer finishes an old restore over a later removal, and it also finds containers that carry the agent's display name.
- Deleting a removed agent for good keeps its entry in the list when its container could not be deleted, and says why, so that it can be tried again. A removal cut off at any point no longer loses whether the agent starts with the machine.
