### Added

- **A desktop update can be installed while nobody is signed in.** For a computer you reach over ssh, or one standing at
  the login screen. It is put in place at once and says "Installed. It starts at the next sign-in."
  - How to use it: as the administrator, `sudo /usr/lib/taos/update/taos-desktop-update check` shows the version offered,
    then `sudo /usr/lib/taos/update/taos-desktop-update install <commit>` installs it. `taos-desktop-update status` shows
    where it stands. Signed in, Settings > Software update works as it did.
  - Before anything is switched, the login screen and every program of the new version are started off screen. If the
    login screen does not run on the files once they are in place, everything goes back at once.
  - The next sign-in, by anyone, tries the new version. If the desktop does not come up and the sign-in ends, the
    earlier version is back before you try again. If the screen just stays black, restart the computer: it goes back
    during that start. The history then says how it ended.
  - Going back lands on the last version somebody signed in to, also after several updates in a row with nobody signed
    in, and "Go back" does the same.
  - Limits: the first update of a computer still needs you signed in. An account without administrator rights cannot
    update while nobody is signed in, also not through a password window. A desktop that starts and breaks later counts
    as started: use "Go back". The same goes for a single part: a new version whose top bar (or another one piece) stops
    at once is kept, because what counts is that the desktop session started, not each part. The part is restarted
    again and again and then left off for five minutes at a time. On a computer set up from the source tree no message
    says so: it is just missing.
  - Upgrade: this is in the `taos-update` package (0.2.0), which a desktop update does not replace and which is not
    part of the download. Build it from the source tree with `sh distro/build-debs.sh --only taos-update`, copy it
    over and install it once: `sudo apt install ./taos-update_0.2.0_all.deb`.

### Fixed

- A computer with more than one person signed in, where it cannot be told whose desktop to restart, is now told so
  before the download instead of after the update has been put in place and taken out again.
- Two updates in a row with only the first bringing no new sign-in files, and nobody signing in between, now put the
  sign-in files of both back when they have to.
- If the new login screen died so fast that the system stopped restarting it, it is started again after going back.
