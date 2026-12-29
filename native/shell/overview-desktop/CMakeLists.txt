# SPDX-License-Identifier: AGPL-3.0-or-later
# taos-overview-desktop: the overview desktop (a themed widget board on the desktop layer, toggled with the
# icons layer through ~/.config/taos/desktop.json "mode") and its command line. The data sources live in a
# static library so the tests link the very code the binary runs.
find_package(Qt6 REQUIRED COMPONENTS Quick Qml Network DBus Test)

add_library(taosovd_core STATIC
    src/gpus.cpp src/gpus.h
    src/pools.cpp src/pools.h
    src/controllerfeed.cpp src/controllerfeed.h
    src/appsfeed.cpp src/appsfeed.h
    src/widgetconfig.cpp src/widgetconfig.h
    src/boardstate.cpp src/boardstate.h
    src/actions.cpp src/actions.h
    src/shortcut.cpp src/shortcut.h
    src/cli.cpp src/cli.h
    src/wallpaper.cpp src/wallpaper.h
    src/services.cpp src/services.h)
target_include_directories(taosovd_core PUBLIC src)
# taosqt/machinewords.h: the machine-naming rules the apps use, header only
target_include_directories(taosovd_core PRIVATE ${CMAKE_CURRENT_SOURCE_DIR}/../../qt)
# taosdock_core: desktop entries and the taos-window client; taosnotifyd_core: the desktop session file
# reader; taosgreeter_core: the login screen's weather cache reader.
target_link_libraries(taosovd_core PUBLIC taos_common taos_applaunch taos_localstats taosdock_core taosnotifyd_core taosgreeter_core
    Qt6::Core Qt6::Gui Qt6::Network Qt6::DBus Qt6::Quick Qt6::Qml)

set(OVD_QML
    qml/Fmt.js qml/Board.qml qml/GlassCard.qml qml/Meter.qml qml/Dot.qml qml/Label.qml qml/RowLine.qml qml/ActionButton.qml
    qml/WidgetClock.qml qml/WidgetAttention.qml qml/WidgetMachine.qml qml/WidgetAgents.qml qml/WidgetCluster.qml
    qml/WidgetApps.qml qml/WidgetStorage.qml qml/WidgetActions.qml)
set(OVD_GREETER_QML ../greeter/qml/WeatherIcon.qml ../greeter/qml/Glyphs.js)

function(taos_ovd_resources target)
    qt_add_resources(${target} ovd_qml_${target} PREFIX /taos/overview-desktop BASE ${CMAKE_CURRENT_SOURCE_DIR} FILES ${OVD_QML})
    # The login screen's weather glyphs, reused unchanged, served beside the board's own files.
    qt_add_resources(${target} ovd_greeter_${target} PREFIX /taos/overview-desktop/qml BASE ${CMAKE_CURRENT_SOURCE_DIR}/../greeter/qml
        FILES ${OVD_GREETER_QML})
endfunction()

qt_add_executable(taos-overview-desktop src/main.cpp src/surfaces.cpp src/surfaces.h)
taos_ovd_resources(taos-overview-desktop)
target_link_libraries(taos-overview-desktop PRIVATE taosovd_core LayerShellQt::Interface)
install(TARGETS taos-overview-desktop RUNTIME DESTINATION bin)

function(taos_ovd_test name)
    qt_add_executable(${name} tests/${name}.cpp)
    target_link_libraries(${name} PRIVATE taosovd_core Qt6::Test)
    target_compile_definitions(${name} PRIVATE OVD_FIXTURES="${CMAKE_CURRENT_SOURCE_DIR}/tests/fixtures"
                                               OVD_BIN="$<TARGET_FILE:taos-overview-desktop>")
    add_test(NAME ${name} COMMAND ${name})
    set_tests_properties(${name} PROPERTIES ENVIRONMENT "QT_QPA_PLATFORM=offscreen;LC_ALL=C" TIMEOUT 120)
endfunction()
taos_ovd_test(test_ovd_sources)
taos_ovd_test(test_ovd_cli)
add_dependencies(test_ovd_cli taos-overview-desktop)

# Renders the board offscreen with fixture data at a given size and theme (the screenshot matrix and the
# QML load test).
qt_add_executable(ovdshot tests/ovdshot.cpp)
taos_ovd_resources(ovdshot)
target_link_libraries(ovdshot PRIVATE taosovd_core)
target_compile_definitions(ovdshot PRIVATE OVD_FIXTURES="${CMAKE_CURRENT_SOURCE_DIR}/tests/fixtures")
add_test(NAME ovd-qml-loads COMMAND ovdshot --check)
set_tests_properties(ovd-qml-loads PROPERTIES ENVIRONMENT "QT_QPA_PLATFORM=offscreen;LC_ALL=C" TIMEOUT 120)
