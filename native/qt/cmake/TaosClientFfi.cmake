# SPDX-License-Identifier: AGPL-3.0-or-later
# The Rust side of the controller client: the imported static library `taos_client_ffi` and the cargo run that makes it.
# Shared by native/qt (libtaosqt, the apps) and native/shell/dock (which links the same client statically).
include_guard(GLOBAL)
set(TAOS_NATIVE_DIR ${CMAKE_CURRENT_LIST_DIR}/../..)
set(TAOS_CARGO_TARGET_DIR ${CMAKE_CURRENT_BINARY_DIR}/cargo-target CACHE PATH "cargo target dir (share one between build trees to avoid rebuilding the Rust side)")
set(TAOS_FFI_LIB ${TAOS_CARGO_TARGET_DIR}/release/libtaos_client_ffi.a)
option(TAOS_CARGO_OFFLINE "Pass --offline to cargo (use the vendored/cached crates)" OFF)
set(TAOS_CARGO "cargo" CACHE STRING "cargo executable (rustup shim is fine)")
set(_offline_flag "")
if(TAOS_CARGO_OFFLINE)
  set(_offline_flag --offline)
endif()
# Cargo decides what is stale; this target always runs it (a no-op is fast).
file(GLOB_RECURSE _ffi_sources CONFIGURE_DEPENDS
     ${TAOS_NATIVE_DIR}/taos-client/src/*.rs ${TAOS_NATIVE_DIR}/taos-client-ffi/src/*.rs)
add_custom_command(
  OUTPUT ${TAOS_FFI_LIB}
  COMMAND ${CMAKE_COMMAND} -E env CARGO_TARGET_DIR=${TAOS_CARGO_TARGET_DIR}
          ${TAOS_CARGO} build --release -p taos-client-ffi ${_offline_flag} -j 2
  WORKING_DIRECTORY ${TAOS_NATIVE_DIR}
  DEPENDS ${_ffi_sources} ${TAOS_NATIVE_DIR}/taos-client-ffi/Cargo.toml
          ${TAOS_NATIVE_DIR}/taos-client/Cargo.toml ${TAOS_NATIVE_DIR}/Cargo.lock
  COMMENT "cargo build taos-client-ffi (release)"
  VERBATIM)
add_custom_target(taos_client_ffi_build DEPENDS ${TAOS_FFI_LIB})
add_library(taos_client_ffi STATIC IMPORTED GLOBAL)
set_target_properties(taos_client_ffi PROPERTIES
  IMPORTED_LOCATION ${TAOS_FFI_LIB}
  INTERFACE_INCLUDE_DIRECTORIES ${TAOS_NATIVE_DIR}/taos-client-ffi/include)
add_dependencies(taos_client_ffi taos_client_ffi_build)
find_package(Threads REQUIRED)
set_property(TARGET taos_client_ffi PROPERTY INTERFACE_LINK_LIBRARIES
  Threads::Threads ${CMAKE_DL_LIBS} m)
