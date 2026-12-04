# SPDX-License-Identifier: AGPL-3.0-or-later
# Bluetooth audio and AirPods: the AirPods engine (taos-airpods), its client for the bar and
# Settings, and the taos-bluetooth command. Some files here are derived from LibrePods and carry
# GPL-3.0-or-later notices; see native/THIRD-PARTY.md.
add_library(taosbt_core STATIC
    src/aap.cpp src/aap.h
    src/aaptransport.cpp src/aaptransport.h
    src/aapsession.cpp src/aapsession.h
    src/mediapauser.cpp src/mediapauser.h
    src/airpodsservice.cpp src/airpodsservice.h
    src/airpodsclient.cpp src/airpodsclient.h src/airpodsbus.h)
target_include_directories(taosbt_core PUBLIC src)
target_link_libraries(taosbt_core PUBLIC taosbar_core Qt6::Core Qt6::DBus)

add_executable(taos-airpods src/main_airpods.cpp)
target_link_libraries(taos-airpods PRIVATE taosbt_core)
add_executable(taos-bluetooth src/main_bluetooth.cpp)
target_link_libraries(taos-bluetooth PRIVATE taosbt_core)
install(TARGETS taos-airpods taos-bluetooth RUNTIME DESTINATION bin)
# Started on first use by the bar or Settings (D-Bus activation), so no session script change is needed.
configure_file(org.taos.AirPods.service.in ${CMAKE_CURRENT_BINARY_DIR}/org.taos.AirPods.service @ONLY)
install(FILES ${CMAKE_CURRENT_BINARY_DIR}/org.taos.AirPods.service DESTINATION share/dbus-1/services)

find_program(TAOS_DBUS_DAEMON dbus-daemon)
set(BAR_TESTS ${CMAKE_CURRENT_SOURCE_DIR}/../bar/tests)
function(taos_bt_test name)
    qt_add_executable(${name} tests/${name}.cpp tests/fakeaap.h)
    target_link_libraries(${name} PRIVATE taosbt_core Qt6::Test Qt6::DBus)
    target_include_directories(${name} PRIVATE tests ${BAR_TESTS})
    target_compile_definitions(${name} PRIVATE TAOS_DBUS_DAEMON="${TAOS_DBUS_DAEMON}")
    add_test(NAME ${name} COMMAND ${name})
    set_tests_properties(${name} PROPERTIES ENVIRONMENT "QT_QPA_PLATFORM=offscreen;LC_ALL=C" TIMEOUT 240)
endfunction()
taos_bt_test(test_aap)
taos_bt_test(test_aapsession)
taos_bt_test(test_airpods)
target_compile_definitions(test_airpods PRIVATE TAOS_AIRPODS_BIN="$<TARGET_FILE:taos-airpods>" TAOS_BLUETOOTH_BIN="$<TARGET_FILE:taos-bluetooth>")
add_dependencies(test_airpods taos-airpods taos-bluetooth)
taos_bt_test(test_audiomenu)
target_sources(test_audiomenu PRIVATE ${BAR_TESTS}/fakeaudio.h ${CMAKE_CURRENT_SOURCE_DIR}/../bar/src/menuhost.cpp ${CMAKE_CURRENT_SOURCE_DIR}/../bar/src/menuhost.h)
target_link_libraries(test_audiomenu PRIVATE Qt6::Quick Qt6::Qml)
target_compile_definitions(test_audiomenu PRIVATE TAOS_BAR_QML_DIR="${CMAKE_CURRENT_SOURCE_DIR}/../bar/qml")
set_tests_properties(test_audiomenu PROPERTIES ENVIRONMENT "QT_QPA_PLATFORM=offscreen;QT_QUICK_BACKEND=software;LC_ALL=C")
