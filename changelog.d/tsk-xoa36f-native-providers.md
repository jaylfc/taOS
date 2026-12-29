### Added

- **Providers app on the native desktop (tsk-xoa36f)**: a new app, "Providers" (`my.taos.providers`,
  `taos-providers`), for the AI services and programs agents get their models from. Until now this
  existed only in the web app.
  - What it shows: providers in three groups (online services, on the controller, on other machines),
    each with its state in words and a mark, and a page with the answer time, the key, the address,
    which agents use it and its models with search.
  - What it can do: check now, switch on or off, replace or add a key, change the address, start and
    stop the programs taOS looks after and set when they stop, add a service or a program in your
    network, and remove a provider after asking. Members can read it and are offered no change.
  - How keys are handled: a key is never shown, spoken or written into a message. It leaves its field
    once sent. If it cannot be saved nothing is added, and a key saved by an add that then fails is
    removed again. A saved key that another provider uses is never deleted.
  - Where: `native/apps/providers/`, the client in `native/taos-client/src/providers.rs`, and what
    matches the web app and what differs in `native/apps/PARITY-providers.md`.
  - Upgrade: it comes with the native desktop update and appears in the launcher. No controller change;
    it works with controller 1.0.0-beta.59.
  - Limitations: whether a key works is only known when the controller reports that it found models
    with it. There is no "Where do I find my key?" link yet.
- **Native client: providers and their keys**: the operations `providers.*` and `secrets.*` in
  `taos-client`, its C interface and the Qt wrappers. A provider row says `has_inline_key` when its key
  is in the controller's settings file; the value is dropped while the row is read.
- **Shared parts**: the confirm sheet can hold a second choice under its words. The switches are the
  shared `TaosSwitch`, which shows what is stored and asks before it moves.
