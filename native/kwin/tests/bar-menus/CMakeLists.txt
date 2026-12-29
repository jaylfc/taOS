# SPDX-License-Identifier: AGPL-3.0-or-later
# The two programs of test_bar_menus_kwin.py, built against the system's Qt (the one the desktop ships): the
# bar's own window tracker, menu registrar and controller without a face, and a small Qt Widgets program.
cmake_minimum_required(VERSION 3.25)
project(taos_bar_menus_kwin C CXX)
set(CMAKE_CXX_STANDARD 20)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_AUTOMOC ON)
find_package(Qt6 REQUIRED COMPONENTS Core Gui DBus Widgets)

set(BAR ${CMAKE_CURRENT_SOURCE_DIR}/../../../shell/bar/src)
set(COMMON ${CMAKE_CURRENT_SOURCE_DIR}/../../../shell/common)
include(${BAR}/../windows.cmake)

add_executable(barprobe barprobe.cpp
    ${BAR}/appmenu/appinfo.cpp ${BAR}/appmenu/appinfo.h
    ${BAR}/appmenu/appmenucontroller.cpp ${BAR}/appmenu/appmenucontroller.h
    ${BAR}/appmenu/appmenutitles.cpp ${BAR}/appmenu/windowmenu.cpp
    ${BAR}/appmenu/menupairing.cpp ${BAR}/appmenu/menupairing.h
    ${BAR}/appmenu/menuregistrar.cpp ${BAR}/appmenu/menuregistrar.h
    ${BAR}/appmenu/menurows.cpp ${BAR}/appmenu/menurows.h
    ${BAR}/appmenu/windowtracker.cpp ${BAR}/appmenu/windowtracker.h
    ${COMMON}/menu/menumodel.cpp ${COMMON}/menu/menumodel.h ${COMMON}/menu/menucaps.h
    ${COMMON}/menu/dbusmenuclient.cpp ${COMMON}/menu/dbusmenuclient.h
    ${COMMON}/applaunch.cpp ${COMMON}/decisionstarget.cpp)
target_include_directories(barprobe PRIVATE ${BAR} ${BAR}/appmenu ${COMMON} ${COMMON}/menu)
target_link_libraries(barprobe PRIVATE taos_plasma_windows Qt6::Core Qt6::Gui Qt6::DBus)

add_executable(menuapp menuapp.cpp)
target_link_libraries(menuapp PRIVATE Qt6::Widgets)
