### Added

- Recorded containers on paired workers can become places where a paired device
  starts coding sessions. Each gets a credential of its own
  (`POST /api/cluster/session-place/credential`, signed by the worker) that
  opens only `POST /api/session-place/v1/next` and `.../answer`.
  It works on a worker where the root step was run again
  (`install-collector-helper.sh`, now with `--program`): the root helper then
  installs the program in each ticked container, and the page names what a
  container lacks.
- The program inside the container, as one file for the system's Python
  (`scripts/build_session_start.py`): it fetches orders, starts sessions through
  tuiui and ends them. When taOS has refused it for ten minutes it ends the
  sessions without checks by itself, and the owner reads why.
- What a place may still do follows the ticks, the owner and the record. When
  the last tick goes, sessions without checks are ended, others run on and can
  still be ended, and only then does the credential stop working.
- A place now has a state (`ready`, `setting-up`, `root-step`, `offline`, `off`,
  `not-ticked`). Ordering something at one that is not ready is refused with
  409, the `state` and a sentence for the device, before a PIN is asked for.

### Changed

- Switching off the coding sessions list of a container is refused with 409 and
  the number of sessions without checks that would end there, until it is sent
  again with `?ending=<number>`.
- The removal of a person that was interrupted is finished by the running
  controller, no longer only at the next start.
- Upgrade: two new tables in `session_orders.db`, nothing to do.
