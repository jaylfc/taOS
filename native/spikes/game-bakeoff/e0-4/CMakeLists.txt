# SPDX-License-Identifier: AGPL-3.0-or-later
# E0-4 spike: Qt Quick 3D first-person slice with the physics module inside a
# window of the shared taOS components. Throwaway program: this directory is
# not referenced by any parent CMakeLists.txt and is excluded from the native
# build. Configure it standalone:
#   cmake -S native/spikes/game-bakeoff/e0-4 -B build/e0-4 -DCMAKE_PREFIX_PATH=<Qt 6 with Quick3D>
#   cmake --build build/e0-4 -j2
# Needs Qt 6.8 or later with the QtQuick3D and QtQuick3DPhysics modules.
cmake_minimum_required(VERSION 3.21)
project(taos-spike-e0-4 VERSION 0.1.0 LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_AUTOMOC ON)

find_package(Qt6 6.8 REQUIRED COMPONENTS Core Gui Quick)
find_package(Qt6 QUIET COMPONENTS Quick3D Quick3DPhysics)
if(NOT Qt6Quick3D_FOUND OR NOT Qt6Quick3DPhysics_FOUND)
  message(STATUS "e0-4: Qt Quick 3D or Qt Quick 3D Physics not found, spike not configured")
  return()
endif()

get_filename_component(TAOS_REPO_ROOT "${CMAKE_SOURCE_DIR}/../../../.." ABSOLUTE)

add_executable(taos-spike-e0-4 main.cpp)
target_sources(taos-spike-e0-4 PRIVATE qml/main.qml)
target_compile_definitions(taos-spike-e0-4 PRIVATE
  "TAOS_REPO_ROOT=\"${TAOS_REPO_ROOT}\""
  QT_DISABLE_DEPRECATED_BEFORE=0x060800
  QT_NO_CAST_FROM_ASCII QT_NO_CAST_TO_ASCII QT_NO_URL_CAST_FROM_STRING)
target_link_libraries(taos-spike-e0-4 PRIVATE
  Qt6::Core Qt6::Gui Qt6::Quick Qt6::Quick3D Qt6::Quick3DPhysics)

# Import paths for the shared QML modules: Taos.Style (native/qt/style) and
# Taos.Apps (native/apps/common/qml). Provided to main.cpp at runtime through
# TAOS_REPO_ROOT so the tree can be checked out anywhere.
