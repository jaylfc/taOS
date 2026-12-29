# Files (native): the engine

The engine of the native Files app. **There is no page and no program yet**: nothing is installed, nothing new is on
screen and `taos-files` still does not exist. The pages (desktop and phone) are the next card; what they match and what
they leave out is in [PARITY-files.md](../PARITY-files.md).

## Parts

| File | What it does |
|---|---|
| `src/placesengine.*` | The list at the side: `PlacesEngine`, its asking of the controller, refresh and states. |
| `src/placesources.*` | Turns the answers into rows. No requests. |
| `src/placefolder.*`, `placefolder_local.cpp` | `PlaceFolder`: the folder of one place, and the changes a person makes. |
| `src/localfiles.*` | This computer's files: list, new folder, rename, copy, bin. |
| `src/dirwatch.*` | Says when a folder of this computer changed (inotify, no polling). |

`PlaceFolder` is the shared folder engine (`Taos::FileParts::FilesEngine`,
[common/files](../common/files/README.md)), so the shared list and breadcrumb can show it, with sorting, selection and
the dropping of late answers as in the Projects tab.

## The list

Four groups: **Your devices**, **Places**, **Shared**, **Bin**. A row is
`{id, group, parent, name, kind, state, stateText, can, location, lastSeen, isController}`.

- **This computer** is read directly, as the person, and works while the controller is off.
- **The controller** holds My Workspace, and Pictures when `GET /api/files/locations` names it.
- **Every other device** says "Not connected yet": it has no location and nothing to open. It is never an empty folder.
- **Places:** Home, and Pictures, Documents and Downloads as the system names them (XDG); one that does not exist is
  left out. There is no Recent yet.
- **Shared:** shared folders, projects and agent workspaces.
- **Bin:** one row per bin. Nothing can be opened in it yet.

`groups` gives each group's state and words. The controller is asked when the list comes on screen and every 30
seconds while it stays there. When it cannot be reached the names last received stay, marked "taOS is not reachable";
when you are signed out or refused they are taken away. Only names, kinds, states and times are read from an answer:
never an address.

Routes: `GET /api/cluster/workers`, `/api/cluster/this-computer` (through `Taos::Machines`), `/api/files/locations`,
`/api/shared-folders`, `/api/projects`, `/api/agents`. A controller without `this-computer` or without machine ids
still lists, but the computer you sit at may then appear a second time under its own name.

## A folder

`location` is what a row carries: `here:/absolute/folder`, `workspace`, `agent:<name>`, `project:<slug>`, `photos` or
`shared:<name>`. `state` is `loading`, `ready`, `refused` or `error`; `reason` is `empty`, `offline`, `signedout`,
`refused`, `missing` or `error`.

| Place | list | watch | new folder | rename, copy | bin |
|---|---|---|---|---|---|
| This computer | yes | yes | yes | yes | yes |
| My Workspace | yes | yes | yes | yes | yes |
| Agent, project | yes | yes | yes | no | yes |
| Pictures | yes | no | no | no | yes |
| Shared folder | yes | no | no | no | no |

`can` says the same to a page. An action a place does not have sends nothing and says so in `actionError`.

- **Never over an existing file.** A rename on this computer uses the kernel's no-replace rename. A copy is made under
  a name of its own and only gets the real one when it is whole; a failed copy is taken away again.
- **Links** are listed as links (`isLink`). A copy copies the link, the bin takes the link, never what it points at.
- **Dot names** are marked `hidden`; hiding them is the page's choice.
- **Bin** is the freedesktop trash, as `shell/desktop-icons/src/fileops.cpp` uses it. That file cannot be linked from
  an app, so rename and trash are written again here; its copy numbers a taken name, this one refuses it.
- A folder of this computer is read, made into rows and sorted off the GUI thread. A change to a file that stays open
  for writing shows when it is closed.
- A shared folder's sizes come in megabytes with four decimals, so they are right to about a hundred bytes.

## Not here yet

Pages, a command line or agent API for the engine, other devices' files, reading what is in a bin, restoring,
progress and stopping for a long copy, upload and download (the shared parts have those).

## Tests

`ctest -R apps_tst_files` against `tests/fake_files_app.py`: `tst_files_places` (the list), `tst_files_folder` (the
controller's places), `tst_files_local` (this computer, states, late answers, 10 000 names) and `tst_files_actions`.
Each uses a home of its own under the folder the test runs in.
