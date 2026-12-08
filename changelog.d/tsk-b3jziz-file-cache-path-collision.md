### Fixed

- File cache content paths no longer collide: cached files are now named by sha256 of the normalized path, so "a/b" and "a__b" store distinct contents. Paths that are empty, absolute, or contain "." or ".." segments are rejected with ValueError and never touch the cache directory.
