### Fixed

- The native desktop bundle now contains the library its apps share (`libtaosqt`). Without it none of the apps (Settings,
  Store, Messages, Projects and the rest) could start on a fresh install. The installer had reported success while
  copying nothing; it now stops if the library does not arrive.
- Survival Studio and its `taos-survival-cli` command now start: the bundle carries the offline library reader they are
  built against (`libzim.so.8` with its ICU libraries), which Debian 13 does not provide, together with its licence texts
  in `/opt/taos/apps/licenses`. The bundle download grows by about 18 MB, mostly the ICU data.
- Every release of the desktop bundle now also carries the source archives of the GPL library in it (libzim, exact version,
  with its patches and our build scripts), named with their checksums in `/opt/taos/apps/licenses/SOURCES.txt`. A release
  with a source archive missing is not published.
- The AirPods plugin program no longer looks for Qt in the build machine's folders; it uses `/opt/taos/qt/lib`.

### Changed

- The desktop session package (`taos-desktop-session` 0.2.1) now requires the system libraries the desktop bundle needs
  (audio, graphics, Wayland, X11, fonts, TLS and others). Upgrade note: on a machine that already has the desktop,
  install the new package (re-run the distribution setup) before or after unpacking the new bundle so apt brings in any
  that are missing. Nothing is restarted.
- Developers: CI now builds the bundle on pull requests to `native` and fails it when any program or plugin needs a
  library that is neither in the bundle nor required by the installer. Publishing is a separate job on `native` only.
