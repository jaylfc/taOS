### Fixed

- App install confirmations now ask only the Store socket in this account's own runtime directory (`/run/user/<uid>/taos`). A caller can no longer choose a different directory and have that directory say the person agreed. Survival Studio's approval socket is the same kind of fixed path (`/run/user/<uid>/taos-survival/owner.sock`) and no longer falls back to a shared temporary directory.
