# native/spikes

Throwaway programs for bounded spikes: one session, one question, numbers as
the output. Nothing under this directory is referenced by the native build
(`native/qt`, `native/apps` and their CMakeLists never mention `spikes`), and
the shared qmllint run covers `apps shell qt` only, so a spike can never fail
CI or ship in a build.

Spikes for the game bake-off live under `game-bakeoff/e0-n/` and are deleted
once the bake-off report lands. This is not a home for permanent code.
