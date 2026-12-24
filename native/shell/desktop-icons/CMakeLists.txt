# SPDX-License-Identifier: AGPL-3.0-or-later
# taos-desktop-icons: the icon desktop (Home, Trash, ~/Desktop) on a layer surface per output, plus its CLI.
# The logic is a static library so the tests link the very code the binary runs. Desktop entry parsing comes from
# the dock's core library (one parser for the shell; moving it into common is planned once the dock work settles).
find_package(Qt6 REQUIRED COMPONENTS Quick Qml)

add_library(taosdesktopicons_core STATIC
    src/iconsettings.cpp src/iconsettings.h
    src/grid.cpp src/grid.h
    src/desktopitems.cpp src/desktopitems.h
    src/fileops.cpp src/fileops.h
    src/mimeapps.cpp src/mimeapps.h
    src/desktopmenu.cpp src/desktopmenu.h
    src/desktopcontroller.cpp src/desktopcontroller.h
    src/desktopmodel.cpp src/desktopmodel.h
    src/desktopipc.cpp src/desktopipc.h
    src/desktopcli.cpp src/desktopcli.h
    src/iconprovider.cpp src/iconprovider.h)
target_include_directories(taosdesktopicons_core PUBLIC src)
target_link_libraries(taosdesktopicons_core PUBLIC taos_common taos_iconwatch taosdock_core Qt6::Core Qt6::Gui Qt6::Network Qt6::Quick Qt6::Qml)
target_compile_definitions(taosdesktopicons_core PUBLIC TAOS_DESKTOP_ICONS_VERSION="${PROJECT_VERSION}")

set(TAOS_DESKTOP_ICONS_QML
    qml/Desktop.qml qml/IconTile.qml qml/RenameField.qml qml/MenuOverlay.qml qml/MenuPanel.qml
    qml/MenuRow.qml qml/MenuGlyph.qml qml/Symbol.qml qml/PropertiesCard.qml)

qt_add_executable(taos-desktop-icons src/main.cpp src/desktopmanager.cpp src/desktopmanager.h)
qt_add_resources(taos-desktop-icons desktop_icons_resources
    PREFIX /taos/desktop-icons
    BASE ${CMAKE_CURRENT_SOURCE_DIR}
    FILES ${TAOS_DESKTOP_ICONS_QML} icons/trash.svg icons/trash-full.svg icons/app.svg)
target_link_libraries(taos-desktop-icons PRIVATE taosdesktopicons_core LayerShellQt::Interface)
install(TARGETS taos-desktop-icons RUNTIME DESTINATION bin)

function(taos_desktop_icons_test name)
    qt_add_executable(${name} tests/${name}.cpp)
    target_link_libraries(${name} PRIVATE taosdesktopicons_core Qt6::Test)
    target_compile_definitions(${name} PRIVATE TAOS_DESKTOP_ICONS_BIN="$<TARGET_FILE:taos-desktop-icons>"
        TAOS_DESKTOP_ICONS_QML_DIR="${CMAKE_CURRENT_SOURCE_DIR}/qml")
    add_test(NAME ${name} COMMAND ${name})
    set_tests_properties(${name} PROPERTIES ENVIRONMENT "QT_QPA_PLATFORM=offscreen;LC_ALL=C" TIMEOUT 120)
endfunction()
taos_desktop_icons_test(test_icongrid)
taos_desktop_icons_test(test_iconsettings)
taos_desktop_icons_test(test_desktopitems)
taos_desktop_icons_test(test_desktopmenu)
taos_desktop_icons_test(test_desktopcli)
add_dependencies(test_desktopcli taos-desktop-icons)
taos_desktop_icons_test(test_desktopqml)
target_link_libraries(test_desktopqml PRIVATE Qt6::Quick Qt6::Qml)
