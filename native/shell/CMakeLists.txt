# SPDX-License-Identifier: AGPL-3.0-or-later
cmake_minimum_required(VERSION 3.21)
project(taos-shell VERSION 0.1.0 LANGUAGES C CXX)

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_AUTOMOC ON)

# The Qt prefix and the LayerShellQt prefix come from CMAKE_PREFIX_PATH
# (see dev-build.sh); nothing machine specific lives in this tree.
find_package(Qt6 6.8 REQUIRED COMPONENTS Core Gui Qml Quick Test Network DBus)
find_package(LayerShellQt REQUIRED)

# LayerShellQt 6.6 added Window::setScreen(QScreen*) and Window::setDesiredSize(QSize);
# the distro's 6.3.x library does not have them. Probe the API instead of trusting the
# version number: the define is set only when the found library really exposes both.
include(CheckCXXSourceCompiles)
set(CMAKE_REQUIRED_LIBRARIES LayerShellQt::Interface)
check_cxx_source_compiles("
#include <LayerShellQt/Window>
#include <QSize>
int main() {
    LayerShellQt::Window *w = nullptr;
    w->setDesiredSize(QSize());
    w->setScreen(nullptr);
    return 0;
}
" TAOS_LSQ_NEW_WINDOW_API)
unset(CMAKE_REQUIRED_LIBRARIES)
if(TAOS_LSQ_NEW_WINDOW_API)
    add_compile_definitions(TAOS_LSQ_NEW_WINDOW_API)
    message(STATUS "LayerShellQt: new Window API available (setScreen/setDesiredSize); building with it")
else()
    message(STATUS "LayerShellQt: old Window API (no setScreen/setDesiredSize); building with the pre-6.6 code path")
endif()

enable_testing()

set(TAOS_COMMON_DIR ${CMAKE_CURRENT_SOURCE_DIR}/common)
add_subdirectory(common)
add_subdirectory(display)
add_subdirectory(plugins)
add_subdirectory(pairing)
add_subdirectory(bar)
add_subdirectory(quicksettings)
add_subdirectory(bluetooth)
# The first taOS plugin, built here and shipped as a package the Store offers (never installed for everyone).
add_subdirectory(${CMAKE_CURRENT_SOURCE_DIR}/../plugins/org.taos.airpods plugins-airpods)
add_subdirectory(greeter)
add_subdirectory(window)
add_subdirectory(overview)
add_subdirectory(dock)
add_subdirectory(frame)
add_subdirectory(launcher)
add_subdirectory(powermenu)
add_subdirectory(notifyd)
add_subdirectory(pilld)
add_subdirectory(piecehost)
add_subdirectory(desktop-icons)
add_subdirectory(toasts)
add_subdirectory(overview-desktop)
add_subdirectory(appgroups)
# The screensaver program (native/scene), started by taos-power. It needs Qt 6.12; its tests build from
# native/scene on their own. OFF is for the phone's bundle: Alpine has no libOpenGL, which the program links
# (a stopgap until it draws with OpenGL ES, tsk-ox5fyf).
option(TAOS_BUILD_SCENE "Build the screensaver program taos-saver-host" ON)
if(NOT TAOS_BUILD_SCENE)
    message(STATUS "TAOS_BUILD_SCENE is OFF: taos-saver-host is not built")
elseif(Qt6_VERSION VERSION_GREATER_EQUAL 6.12)
    set(TAOS_SCENE_TESTS OFF)
    add_subdirectory(${CMAKE_CURRENT_SOURCE_DIR}/../scene scene)
else()
    message(STATUS "Qt ${Qt6_VERSION} is older than 6.12: taos-saver-host is not built")
endif()

# The lock screen unit test lives with the component it tests (native/kwin/lock), not
# here; register it so the shell ctest run (and CI) executes it. Pure QML via
# qmltestrunner, no compilation.
add_subdirectory(${CMAKE_CURRENT_SOURCE_DIR}/../kwin/lock/tests kwin-lock-tests)

# Shell session entry point test (needs only a POSIX sh).
add_test(NAME session-script
    COMMAND sh ${CMAKE_CURRENT_SOURCE_DIR}/tests/test-session.sh
            ${CMAKE_CURRENT_SOURCE_DIR}/taos-shell-session)
set_tests_properties(session-script PROPERTIES TIMEOUT 120)

# shell.env is carried over by a parser that refuses what it does not understand.
add_test(NAME shell-env-rewrite
    COMMAND sh ${CMAKE_CURRENT_SOURCE_DIR}/tests/test-shell-env-rewrite.sh ${CMAKE_CURRENT_SOURCE_DIR}/../shell-env-rewrite.sh)
set_tests_properties(shell-env-rewrite PROPERTIES TIMEOUT 120)

install(PROGRAMS taos-shell-session DESTINATION bin)

# Themes that ship as plain folders (not inside the binaries): found through the theme directories like any other
# person's theme, so they prove a theme needs no rebuild.
install(DIRECTORY themes/ DESTINATION share/taos/themes)
