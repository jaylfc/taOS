### Added

- Native apps: ComfyUI (the official Comfy Desktop app) installs from the Store into a new "Image generation" app group (`image-gen`) and uses a chosen NVIDIA card for CUDA. New `gpu-compute` grant (one Incus gpu device per chosen PCI address, `nvidia.runtime` set on the group), `taos-appgroups placement set|get|clear` to choose the card and an optional per-group memory cap (no cap by default), manifest `default_group` and `limits.memory`, and a `remove-apt-source` recipe step that deletes a vendor package's own apt source.
