### Fixed
- New OpenClaw agents can be installed again. Since September every new one stopped with an error, because taOS asked for an OpenClaw version that does not exist. They now get OpenClaw 2026.12.24.
- OpenClaw agents answer again on that version: it refuses to start a conversation without a working folder, and taOS now names one (the agent's home).
- The OpenClaw installer brings the right Node version by itself (24.16 or newer) and replaces one that OpenClaw would refuse, also in a container that already has an older one.
- The ready-made OpenClaw image, which makes new agents start faster, can be built again.
- The fallback installer for Hermes agents asked for a version that does not exist too; it now installs 0.19.0. The usual way of installing Hermes was not affected.
