# SPDX-License-Identifier: AGPL-3.0-or-later
# The AirPods plugin (org.taos.airpods): its engine `taos-airpods` and the package the Store installs per
# person: plugin-packages/org.taos.airpods/{manifest.json, NOTICE, bin/taos-airpods}. Built with the shell
# (it uses the shell's BlueZ and sound clients) but never installed into the OS for everyone.
add_library(airpods_core STATIC
    src/aap.cpp src/aap.h
    src/aaptransport.cpp src/aaptransport.h
    src/aapsession.cpp src/aapsession.h
    src/mediapauser.cpp src/mediapauser.h
    src/airpodsservice.cpp src/airpodsservice.h)
target_include_directories(airpods_core PUBLIC src)
target_link_libraries(airpods_core PUBLIC taosbar_core taosplugins_core Qt6::Core Qt6::DBus)

add_executable(taos-airpods src/main_airpods.cpp)
target_link_libraries(taos-airpods PRIVATE airpods_core)

# The package: what the Store copies into ~/.local/share/taos/plugins/org.taos.airpods/.
set(TAOS_AIRPODS_PKG ${CMAKE_BINARY_DIR}/plugin-packages/org.taos.airpods)
set(_pkg_files ${CMAKE_CURRENT_SOURCE_DIR}/manifest.json ${CMAKE_CURRENT_SOURCE_DIR}/NOTICE ${CMAKE_CURRENT_SOURCE_DIR}/icon.svg)
add_custom_command(OUTPUT ${CMAKE_CURRENT_BINARY_DIR}/airpods_package.stamp
    COMMAND ${CMAKE_COMMAND} -E make_directory ${TAOS_AIRPODS_PKG}/bin
    COMMAND ${CMAKE_COMMAND} -E copy $<TARGET_FILE:taos-airpods> ${TAOS_AIRPODS_PKG}/bin/taos-airpods
    COMMAND ${CMAKE_STRIP} --strip-unneeded ${TAOS_AIRPODS_PKG}/bin/taos-airpods
    COMMAND ${CMAKE_COMMAND} -E copy ${_pkg_files} ${TAOS_AIRPODS_PKG}/
    COMMAND ${CMAKE_COMMAND} -E touch ${CMAKE_CURRENT_BINARY_DIR}/airpods_package.stamp
    DEPENDS taos-airpods ${_pkg_files}
    COMMENT "AirPods plugin package")
add_custom_target(airpods_package ALL DEPENDS ${CMAKE_CURRENT_BINARY_DIR}/airpods_package.stamp)
# Offered (not installed) on the system: the Store lists packages from share/taos/plugin-packages.
install(DIRECTORY ${TAOS_AIRPODS_PKG} DESTINATION share/taos/plugin-packages USE_SOURCE_PERMISSIONS)

find_program(TAOS_DBUS_DAEMON dbus-daemon)
if(NOT CMAKE_STRIP)
    find_program(CMAKE_STRIP strip)
endif()
set(BAR_TESTS ${CMAKE_CURRENT_SOURCE_DIR}/../../shell/bar/tests)
function(taos_airpods_test name)
    qt_add_executable(${name} tests/${name}.cpp tests/fakeaap.h ${BAR_TESTS}/fakeaudio.h)
    target_link_libraries(${name} PRIVATE airpods_core Qt6::Test Qt6::DBus)
    target_include_directories(${name} PRIVATE tests ${BAR_TESTS})
    target_compile_definitions(${name} PRIVATE TAOS_DBUS_DAEMON="${TAOS_DBUS_DAEMON}" TAOS_AIRPODS_PKG="${TAOS_AIRPODS_PKG}"
        TAOS_PLUGINS_BIN="$<TARGET_FILE:taos-plugins>" TAOS_AIRPODS_BIN="$<TARGET_FILE:taos-airpods>")
    add_dependencies(${name} airpods_package taos-plugins)
    add_test(NAME ${name} COMMAND ${name})
    set_tests_properties(${name} PROPERTIES ENVIRONMENT "QT_QPA_PLATFORM=offscreen;LC_ALL=C" TIMEOUT 240)
endfunction()
taos_airpods_test(test_aap)
taos_airpods_test(test_aapsession)
taos_airpods_test(test_airpods)
