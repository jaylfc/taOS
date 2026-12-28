### Added

- Agent registry move between controllers: `taosctl agent-registry export` on a machine that ran its own controller, `import` on the controller (admin only, canonical ids and handles unchanged, 409 with nothing written on any clash, re-runs are a no-op), then `mark-moved` on the source so it points at the controller instead of serving the agents.
