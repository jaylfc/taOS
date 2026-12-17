# SPDX-License-Identifier: AGPL-3.0-or-later
# The plugin host: manifests, the per-person registry, the engine supervisor (`taos-plugins host`), the
# faces' client (the bar and Settings) and the taos-plugins command. See README.md.
include(${CMAKE_CURRENT_SOURCE_DIR}/core.cmake)

add_executable(taos-plugins src/main_plugins.cpp)
target_link_libraries(taos-plugins PRIVATE taosplugins_core)
install(TARGETS taos-plugins RUNTIME DESTINATION bin)

# ---- tests --------------------------------------------------------------
find_program(TAOS_DBUS_DAEMON dbus-daemon)
add_executable(plugin_fakeengine tests/fakeengine.cpp)
target_link_libraries(plugin_fakeengine PRIVATE Qt6::Core Qt6::DBus)
function(taos_plugins_test name)
    qt_add_executable(${name} tests/${name}.cpp tests/pluginfixture.h)
    target_link_libraries(${name} PRIVATE taosplugins_core Qt6::Test Qt6::DBus)
    target_include_directories(${name} PRIVATE tests ${CMAKE_CURRENT_SOURCE_DIR}/../bar/tests ${CMAKE_CURRENT_SOURCE_DIR}/../bar/src)
    target_compile_definitions(${name} PRIVATE TAOS_DBUS_DAEMON="${TAOS_DBUS_DAEMON}"
        TAOS_FAKE_ENGINE="$<TARGET_FILE:plugin_fakeengine>" TAOS_PLUGINS_BIN="$<TARGET_FILE:taos-plugins>")
    add_dependencies(${name} plugin_fakeengine taos-plugins)
    add_test(NAME ${name} COMMAND ${name})
    set_tests_properties(${name} PROPERTIES ENVIRONMENT "QT_QPA_PLATFORM=offscreen;QT_QUICK_BACKEND=software;LC_ALL=C" TIMEOUT 240)
endfunction()
taos_plugins_test(test_pluginmanifest)
taos_plugins_test(test_pluginregistry)
taos_plugins_test(test_pluginhost)
