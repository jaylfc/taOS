### Added

- Native desktop releases now carry a signed record of what they are. For each merge on `native`, CI publishes `update-manifest.json` (commit, build number, SHA-256 of the desktop bundle and of the session package, changes in plain words) with a GitHub build attestation beside it. This is what the coming Software update page verifies before it installs anything; until it has run once on `native`, there is nothing a desktop can verify. No action is needed from anyone, and no key is stored.
- The `taos-desktop-session` package published with a release has a version that grows with every build (`0.2.1+r<run>`), so an update can tell it apart from the installed one.
