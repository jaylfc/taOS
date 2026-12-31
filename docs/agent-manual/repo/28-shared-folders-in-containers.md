# A shared folder inside a container

A shared folder can be attached into an agent's running container on this
computer (Virtual NAS 2 of 5). Inside the container the folder appears at
`/shared/<name>` as one plain incus disk device named `nas-<folder id>`. The
folder is found by the share's id, never by a path or a name from the caller.

## Who may do it

Only the owner of the share or an administrator, in the API, with
`taosctl shared_folders attach` / `detach`, or through the
`shared_folder_attach` / `shared_folder_detach` skill calls. The container is
found by the taOS record and its own project; an agent that belongs to another
person is refused, and the member list shows that it is not attached and why.

## What is attached, and what is not

- `view`, or `change` on the whole folder: a plain disk device. `change` is
  writable; `view` is `readonly=true`.
- `change` in one folder only: the share is attached read only inside the
  container, and that member writes through the API (upload), and nowhere else.
  The attach answer says so. A second, writable device for the one folder is
  not attached in this version: that folder lies inside the share, so another
  container with change rights could replace it by a link, and incus would
  follow the path again at the next container start, as root.
- The file owners map so the container's normal user can write and no root of
  the host appears: the container's `raw.idmap "both <taos uid> 0"` maps
  container root to the taOS user on the host. A plain device, no shift, and
  the mapping is never changed and a container is never restarted for it.

## Refusals, each with a clear sentence

- A container on another computer: `not possible yet`. Another computer is
  reached only through the API; there is no network mount.
- A container whose `raw.idmap` does not map container root to the taOS user:
  refused, nothing attached. A plain device there would let container root
  write to the host as uid 0.
- A share whose own directory is a link (it lives on another drive):
  `not possible yet`.
- A path in place of an id, or another person's container: refused, nothing
  attached.

## Detach is loud

A denied or failed detach keeps the right counted as still there, the owner
sees it, and the controller tries again. Nothing is reported removed before
incus says the device is gone. An incus that does not answer counts as a
failure, never as "not there".

The routes that change a folder or its members answer `502` when the change is
done but a container did not follow: `still_attached` names the containers,
`reasons` says what incus answered. taOS brings the whole folder in line again
after 5 s, 30 s, 2 min and then every 10 min, by the rights of that moment.

## The devices follow

A member added, changed or removed, a folder renamed, given away, binned or
restored: the devices follow at once, and after a restart of the controller. A container that is off is brought in line too,
because a disk device is configuration and is read when the container next
starts. Reconcile touches only devices named `nas-<number>` and only on
containers from taOS's own records, and at the start of the controller it does
not hold up the start. Two reconciles at once are held apart by one lock per
container.

| Verb | Route |
|---|---|
| `attach ID AGENT` | `POST /api/shared-folders/{id}/containers` |
| `detach ID AGENT` | `DELETE /api/shared-folders/{id}/containers/{agent}` |

The member list (`members ID`) shows, for each agent member, whether its
container carries the folder and, when it does not, why.
