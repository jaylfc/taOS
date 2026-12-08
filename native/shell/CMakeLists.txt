# SPDX-License-Identifier: AGPL-3.0-or-later
cmake_minimum_required(VERSION 3.21)
project(taos-shell VERSION 0.1.0 LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_AUTOMOC ON)

# The Qt prefix and the LayerShellQt prefix come from CMAKE_PREFIX_PATH
# (see dev-build.sh); nothing machine specific lives in this tree.
find_package(Qt6 6.8 REQUIRED COMPONENTS Core Gui Qml Quick Test Network DBus)
find_package(LayerShellQt REQUIRED)

enable_testing()

set(TAOS_COMMON_DIR ${CMAKE_CURRENT_SOURCE_DIR}/common)
add_subdirectory(common)
add_subdirectory(display)
add_subdirectory(plugins)
add_subdirectory(bar)
add_subdirectory(bluetooth)
# The first taOS plugin, built here and shipped as a package the Store offers (never installed for everyone).
add_subdirectory(${CMAKE_CURRENT_SOURCE_DIR}/../plugins/org.taos.airpods plugins-airpods)
add_subdirectory(greeter)
add_subdirectory(window)
add_subdirectory(overview)
add_subdirectory(dock)
add_subdirectory(frame)
add_subdirectory(launcher)
add_subdirectory(notifyd)
add_subdirectory(appgroups)
# tsk-6q742s: the idle-blockers daemon + its ctest selector (`ctest -R idle-blockers`).
# Standalone-buildable (native/shell/idlewatch has its own project()), but registered
# here so the shell ctest run and CI execute it.
add_subdirectory(idlewatch)

# The lock screen unit test lives with the component it tests (native/kwin/lock), not
# here; register it so the shell ctest run (and CI) executes it. Pure QML via
# qmltestrunner, no compilation.
add_subdirectory(${CMAKE_CURRENT_SOURCE_DIR}/../kwin/lock/tests kwin-lock-tests)

# Shell session entry point test (needs only a POSIX sh).
add_test(NAME session-script
    COMMAND sh ${CMAKE_CURRENT_SOURCE_DIR}/tests/test-session.sh
            ${CMAKE_CURRENT_SOURCE_DIR}/taos-shell-session)
set_tests_properties(session-script PROPERTIES TIMEOUT 120)

install(PROGRAMS taos-shell-session DESTINATION bin)

# Themes that ship as plain folders (not inside the binaries): found through the theme directories like any other
# person's theme, so they prove a theme needs no rebuild.
install(DIRECTORY themes/ DESTINATION share/taos/themes)
