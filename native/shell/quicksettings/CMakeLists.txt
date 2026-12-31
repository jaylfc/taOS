# SPDX-License-Identifier: AGPL-3.0-or-later
# Quick settings panel: a small static library any shell program can show.

qt_add_library(taosquicksettings_core STATIC
    src/quicktools.cpp src/quicktools.h
    src/quickhost.cpp src/quickhost.h
    src/registerquicksettings.cpp src/registerquicksettings.h
    src/quickswitch.cpp src/quickswitch.h)
target_include_directories(taosquicksettings_core PUBLIC src)
target_link_libraries(taosquicksettings_core PUBLIC
    taos_common taos_usermodel taosbar_core taosdisplay_core taosplugins_core taostoasts_core
    Qt6::Core Qt6::Gui Qt6::DBus Qt6::Qml)

# The QML resource helper lives in its own file so other directories can include() it.
include(${CMAKE_CURRENT_SOURCE_DIR}/QuickSettingsQml.cmake)
