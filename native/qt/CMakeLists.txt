# SPDX-License-Identifier: AGPL-3.0-or-later
cmake_minimum_required(VERSION 3.21)
project(taos-qt VERSION 0.1.0 LANGUAGES CXX)

# Qt 6.8 (Debian) is the floor; the code is written against that API and must
# keep building on 6.12. Deprecated Qt API is an error from 6.8 on.
set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_AUTOMOC ON)
# The shell's shared theme/Style code (native/shell/common) is built before the
# strict Qt flags below and reused by the QML entry point.
find_package(Qt6 6.8 REQUIRED COMPONENTS Core Gui)
if(EXISTS ${CMAKE_CURRENT_SOURCE_DIR}/../shell/common/CMakeLists.txt)
  set(TAOS_COMMON_DIR ${CMAKE_CURRENT_SOURCE_DIR}/../shell/common)
  add_subdirectory(${TAOS_COMMON_DIR} taos_common)
  set_target_properties(taos_common PROPERTIES POSITION_INDEPENDENT_CODE ON)
endif()
# The window engine core (sway IPC, window model, minimise / restore / full size) backs the title bar.
if(EXISTS ${CMAKE_CURRENT_SOURCE_DIR}/../shell/window/core/CMakeLists.txt AND NOT TARGET taos_window_core)
  add_subdirectory(${CMAKE_CURRENT_SOURCE_DIR}/../shell/window/core taos_window_core)
endif()
add_compile_definitions(QT_DISABLE_DEPRECATED_BEFORE=0x060800 QT_NO_CAST_FROM_ASCII
                        QT_NO_CAST_TO_ASCII QT_NO_URL_CAST_FROM_STRING)

find_package(Qt6 6.8 REQUIRED COMPONENTS Core Gui Network Test)
# Qt Quick is optional so the library and its tests build on a host without
# the QML development files; the demo and the QML registration need it.
find_package(Qt6 6.8 QUIET COMPONENTS Qml Quick QuickControls2)

enable_testing()
list(APPEND CMAKE_MODULE_PATH ${CMAKE_CURRENT_SOURCE_DIR}/cmake)
set(TAOS_APP_TEMPLATE_DIR ${CMAKE_CURRENT_SOURCE_DIR}/app)
include(TaosNativeApp)

# ---- the Rust side: libtaos_client_ffi.a (also used by the dock, shell/dock) ---
include(TaosClientFfi)

add_subdirectory(taosqt)
add_subdirectory(tools)
add_subdirectory(tests)
if(Qt6Quick_FOUND AND Qt6QuickControls2_FOUND)
  add_subdirectory(demo)
else()
  message(STATUS "Qt Quick / QuickControls2 not found: taos-native-demo is not built")
endif()
