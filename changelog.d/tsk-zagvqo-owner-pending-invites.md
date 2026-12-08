### Fixed

- **Non-admins see the pending invites they created in the Agents app (#2067 follow-up)** — the pending-invites section used the admin-only cross-project aggregate, so a person who is not an admin saw none of the invites they had created. A non-admin owner now reads the pending invites they created from the new per-owner endpoint GET /api/agents/invites/pending/mine, with the same exclusions as the aggregate: pin hashes and expired invites are never returned, collab invites excluded. Admins keep the aggregate.
