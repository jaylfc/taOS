### Fixed

- Switching the update channel in Settings > Updates no longer fails with a
  bare `git` exit 128 on a clone that tracks only one branch. The branch
  switch now fetches the target explicitly into
  `refs/remotes/origin/<branch>` (`git fetch origin
  +refs/heads/<branch>:refs/remotes/origin/<branch>`), which works on every
  clone shape, instead of relying on a bare `git fetch origin <branch>` that
  writes no remote-tracking ref under a narrow `remote.origin.fetch` refspec.
  A branch that does not exist on the remote, and a network failure, each
  return a plain-English reason (404 / 502) instead of an opaque 500.
  (tsk-oqv3ue)
