### Fixed

- Notices about one person's agent or permission now carry that person's `user_id`, so they reach only the agent's owner instead of broadcasting to every account.
- Covers a rename, a failed deploy or import, a permission question, an agent's own `notify_user` notice, a paused-agent alert, a disk-quota warning, a restart timeout or resume, and a per-agent knowledge item.
- An agent with no owner, or whose owner's account no longer exists, reaches the first admin; a machine-level row (OS update, whole-system status) still broadcasts.
