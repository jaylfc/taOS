# Cluster app: storage areas

Status: design, 2026-12-15. Supersedes the earlier storage plan (attach plus roles per device). Fits the container plan agreed the same day: agents and
engines run in disposable incus containers whose state lives on persistent volumes, and those volumes
are what this document places.

## What the person gets

One place, the Cluster app's **Storage** section, to see every drive and share on every machine in
their cluster, and to decide what each one holds: models, agents, apps, the controller, memory,
backups, files, media. It reads like a well-made storage settings pane: a capacity bar per area
coloured by what is on it, plain names, and one guided flow to add a drive. Everything a power user
needs (filesystem, mount options, pool drivers, health data, jobs, the API call behind each button) is
one switch away in **Advanced**.

## Words

- **Storage area**: a drive, partition or network share that taOS manages. Named by the person
  ("Media drive", "NAS backups"), shown with make, model, size and the machine it is in.
- **Content**: a kind of thing taOS stores. Each content kind lives in one or more areas.
- **Home for a content kind**: the area where NEW data of that kind lands on that machine.

## Content kinds and where they may live

The spine of the design. The filesystem decides what can safely live on an area; the UI greys out
what is not allowed and says why in one line.

| Content | btrfs + LUKS (default) | ext4 (+ LUKS) | ZFS (adopt only) | Shared with Windows (VeraCrypt NTFS) | exFAT (adopt only) | NFS / SMB share | Why |
|---|---|---|---|---|---|---|---|
| Models | yes | yes | yes | yes (kernel ntfs3) | yes | yes (warn: slower to load) | large read-mostly files |
| Model archive | yes | yes | yes | yes | yes | yes | cold copies |
| Agent and app state (incus custom volumes) | yes | yes (warn: no snapshots or quotas) | yes | no | no | no | needs POSIX ownership, idmapped mounts, local locking |
| Container base images (disposable) | yes | yes | yes | no | no | no | rebuilt from golden images, never backed up; fastest local disk |
| Controller (databases, config) | yes (no-CoW folder) | yes | yes | no | no | no | live SQLite needs local POSIX locking |
| Memory (taOSmd stores) | yes (no-CoW folder) | yes | yes | no | no | no | live SQLite and vector indexes |
| Backups | yes | yes | yes | yes | yes | yes | written by taOS, always encrypted at rest |
| Files (primary home) | yes | yes | yes | no | no | no | needs POSIX names, modes and symlinks; phones cache from it |
| Media and generated files | yes | yes | yes | yes | yes | yes | ordinary files |
| Scratch and caches | yes | yes | yes | no | no | no | tools expect POSIX semantics |

exFAT and FAT32 drives (most new USB sticks and disks) can be adopted for models, backups and media;
FAT32 is refused for models (4 GB file limit). ZFS pools are adopted, never created.

Rules behind the table:
- On btrfs, live databases go in a folder created with copy-on-write off (`chattr +C` before any
  file exists); consistency comes from the SQLite online backup API, not filesystem snapshots.
- Shared with Windows drives use the kernel `ntfs3` driver; the UI warns that Windows Fast Startup
  must be off, since it leaves the drive marked dirty.
- Live databases (controller, memory, agent and app state) never live on NTFS or a network share.
- Remote and community areas only ever hold encrypted data (standing ruling).
- A backup is never placed only on the same physical drive as the data it protects; the UI warns and
  suggests a drive on another machine.

## The Storage section

Desktop: sidebar item **Storage** in the native Cluster app. Phone: the same content as a list screen,
one area per row, sheets for actions.

**Overview** (default):
- A cluster total bar at the top ("31 TB across 3 machines, 18 TB free"), segmented by content kind
  with a legend.
- A warning pill when any single machine's area is over 85% full (a cluster total hides a full Pi).
- One card per storage area, grouped by machine: name, make and model, size, free space, a bar
  showing what is actually stored there by content kind, a "Default for ..." badge where new data of
  a kind lands, a lock icon when encrypted, a health dot, and **Eject** for removable drives.
- **Where new data goes**: the one place to change homes. Each content kind with its home area per
  machine and a **Change** button. On the phone, a Drives | Categories switch shows the two views.

**Add storage area** (guided sheet):
1. **Choose**: drives taOS found (never the system disk, never read-only disks, never a disk the
   person marked as off-limits), or **Network share** (server, share name, sign-in).
2. **Prepare or keep**:
   - **Recommended**: encrypted, with snapshots and checksums (btrfs + LUKS). Unlocks automatically
     with this machine.
   - **Shared with Windows**: encrypted, readable from Windows through the taOS companion
     (VeraCrypt NTFS).
   - **Keep what is on it**: adopt the drive as it is, no formatting. Offered when the drive already
     has a filesystem.
3. **What is it for?**: content checkboxes filtered live by the choice in step 2, nothing pre-ticked;
   ineligible kinds are shown greyed with the reason.
4. **Confirm**: a summary in plain words; formatting needs the person to type the area's name.

Adopting is two steps (choose, then what it is for).

Then a progress card; the person can close the sheet and watch it under Activity.

**Change where something lives**: picking a new home offers two choices: "New items only" (instant)
or "Move everything" (a job: copy, verify checksums, switch, then remove the old copy only after a
health check). Agents and apps move with their containers stopped, one at a time, each one coming
back up before the next goes down, so the cluster never loses all its agents at once.

**Advanced** (one switch, remembered per person):
- filesystem, mount point, mount options, encryption type, unlock method, key location
- incus pool name and driver for agent and app areas
- SMART health and temperature
- per-machine placement overrides
- jobs log with full output
- for every action, the matching API call and `taosctl` command, so agents and scripts can do it too

## How it works

**Inventory.** Each machine reports its drives on register and on change (udev, slow poll fallback):
stable id (filesystem UUID, else WWN or serial), model, serial, transport, size, filesystem, label,
encryption, mount point, managed flag, content kinds, health. The controller merges this into a
`storage_areas` table. Collection uses `lsblk --json` and `/sys/block`, argument lists, no shell.

**Root helper.** All privileged steps go through one small root helper with a closed verb list:
`adopt`, `mount`, `unmount`, `format`, `unlock`, `lock`, `mount-share`, `poweroff`. Device ids are
checked against the inventory. Never sudo from the web process. Workers run the same helper, called
only by the controller over the signed worker channel.

**Mounting safely.** Every managed mount uses `nofail`, `x-systemd.device-timeout=30s` and
`noatime` (plus `discard=async` on SSDs); a drive that arrives late (USB) is unlocked and mounted by a
udev-triggered unit. Empty mount-point folders are made immutable (`chattr +i`) so an unplugged drive
never lets data silently fill the system disk or SD card.

**Encryption and unlock.** Each encrypted area gets a random key file under
`/etc/taos/storage-keys/<area>.key` (root only), and a systemd unit that unlocks and mounts it at
boot. That is only safe when the system disk itself is encrypted: on a machine with an unencrypted
root (most Pi SD cards) taOS says so plainly and offers network unlock from the controller instead
(the key never rests on that machine). LUKS for btrfs and ext4; VeraCrypt for Shared with Windows. The
VeraCrypt tool is a third-party download: taOS fetches the official signed package, verifies its
signature, and asks the person to accept its licence on first use. Keys stay root-only on the machine
and are never copied into the general secrets store. The Windows companion receives a Shared with
Windows key only through an explicit, owner-approved pairing step. The person is offered a recovery
copy (print or save) during setup.

**Wiring each content kind.** Existing knobs, no parallel mechanisms:
- Models: the machine's models root (`TAOS_MODELS_ROOT`, read by `models_root()`), made a stored
  setting the controller can change without a restart.
- Model archive: `TAOS_ARCHIVE_ROOT`.
- Agent and app state: incus custom volumes in a pool on the area, attached to disposable containers
  built from golden images (the hybrid container plan). Moving an agent moves only its state volume
  and attaches it to a fresh container. Desktop apps run in lightweight sandboxes, not containers:
  their data folders are ordinary state on a POSIX area.
- Container base images: a pool on the fastest local disk; never backed up.
- Controller and memory: the data directory and taOSmd store paths; moving them is a maintenance job
  that pauses writers, copies with the SQLite online backup API, switches, and resumes.
- Backups: the backup destination; the backup job takes consistent snapshots of every database.
- Files: the person's primary home (see the file sync design: one home holds everything, other
  devices cache).
- Media and scratch: Files locations.

**API.** All admin only, each with a `taosctl storage ...` twin:

| Route | Purpose |
|---|---|
| `GET /api/storage/areas` | inventory, filter by machine |
| `POST /api/storage/areas/{id}/adopt` | manage an existing filesystem without formatting |
| `POST /api/storage/areas/{id}/prepare` | format and encrypt (typed confirmation token) |
| `POST /api/storage/shares` | add a network share (credentials go to the secrets store) |
| `PUT /api/storage/content/{kind}` | set the home area for a content kind per machine; `move: true` starts a job |
| `POST /api/storage/areas/{id}/detach` | refuses while content lives there |
| `GET /api/storage/jobs` | prepare and move jobs with progress |

## Phases

1. **See and adopt** (first, smallest useful slice, this week): the engine first, then the face.
   1a. Local inventory, `adopt`, and a stored, hot-reloaded models root (plus archive and backups
       homes), through the API and `taosctl storage`. This alone lets existing data drives, including an
       encrypted Shared with Windows drive, hold models.
   1b. The native Cluster app shell with just the Storage section over that API (desktop and phone),
       built from the shared native components.
   1c. Inventory from workers, so every machine's drives show.
2. **Add storage area**: the guided sheet with Recommended and Shared with Windows preparation,
   unlock at boot, recovery copy of the key.
3. **Agents and apps on chosen areas**: incus pools on areas; new containers land there; move jobs.
4. **Controller and memory placement** with the maintenance-job move.
5. **Network shares**.
6. **Backups across machines** (erasure-coded shards that rebuild when a machine disappears) and the
   primary home for file sync.

## Decided (2026-12-15)

1. A newly added drive holds nothing until the person chooses: no content is pre-ticked in step 3.
2. Key recovery: setup offers a recovery copy to save or print, and an optional escrow copy in the
   person's taOS account, encrypted with their password, off by default.
