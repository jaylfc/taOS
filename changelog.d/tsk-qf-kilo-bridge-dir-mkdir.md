### Fixed
- deployer: pushing a framework bridge package into a fresh container failed with "Failed to open target file /tmp/<framework>_bridge/<name>" because the target directory did not exist; push_framework_bridge_dir now creates /tmp/<framework>_bridge (mkdir -p) before the first push and raises if that fails.
