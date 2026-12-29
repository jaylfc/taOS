# SPDX-License-Identifier: AGPL-3.0-or-later
# The bar's window management: KWin's plasma-window-management protocol (../protocols). Included by the bar and
# by the KWin test programs (native/kwin/tests/bar-menus), so both build the very same code.
find_package(PkgConfig REQUIRED)
pkg_check_modules(TAOS_WL_WINDOWS REQUIRED IMPORTED_TARGET wayland-client)
find_program(TAOS_WL_SCANNER wayland-scanner REQUIRED)
set(plasma_xml ${CMAKE_CURRENT_LIST_DIR}/../protocols/plasma-window-management.xml)
set(plasma_gen ${CMAKE_CURRENT_BINARY_DIR}/plasma-windows-gen)
file(MAKE_DIRECTORY ${plasma_gen})
set(plasma_header ${plasma_gen}/plasma-window-management-client-protocol.h)
set(plasma_code ${plasma_gen}/plasma-window-management-protocol.c)
add_custom_command(OUTPUT ${plasma_header} ${plasma_code}
    COMMAND ${TAOS_WL_SCANNER} client-header ${plasma_xml} ${plasma_header}
    COMMAND ${TAOS_WL_SCANNER} private-code ${plasma_xml} ${plasma_code}
    DEPENDS ${plasma_xml} VERBATIM)
add_library(taos_plasma_windows STATIC ${plasma_code} ${plasma_header}
    ${CMAKE_CURRENT_LIST_DIR}/src/appmenu/plasmawindows.cpp ${CMAKE_CURRENT_LIST_DIR}/src/appmenu/plasmawindows.h
    ${CMAKE_CURRENT_LIST_DIR}/src/appmenu/plasmalisteners.cpp ${CMAKE_CURRENT_LIST_DIR}/src/appmenu/windowactions.h)
set_target_properties(taos_plasma_windows PROPERTIES AUTOMOC ON)
target_include_directories(taos_plasma_windows PUBLIC ${CMAKE_CURRENT_LIST_DIR}/src/appmenu PRIVATE ${plasma_gen})
target_link_libraries(taos_plasma_windows PUBLIC Qt6::Core PRIVATE PkgConfig::TAOS_WL_WINDOWS)
