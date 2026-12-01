### Fixed
- Keep the old install-tree models directory (`<tree>/models`) as a read-only extra scan location so models placed by pre-migration installers remain discoverable after the models root moves to `data_dir/models` (#4605).
