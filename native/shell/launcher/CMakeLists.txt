# SPDX-License-Identifier: AGPL-3.0-or-later
# taos-launcher: the keyboard summoned search panel, and taos-search, the same engine on the command line.
# The engine (providers, ranking, calculator, desktop entries, frecency, IPC) is a static library with no
# GUI in it, so the unit tests and the CLI link the very code the daemon runs.
add_library(taos_search_core STATIC
    src/types.h src/provider.h
    src/fuzzy.cpp src/fuzzy.h src/desktopentry.cpp src/desktopentry.h
    src/frecency.cpp src/frecency.h src/calc.cpp src/calc.h
    src/units.cpp src/units.h
    src/providers.cpp src/providers.h src/providers_more.cpp src/providers_more.h
    src/config.cpp src/config.h src/agents.h src/fileindex.cpp src/fileindex.h
    src/engine.cpp src/engine.h
    src/runner.cpp src/runner.h src/jsonio.cpp src/jsonio.h
    src/setup.cpp src/setup.h src/ipc.cpp src/ipc.h
    src/appmenu.cpp src/appmenu.h src/actionmenu.cpp src/actionmenu.h)
target_include_directories(taos_search_core PUBLIC src)
target_link_libraries(taos_search_core PUBLIC Qt6::Core Qt6::Network taos_applaunch)
set_target_properties(taos_search_core PROPERTIES POSITION_INDEPENDENT_CODE ON)

add_executable(taos-search cli/search_main.cpp)
target_link_libraries(taos-search PRIVATE taos_search_core)
install(TARGETS taos-search RUNTIME DESTINATION bin)

# The controller and row model (no window in them) are a library so the tests drive the real thing.
add_library(taos_launcher_ui STATIC src/menunav.cpp src/menunav.h src/menucontroller.cpp src/menucontroller.h src/controller.cpp src/controller.h src/pointergate.cpp src/pointergate.h src/rowmodel.cpp src/rowmodel.h
    src/iconprovider.cpp src/iconprovider.h)
target_include_directories(taos_launcher_ui PUBLIC src)
target_link_libraries(taos_launcher_ui PUBLIC taos_search_core taos_iconwatch Qt6::Gui Qt6::Quick)

# The QML of the launcher, one list for the daemon, the renders and the window tests.
set(TAOS_LAUNCHER_QML
    qml/Launcher.qml
    qml/HoverArea.qml
    qml/Glass.qml
    qml/ResultRow.qml
    qml/ActionsView.qml
    qml/Monogram.qml
    qml/AppIcon.qml
    qml/AppTile.qml
    qml/AppRow.qml
    qml/SectionLabel.qml
    qml/PinnedGrid.qml
    qml/AllApps.qml
    qml/RecentRow.qml
    qml/MenuFooter.qml
    qml/ContextSheet.qml
    qml/ActionsList.qml
    qml/MenuCentered.qml
    qml/MenuAnchored.qml
    qml/MenuRing.qml
    qml/MenuText.qml
    qml/MenuPhone.qml
    qml/PhoneDrawer.qml
    qml/PhoneTile.qml
    qml/PhoneDock.qml
    qml/PhoneLetters.qml
    qml/PhoneButton.qml
)

qt_add_executable(taos-launcher src/main.cpp src/host.cpp src/host.h)
qt_add_resources(taos-launcher launcher_resources
    PREFIX /taos/launcher
    BASE ${CMAKE_CURRENT_SOURCE_DIR}
    FILES ${TAOS_LAUNCHER_QML})
target_link_libraries(taos-launcher PRIVATE taos_launcher_ui taos_search_core taos_common Qt6::Quick Qt6::Qml Qt6::Gui LayerShellQt::Interface)
target_compile_definitions(taos-launcher PRIVATE TAOS_LAUNCHER_VERSION="${PROJECT_VERSION}")
install(TARGETS taos-launcher RUNTIME DESTINATION bin)
install(FILES sway/48-taos-launcher.conf DESTINATION share/taos/sway.d)

# Offscreen renders for review (not installed).
qt_add_executable(taos-launcher-shots EXCLUDE_FROM_ALL tests/render_shots.cpp)
qt_add_resources(taos-launcher-shots shots_resources
    PREFIX /taos/launcher
    BASE ${CMAKE_CURRENT_SOURCE_DIR}
    FILES ${TAOS_LAUNCHER_QML})
target_link_libraries(taos-launcher-shots PRIVATE taos_launcher_ui taos_search_core taos_common Qt6::Quick Qt6::Qml Qt6::Gui)
target_compile_definitions(taos-launcher-shots PRIVATE TAOS_LAUNCHER_FIXTURES="${CMAKE_CURRENT_SOURCE_DIR}/tests/fixtures" TAOS_APP_ICONS_DIR="${CMAKE_CURRENT_SOURCE_DIR}/../../apps/icons")

qt_add_executable(launcher_test_phone_shots tests/launcher_test_phone_shots.cpp)
target_link_libraries(launcher_test_phone_shots PRIVATE Qt6::Test Qt6::Gui)
target_compile_definitions(launcher_test_phone_shots PRIVATE TAOS_LAUNCHER_FIXTURES="${CMAKE_CURRENT_SOURCE_DIR}/tests/fixtures" TAOS_LAUNCHER_SHOTS_BIN="$<TARGET_FILE:taos-launcher-shots>")
add_dependencies(launcher_test_phone_shots taos-launcher-shots)
add_test(NAME launcher_test_phone_shots COMMAND launcher_test_phone_shots)
set_tests_properties(launcher_test_phone_shots PROPERTIES ENVIRONMENT "QT_QPA_PLATFORM=offscreen;QT_QUICK_BACKEND=software;LC_ALL=C" TIMEOUT 180)

# Unit tests.
function(taos_launcher_test name)
    qt_add_executable(${name} tests/${name}.cpp)
    target_link_libraries(${name} PRIVATE taos_launcher_ui taos_search_core Qt6::Test)
    target_compile_definitions(${name} PRIVATE TAOS_LAUNCHER_FIXTURES="${CMAKE_CURRENT_SOURCE_DIR}/tests/fixtures")
    add_test(NAME ${name} COMMAND ${name})
    set_tests_properties(${name} PROPERTIES ENVIRONMENT "QT_QPA_PLATFORM=offscreen;LC_ALL=C" TIMEOUT 120)
endfunction()
taos_launcher_test(launcher_test_fuzzy)
taos_launcher_test(launcher_test_calc)
taos_launcher_test(launcher_test_units)
taos_launcher_test(launcher_test_desktopentry)
taos_launcher_test(launcher_test_engine)
taos_launcher_test(launcher_test_ipc)
taos_launcher_test(launcher_test_providers)
taos_launcher_test(launcher_test_controller)
taos_launcher_test(launcher_test_appmenu)
taos_launcher_test(launcher_test_icons)
taos_launcher_test(launcher_test_actionmenu)
taos_launcher_test(launcher_test_menunav)
taos_launcher_test(launcher_test_menu)
# The real Launcher.qml in a window: key and mouse events only.
taos_launcher_test(launcher_test_pointer)
qt_add_resources(launcher_test_pointer pointer_test_resources
    PREFIX /taos/launcher
    BASE ${CMAKE_CURRENT_SOURCE_DIR}
    FILES ${TAOS_LAUNCHER_QML})
target_link_libraries(launcher_test_pointer PRIVATE taos_common Qt6::Quick Qt6::Qml)

taos_launcher_test(launcher_test_phone_words)
qt_add_resources(launcher_test_phone_words phone_words_test_resources
    PREFIX /taos/launcher
    BASE ${CMAKE_CURRENT_SOURCE_DIR}
    FILES ${TAOS_LAUNCHER_QML})
target_link_libraries(launcher_test_phone_words PRIVATE taos_common Qt6::Quick Qt6::Qml)

taos_launcher_test(launcher_test_phone_home)
qt_add_resources(launcher_test_phone_home phone_home_test_resources
    PREFIX /taos/launcher
    BASE ${CMAKE_CURRENT_SOURCE_DIR}
    FILES ${TAOS_LAUNCHER_QML})
target_link_libraries(launcher_test_phone_home PRIVATE taos_common Qt6::Quick Qt6::Qml)
set_tests_properties(launcher_test_phone_home PROPERTIES ENVIRONMENT "QT_QPA_PLATFORM=offscreen;QT_QUICK_BACKEND=software;LC_ALL=C" TIMEOUT 120)

taos_launcher_test(launcher_test_phone_drawer)
qt_add_resources(launcher_test_phone_drawer phone_drawer_test_resources
    PREFIX /taos/launcher
    BASE ${CMAKE_CURRENT_SOURCE_DIR}
    FILES ${TAOS_LAUNCHER_QML})
target_link_libraries(launcher_test_phone_drawer PRIVATE taos_common Qt6::Quick Qt6::Qml)
set_tests_properties(launcher_test_phone_drawer PROPERTIES ENVIRONMENT "QT_QPA_PLATFORM=offscreen;QT_QUICK_BACKEND=software;LC_ALL=C" TIMEOUT 120)
# Real QML offscreen blur-panel test for Launcher.qml + Glass.qml.
taos_launcher_test(launcher_test_glass)
qt_add_resources(launcher_test_glass glass_test_resources
    PREFIX /taos/launcher
    BASE ${CMAKE_CURRENT_SOURCE_DIR}
    FILES ${TAOS_LAUNCHER_QML})
target_link_libraries(launcher_test_glass PRIVATE taos_common Qt6::Quick Qt6::Qml)
set_tests_properties(launcher_test_glass PROPERTIES ENVIRONMENT "QT_QPA_PLATFORM=offscreen;QT_QUICK_BACKEND=software;LC_ALL=C" TIMEOUT 120)
qt_add_executable(launcher_test_home tests/launcher_test_home.cpp src/host.cpp src/host.h)
target_link_libraries(launcher_test_home PRIVATE taos_launcher_ui taos_search_core taos_common Qt6::Test Qt6::Quick Qt6::Qml LayerShellQt::Interface)
target_compile_definitions(launcher_test_home PRIVATE TAOS_LAUNCHER_FIXTURES="${CMAKE_CURRENT_SOURCE_DIR}/tests/fixtures")
qt_add_resources(launcher_test_home home_test_resources
    PREFIX /taos/launcher
    BASE ${CMAKE_CURRENT_SOURCE_DIR}
    FILES ${TAOS_LAUNCHER_QML})
add_test(NAME launcher_test_home COMMAND launcher_test_home)
set_tests_properties(launcher_test_home PROPERTIES ENVIRONMENT "QT_QPA_PLATFORM=offscreen;QT_QUICK_BACKEND=software;LC_ALL=C" TIMEOUT 120)
qt_add_executable(launcher_test_cli tests/launcher_test_cli.cpp)
target_link_libraries(launcher_test_cli PRIVATE Qt6::Test)
target_compile_definitions(launcher_test_cli PRIVATE TAOS_LAUNCHER_FIXTURES="${CMAKE_CURRENT_SOURCE_DIR}/tests/fixtures" TAOS_SEARCH_BIN="$<TARGET_FILE:taos-search>")
add_dependencies(launcher_test_cli taos-search)
add_test(NAME launcher_test_cli COMMAND launcher_test_cli)
set_tests_properties(launcher_test_cli PROPERTIES ENVIRONMENT "QT_QPA_PLATFORM=offscreen;LC_ALL=C" TIMEOUT 120)
