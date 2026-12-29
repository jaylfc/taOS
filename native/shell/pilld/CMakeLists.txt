# SPDX-License-Identifier: AGPL-3.0-or-later
# taos-pilld: headless session D-Bus daemon owning the single ordered list of pill items
# (code > volume/brightness > the newest question, message or finished timer > music > privacy > timer).
add_library(taospilld_core STATIC
    src/pillitem.h src/pillitem.cpp
    src/pillstore.h src/pillstore.cpp
    src/pillservice.h src/pillservice.cpp
    src/mprissource.h src/mprissource.cpp
    src/pilltimer.h src/pilltimer.cpp
)
target_include_directories(taospilld_core PUBLIC src ../common)
target_link_libraries(taospilld_core PUBLIC taostoasts_rules Qt6::Core Qt6::DBus)
set_target_properties(taospilld_core PROPERTIES POSITION_INDEPENDENT_CODE ON)

add_executable(taos-pilld src/main.cpp)
target_link_libraries(taos-pilld PRIVATE taospilld_core taos_common Qt6::Core Qt6::DBus)
target_compile_definitions(taos-pilld PRIVATE TAOS_PILLD_VERSION="${PROJECT_VERSION}")
install(TARGETS taos-pilld RUNTIME DESTINATION bin)

find_program(TAOS_PILLD_DBUS_DAEMON dbus-daemon)
qt_add_executable(test_pilld tests/test_pilld.cpp)
target_link_libraries(test_pilld PRIVATE taospilld_core taosnotifyd_core Qt6::Test Qt6::DBus)
target_compile_definitions(test_pilld PRIVATE TAOS_DBUS_DAEMON="${TAOS_PILLD_DBUS_DAEMON}")
add_test(NAME test_pilld COMMAND test_pilld)
set_tests_properties(test_pilld PROPERTIES ENVIRONMENT "LC_ALL=C" TIMEOUT 120)

qt_add_executable(test_pillmedia tests/test_pillmedia.cpp tests/fakeplayer.h)
target_link_libraries(test_pillmedia PRIVATE taospilld_core Qt6::Test Qt6::DBus)
target_compile_definitions(test_pillmedia PRIVATE TAOS_DBUS_DAEMON="${TAOS_PILLD_DBUS_DAEMON}")
add_test(NAME test_pillmedia COMMAND test_pillmedia)
set_tests_properties(test_pillmedia PROPERTIES ENVIRONMENT "LC_ALL=C" TIMEOUT 120)
