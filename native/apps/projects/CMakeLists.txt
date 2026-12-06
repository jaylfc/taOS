# SPDX-License-Identifier: AGPL-3.0-or-later
find_package(Qt6 6.8 REQUIRED COMPONENTS Qml Quick QuickControls2 Gui Test)

set(PROJECTS_CPP src/boardlogic.cpp src/boardlogic.h)

# The pure logic: no Qt Quick, linked into the engine, the app and the tests.
add_library(taos_projects_logic OBJECT ${PROJECTS_CPP})
target_include_directories(taos_projects_logic PUBLIC ${CMAKE_CURRENT_SOURCE_DIR}/src)
target_link_libraries(taos_projects_logic PUBLIC Qt6::Core)
set_target_properties(taos_projects_logic PROPERTIES POSITION_INDEPENDENT_CODE ON)

add_executable(tst_projects_logic tests/tst_projects_logic.cpp)
target_link_libraries(tst_projects_logic PRIVATE taos_projects_logic Qt6::Test Qt6::Core)
add_test(NAME apps_tst_projects_logic COMMAND tst_projects_logic)
set_tests_properties(apps_tst_projects_logic PROPERTIES TIMEOUT 120)
