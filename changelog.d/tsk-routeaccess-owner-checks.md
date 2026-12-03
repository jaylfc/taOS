### Fixed

- Agent base-image import, delete and prefetch now require an admin.
- Coding workspaces record who created them; only that person, their agents and admins can open or list a workspace. Workspaces from earlier versions have no recorded creator and stay admin-only.
- Starting a shell shortcut now requires owning the agent (or being an admin), not only the shell capability.
- Music prompts that begin with a dash are treated as text, not as options.
