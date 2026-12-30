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
- After switching branches, the update check and the background update probe
  still see the tracked branch's new commits. On a clone that tracks only one
  branch, the old bare fetch left `refs/remotes/origin/<branch>` stale, so an
  install could never see an update again after a branch switch. All four
  fetch sites (the switch, the update check, the update probe, and the update
  apply) now go through one `fetch_branch` helper that fetches the target into
  its remote-tracking ref with an explicit refspec, under `LC_ALL=C` so a
  translated git reports a missing branch the same way.
- The plain-English reasons no longer contain git commands. A branch that is
  gone now reads "The version '<branch>' is no longer offered. Pick another
  one." and a network failure reads "Could not reach the update server. No
  changes were made."; the raw git output goes to the log, not the screen. A
  repository-level "not found" is no longer misread as a missing branch.
- A switch refused because local changes could not be saved now reports the
  documented `local` failure kind (a plain 400), matching its documentation.
  (tsk-oqv3ue)
- The update check no longer refuses a clone of a single branch
  ("narrow refspec configuration"): every fetch names its branch itself, so
  such an install updates like any other.
- Local changes that do not fit the new version stay in the stash and the new
  version is built from clean files. Before, the switch could end in an error
  or rebuild from files with conflict markers.
- A fetch that fails on this computer (a leftover lock, no space, missing
  rights) is no longer reported as an unreachable update server. An
  unreachable server is no longer reported as an unknown branch.
