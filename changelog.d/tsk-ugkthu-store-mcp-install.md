### Fixed

- The Store can install catalog MCP plugins: npm plugins install into the app directory with a pinned version and sha512 check, and remote plugins register the hosted endpoint after the licence terms gate.

- npm plugin installs pin the registry and run each attempt in its own staging directory, so a failed attempt cannot damage an existing install and a hostile npmrc cannot redirect dependency fetches; bubblewrap is described as a filesystem-write sandbox with network kept for npm dependencies.
