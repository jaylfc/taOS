# SPDX-License-Identifier: AGPL-3.0-or-later
# taos-power-menu: the small Restart / Power off window of the phone's power key.
# The menu's rules (menu.cpp) and its socket (ipc.cpp) are a library, so the tests drive the code the program runs.
add_library(taos_powermenu STATIC src/menu.cpp src/menu.h src/ipc.cpp src/ipc.h)
target_include_directories(taos_powermenu PUBLIC src)
target_link_libraries(taos_powermenu PUBLIC taos_common Qt6::Core Qt6::DBus Qt6::Network)

set(TAOS_POWERMENU_QML qml/PowerMenu.qml qml/MenuButton.qml qml/Glyph.qml)
function(taos_powermenu_qml target)
    qt_add_resources(${target} powermenu_resources PREFIX /taos/powermenu BASE ${CMAKE_CURRENT_SOURCE_DIR}
        FILES ${TAOS_POWERMENU_QML})
    target_link_libraries(${target} PRIVATE taos_powermenu taos_common Qt6::Quick Qt6::Qml Qt6::Gui)
endfunction()

qt_add_executable(taos-power-menu src/main.cpp src/host.cpp src/host.h)
taos_powermenu_qml(taos-power-menu)
target_link_libraries(taos-power-menu PRIVATE LayerShellQt::Interface)
install(TARGETS taos-power-menu RUNTIME DESTINATION bin)

# Offscreen pictures for review (not installed).
qt_add_executable(taos-power-menu-shots EXCLUDE_FROM_ALL tests/shots.cpp)
taos_powermenu_qml(taos-power-menu-shots)

qt_add_executable(tst_powermenu tests/tst_powermenu.cpp tests/fakebus.h)
taos_powermenu_qml(tst_powermenu)
target_link_libraries(tst_powermenu PRIVATE Qt6::Test)
target_compile_definitions(tst_powermenu PRIVATE TAOS_POWER_MENU_BIN="$<TARGET_FILE:taos-power-menu>"
    TAOS_SHELL_THEMES="${CMAKE_CURRENT_SOURCE_DIR}/../themes")
add_dependencies(tst_powermenu taos-power-menu)
add_test(NAME tst_powermenu COMMAND tst_powermenu)
set_tests_properties(tst_powermenu PROPERTIES ENVIRONMENT "QT_QPA_PLATFORM=offscreen;QT_QUICK_BACKEND=software;LC_ALL=C" TIMEOUT 120)
