# Service-account contract

Status: owner-approved direction (taOS #2073, step-5 slice of the service-account
epic, decided by Jay 2026-12-09: "CARD the service-account doc + taosmd.service
unit template"). This document is the repo-side contract; `tests/test_service_units.py`
is its enforceable slice.

Every systemd unit template shipped under `scripts/systemd/` must state the
account it runs as, either with an explicit `User=` line or by being declared a
root or user-session unit below. A new unit that picks an account silently is a
defect: the 2026-07-20 production incident behind #2073 came from taosmd, qmd and
rkllama drifting under whatever account happened to install them.

## The `taos` system account

The installer creates a dedicated unprivileged system account for the long-running
services (`scripts/install-server.sh`, `ensure_taos_user`):

```
useradd -r -M -s /usr/sbin/nologin -d "$INSTALL_DIR" taos
```

`-r` makes it a system account, `-M` skips the home directory, and the nologin
shell means it cannot be used for interactive login. The account needs access to
the incus and docker sockets (group membership) but no elevated privileges beyond
that. The installer itself still runs as root (via `sudo bash`); only the
resulting systemd units drop to `taos`.

The target install location is `$INSTALL_DIR` (default `$HOME/tinyagentos`,
override `TAOS_INSTALL_DIR`). The epic's later step-5 follow-up moves the install
to `/opt/taos`; that move is NOT done by this card (doc + template only), and the
contract below is written so the paths survive the move (they are all expressed
relative to `$INSTALL_DIR` or substituted at install time).

## Rights on the data directory

`tinyagentos/data_permissions.py` closes the data directory to every other
account at each start and logs what it changed: files in it are 0600, folders and
the directory itself 0700. It repeats this every five minutes for entries made
later. New databases and `config.yaml` are created 0600.
Rights are only ever taken away. Kept for other services: `models/` and
`llama-cpp/` (a model server may run as the installing user; the directory then
stays passable, 0711, but not listable), folders with the setgid bit,
`collections/` and files of another group (qmd indexes, the console secret), and anything
another account owns. A new service that must read something under the data
directory as another account belongs in that list, with a test.

## Account per unit

| Unit | Account | How it is set | Notes |
|---|---|---|---|
| `tinyagentos.service` | `taos` (system) | `User=TAOS_USER` placeholder, installer substitutes `taos` | The controller. System unit on Linux; a user-unit fallback exists for no-sudo installs (that fallback deletes the `User=`/`Group=` lines and inherits the running user). |
| `tinyagentos-rebuild-desktop.service` | `taos` (system) | `User=TAOS_USER` placeholder, installer substitutes `taos` | Async desktop-bundle rebuild after a controller update (#807). |
| `taosmd.service` | `taos` (system) | `User=taos` literal | NEW in this card. The shared taOSmd memory / A2A bus. Runs as `taos` so the bus no longer drifts under the installing account (#2073). |
| `qmd.service` | installer's user (deviation) | `User=__TAOS_USER__` placeholder, installer substitutes `${SUDO_USER:-root}` | DEVIATION, see below. The shared model provider (embed / rerank / expand). |
| `rkllama.service` | login user (linger) | no `User=` line; user-session unit | Runs under the logged-in user via `loginctl enable-linger`, on RK3588 boards. Not a system unit. |
| `taos-maint.service` | `root` | no `User=` line; root-owned oneshot | Signed maintenance runner (`/usr/local/sbin/taos-maint`). Root by construction: it verifies release signatures and writes to `/etc`, `/usr`, `/var`. |
| `taos-rk3588-perf.service` | `root` | no `User=` line; root-owned oneshot | SoC devfreq/NPU tuning helper. Root by construction: it writes kernel devfreq governors. |

## The qmd deviation (recorded, not silently accepted)

`qmd.service` is the one long-running service that does NOT run as `taos`. The
installer substitutes its `__TAOS_USER__` placeholder with `${SUDO_USER:-root}`
(the invoking sudo user, or root on a direct root login), not the `taos` system
account. This is a deliberate deviation with a practical reason: qmd is also used
by tools outside the `taos` account's reach, and running it as the installing
user keeps it usable during development and on single-user boards where the `taos`
account has no data-dir ownership yet.

The cost of the deviation is exactly the drift #2073 documents: on a host where
qmd was installed by a different account than the one that later reads its index,
the SQLite index files end up owned by the wrong account. The contract does NOT
force qmd onto `taos` in this card (that is a behaviour change to a live service
and needs its own slice), but the deviation is recorded here so the account
choice is deliberate and testable, and so a future slice can align qmd to `taos`
without re-deriving the rationale. `tests/test_service_units.py::NO_USER_UNITS`
and the contract table above are the record.

## Paths

- Install tree: `$INSTALL_DIR` (default `$HOME/tinyagentos`; the epic's later
  step moves this to `/opt/taos`).
- Controller data: `$INSTALL_DIR/data`.
- taosmd data: `$INSTALL_DIR/data/taosmd` (the `TAOSMD_DATA_DIR` default in
  `taosmd.service`; overridable via `/etc/default/taosmd`).
- qmd data root: `$INSTALL_DIR/data` (`__TAOS_DATA_DIR__`, substituted at install
  time; qmd confines every `dbPath` a caller sends to this root).
- Agent memory indexes: `$INSTALL_DIR/data/agent-memory/<agent>/index.sqlite`.

## Scope limits of this card

Steps 2-4 of the epic are Pi-side operations and out of scope here. The `/opt/taos`
move is NOT performed in-repo by this card (doc + unit template only); the contract
is written so the paths survive that move. No live service is restarted or altered
by this card.