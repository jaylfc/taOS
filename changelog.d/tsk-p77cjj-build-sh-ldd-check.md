### Fixed
- build.sh: ldd check 5 now matches carried libraries by exact soname (libwayland-server.so.0, libwayland-client.so.0, libwayland-cursor.so.0, libwayland-egl.so.1, libdrm.so.2, libpixman-1.so.0, libwlroots-0.20.so, libscenefx-0.5.so) instead of broad regex, fixing false positive for libdrm_amdgpu.so.1
