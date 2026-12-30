### Fixed

- **A restored agent answers again**: Restore gave the agent a new token and a new model key, but its services kept the old, revoked ones, so taOS refused the agent for good. taOS also kept listing it as stopped, and chat said "is not running". Restore now puts the new values where the services read them and restarts those. Agents that were restored earlier are repaired at the next start of taOS, or by pressing Start.
- When that does not succeed, Restore and Start say so, and Start tries it again.
- **No agent comes back without its model key**: when no new key can be made, or the container does not take it, Restore stops and the agent stays among the removed ones, to be restored again. Before, it came back and never answered.
- **An agent whose Restore was cut off comes back by itself**: when taOS was stopped in the middle of a Restore, the agent stayed switched off and its chat stayed in the archive. The next start of taOS now does everything that was left.
- What a Restore could not finish is tried again: a container that did not start, a chat that could not be brought back, credentials that could not be written. The answer says which it was, and "Start all" repeats the credentials too. An agent you switched off yourself stays off, also when you do it while taOS is still finishing its Restore.
