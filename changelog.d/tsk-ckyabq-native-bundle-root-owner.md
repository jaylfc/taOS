### Fixed

- Native bundle: pack archive entries as root:root (numeric 0/0) and refuse group- or world-writable files, so unpacking into / keeps system ownership. Upgrade note: a machine that already unpacked an older bundle gets the right owner when the next bundle is unpacked over it.
