# SPDX-License-Identifier: AGPL-3.0-or-later
find_package(Qt6 6.8 REQUIRED COMPONENTS Qml Quick QuickControls2 Gui Test)

# Pure logic: QtCore only, linked into the engine, the app, and tests.
add_library(taos_task_logic OBJECT src/tasklogic.cpp src/tasklogic.h)
target_include_directories(taos_task_logic PUBLIC ${CMAKE_CURRENT_SOURCE_DIR}/src)
target_link_libraries(taos_task_logic PUBLIC Qt6::Core)
set_target_properties(taos_task_logic PROPERTIES POSITION_INDEPENDENT_CODE ON)

add_executable(tst_taostask_logic tests/tst_taostask_logic.cpp)
target_link_libraries(tst_taostask_logic PRIVATE taos_task_logic Qt6::Test Qt6::Core)
target_compile_definitions(tst_taostask_logic PRIVATE
  TAOSTASK_FIXTURE_PATH="${CMAKE_CURRENT_SOURCE_DIR}/tests/fixtures/image_swap_cycle.json")
add_test(NAME apps_tst_taostask_logic COMMAND tst_taostask_logic)
set_tests_properties(apps_tst_taostask_logic PROPERTIES TIMEOUT 120)
