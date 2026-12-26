### Added

- The gpu-compute grant and placement now pass through any graphics card, not just an NVIDIA one: AMD and Intel cards are listed and installed into a group by PCI address (the host's ROCm/oneAPI runtime and the render node supply the compute path), the Store shows and installs a gpu-compute app on a host without NVIDIA, and the appgroups README, CLI usage and ComfyUI description no longer assume CUDA.
