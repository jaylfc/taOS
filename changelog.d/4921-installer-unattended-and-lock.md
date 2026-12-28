### Fixed

- The installer no longer stops without a message on Fedora and Arch when it runs without a terminal, for example from a setup script.
- An update through the installer no longer fails at the desktop build when the running older version rebuilds its desktop at the same moment.
- On Fedora the installer now starts Incus after installing it. Before, creating the first agent failed because Incus was not running.
- Running the installer again now finishes an Incus setup that an earlier run left incomplete. An Incus you set up yourself stays unchanged, also when you stopped it; the installer then says that agents need it running. An Incus that stops answering during the run is not set up again. After starting or restarting Incus the installer waits up to about a minute for it to answer.
- The installer now tries the memory service (qmd) download again when the connection drops, instead of stopping the whole install.
- On systems that give root no ID range, such as Fedora, the installer now adds one that does not overlap an existing range. Before, Incus ran there but refused to create any agent. A last line without a newline in those files is left whole.
- The installer no longer stops on Alpine at the Python packages. It asked for a version of onnxruntime that does not exist for Alpine; now it uses the one Alpine provides.
