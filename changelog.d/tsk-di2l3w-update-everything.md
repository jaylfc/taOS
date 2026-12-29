### Added

- One update for your controller and all your workers. Start it once and taOS first updates the controller, then each worker, one after the other, always to exactly the same version. The plan is saved before the controller restarts and goes on by itself afterwards.
- A worker counts as done only when it says itself that it runs the new version, says it is healthy, and offers every engine, service and capability it had before. Trying again after such a failure checks all of it once more. If one does not come back right, taOS stops there, tells you what happened, and leaves every later worker on its earlier version. You choose: try again, leave this one out, or stop here.
- A worker whose disk is full still goes back to its earlier version when an update fails. If it could not keep how the update ended, it says "failed" after its restart and does not run the update again, also when it was stopped while it was still going back.
- An update a worker could not record as started is not run at all until it can be recorded, so it never runs twice.
- Work goes first. A worker with a running job finishes it before it is updated and gets no new job until the update has been checked. If that takes longer than 30 minutes you are asked; the job is never cut off. "Cancel drain" is refused for a worker that is being updated: taOS lets it work again itself after the check.
- A worker that is switched off does not hold up the others. It is updated when it is back, up to two weeks later. If the controller itself was off for more than a day, the update is stopped and you start a new one. A worker that already has this version, or a newer one, is left as it is.
- If you remove a worker while it is being updated, its row is closed and the others go on. Another computer you pair under the same name never gets the order of the old one.
- `taosctl update all`, `status`, `retry`, `leave-out` and `stop`. Only the owner or an admin can start or decide; agents can read how far it is.
- Not there yet: a screen for it in the web and native desktop, and the update of desktops and phones in the same plan. They update the way they did until now.

### Changed

- "Update all workers" (`taosctl cluster update-all`) uses the same plan with the workers only. It answers as before, with one difference: when a worker fails, the workers after it are no longer updated. Workers that are off at that moment are skipped, as before. While another update is going, for example of the whole cluster, it says so and starts nothing. Before, a worker that never came back was even counted as updated.
- Workers now say which version they run. A worker from before this release cannot do that yet: it is shown as "waits for a person" until the worker installer has been run on it once more.
- A worker on macOS, or one that runs from a folder you set up yourself, has no update helper. The plan says so when it gets there and you update that worker by hand and leave it out.

### Fixed

- Workers could not update themselves at all: the update looked for the program one folder too deep, and its helper looked in the home of the root user. Both now use the folder where the worker is installed. This also needs the worker installer to be run once more on each worker.

### Security

- A worker takes an update order only when the controller signed it for that worker. Somebody in between on the network cannot make up, change or repeat one.
- The worker's update helper no longer works as root inside the worker's own folder. It does so as the user who owns that folder and uses root only to restart the service. An undone update leaves no files behind any more that belong to root.
