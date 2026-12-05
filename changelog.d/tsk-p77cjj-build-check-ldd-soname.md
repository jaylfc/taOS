### Fixed

- `native/compositor/build.sh` check 5 now matches carried libraries by exact soname, so distro-provided `libdrm_amdgpu` (pulled in by Mesa) no longer causes a false failure on Alpine.
