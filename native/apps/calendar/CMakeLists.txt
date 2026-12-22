# SPDX-License-Identifier: AGPL-3.0-or-later
# Native Calendar app (MC3)
#   cmake -S native/apps -B <build> -G Ninja -DCMAKE_PREFIX_PATH=<qt> ...
#   ninja taos-calendar

taos_add_native_app(
    APP_ID my.taos.calendar
    DISPLAY_NAME Calendar
    COMMENT "Native taOS Calendar — Week grid, Popover, Drag/Move, AT-SPI"
    VERSION 0.1
    CATEGORIES Office;Utility
    QML_MAIN qml/Main.qml
    QML_FILES
        qml/WeekGrid.qml
        qml/EventCard.qml
        qml/EventPopover.qml
        qml/Sidebar.qml
        qml/PhoneLayout.qml
        qml/Toolbar.qml
        qml/EventSheet.qml
        qml/qmldir
    SOURCES
        src/engine.cpp
        src/engine.h
        src/types.cpp
        src/types.h
        src/fmt.cpp
        src/fmt.h
        src/register.cpp
    LIBS taosqt
)

add_subdirectory(tests)
