# SPDX-License-Identifier: AGPL-3.0-or-later
# Bluetooth for people and agents: the taos-bluetooth command (list, pair, connect, disconnect, forget),
# over the same BlueZ client the bar and Settings use. Device-specific extras come as plugins.
add_executable(taos-bluetooth src/main_bluetooth.cpp)
target_link_libraries(taos-bluetooth PRIVATE taosbar_core)
install(TARGETS taos-bluetooth RUNTIME DESTINATION bin)

find_program(TAOS_DBUS_DAEMON dbus-daemon)
set(BAR_TESTS ${CMAKE_CURRENT_SOURCE_DIR}/../bar/tests)
function(taos_bt_test name)
    qt_add_executable(${name} tests/${name}.cpp ${BAR_TESTS}/fakeaudio.h)
    target_link_libraries(${name} PRIVATE taosbar_core taosplugins_core Qt6::Test Qt6::DBus)
    target_include_directories(${name} PRIVATE tests ${BAR_TESTS})
    target_compile_definitions(${name} PRIVATE TAOS_DBUS_DAEMON="${TAOS_DBUS_DAEMON}")
    add_test(NAME ${name} COMMAND ${name})
    set_tests_properties(${name} PROPERTIES ENVIRONMENT "QT_QPA_PLATFORM=offscreen;LC_ALL=C" TIMEOUT 240)
endfunction()
taos_bt_test(test_btcli)
target_compile_definitions(test_btcli PRIVATE TAOS_BLUETOOTH_BIN="$<TARGET_FILE:taos-bluetooth>")
add_dependencies(test_btcli taos-bluetooth)
taos_bt_test(test_audiomenu)
target_sources(test_audiomenu PRIVATE ${CMAKE_CURRENT_SOURCE_DIR}/../bar/src/menuhost.cpp ${CMAKE_CURRENT_SOURCE_DIR}/../bar/src/menuhost.h)
target_link_libraries(test_audiomenu PRIVATE Qt6::Quick Qt6::Qml)
target_compile_definitions(test_audiomenu PRIVATE TAOS_BAR_QML_DIR="${CMAKE_CURRENT_SOURCE_DIR}/../bar/qml")
set_tests_properties(test_audiomenu PROPERTIES ENVIRONMENT "QT_QPA_PLATFORM=offscreen;QT_QUICK_BACKEND=software;LC_ALL=C")
# A plugin's section in the sound menu (the plugin host's demo plugin and fake engine, nothing AirPods).
taos_bt_test(test_pluginsection)
target_sources(test_pluginsection PRIVATE ${CMAKE_CURRENT_SOURCE_DIR}/../bar/src/menuhost.cpp ${CMAKE_CURRENT_SOURCE_DIR}/../bar/src/menuhost.h)
target_link_libraries(test_pluginsection PRIVATE Qt6::Quick Qt6::Qml)
target_include_directories(test_pluginsection PRIVATE ${CMAKE_CURRENT_SOURCE_DIR}/../plugins/tests)
target_compile_definitions(test_pluginsection PRIVATE TAOS_BAR_QML_DIR="${CMAKE_CURRENT_SOURCE_DIR}/../bar/qml"
    TAOS_FAKE_ENGINE="$<TARGET_FILE:plugin_fakeengine>")
add_dependencies(test_pluginsection plugin_fakeengine)
set_tests_properties(test_pluginsection PROPERTIES ENVIRONMENT "QT_QPA_PLATFORM=offscreen;QT_QUICK_BACKEND=software;LC_ALL=C")
