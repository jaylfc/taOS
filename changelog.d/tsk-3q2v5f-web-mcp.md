### Changed

- MCP servers has the new look: the servers stand in a list with a search field, sorted by running, failed and stopped, and the chosen one opens beside it. On a phone the list comes first and a server opens as its own page. A right click or a long press on a server offers Open, Start or Stop, Restart and Uninstall.
- Giving access says in one sentence what the agent or group may do before you confirm. Switching off "Allow all tools" without naming a tool is refused; it used to allow every tool.
- The log shows the lines from before you opened it, stays where you are reading, and has a button to go back to the newest line.

### Fixed

- The live log goes on after 1000 lines and after a restart of the server; it used to fall silent (tsk-bghtom).
- **The MCP app works with installed servers.** It stopped with an error as soon as one was installed, because it expected other answers than the controller gives. Servers now appear with their name, description and state.
- Permissions shows who really has access. It always said that no agent had any.
- Environment values can be saved. The page shows the names that are set; a saved value is never shown again, only replaced.
- Saving a server's configuration no longer replaces the hidden values under "env" with the word "[redacted]".
- A list that cannot be loaded says so and offers to try again, instead of looking empty. Nothing can be saved over settings that were not loaded.
