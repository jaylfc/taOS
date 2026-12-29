# SPDX-License-Identifier: AGPL-3.0-or-later
add_library(taos_menu_core STATIC
    menucaps.h
    menumodel.h menumodel.cpp
    dbusmenuclient.h dbusmenuclient.cpp
    menuexporter.h menuexporter.cpp)
set_target_properties(taos_menu_core PROPERTIES POSITION_INDEPENDENT_CODE ON AUTOMOC ON)
target_include_directories(taos_menu_core PUBLIC ${CMAKE_CURRENT_SOURCE_DIR})
target_link_libraries(taos_menu_core PUBLIC taos_common Qt6::Core Qt6::DBus)

find_program(TAOS_DBUS_DAEMON dbus-daemon)
function(taos_menu_test name)
    qt_add_executable(${name} tests/${name}.cpp tests/fakedbusmenu.cpp ${CMAKE_CURRENT_SOURCE_DIR}/../../bar/src/dbusutil.cpp)
    target_link_libraries(${name} PRIVATE taos_menu_core Qt6::Test Qt6::DBus)
    target_include_directories(${name} PRIVATE ${CMAKE_CURRENT_SOURCE_DIR}/tests ${CMAKE_CURRENT_SOURCE_DIR}/../../bar/tests ${CMAKE_CURRENT_SOURCE_DIR}/../../bar/src)
    target_compile_definitions(${name} PRIVATE TAOS_DBUS_DAEMON="${TAOS_DBUS_DAEMON}")
    add_test(NAME ${name} COMMAND ${name})
    set_tests_properties(${name} PROPERTIES ENVIRONMENT "QT_QPA_PLATFORM=offscreen;LC_ALL=C" TIMEOUT 120)
endfunction()
if(TARGET Qt6::Test)
    taos_menu_test(tst_dbusmenuclient)
    taos_menu_test(tst_menucaps)
endif()
