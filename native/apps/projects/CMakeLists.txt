# SPDX-License-Identifier: AGPL-3.0-or-later
find_package(Qt6 6.8 REQUIRED COMPONENTS Qml Quick QuickControls2 Gui Test)

# The pure logic: no Qt Quick, linked into the engine, the app and the tests.
add_library(taos_projects_logic OBJECT src/boardlogic.cpp src/boardlogic.h)
target_include_directories(taos_projects_logic PUBLIC ${CMAKE_CURRENT_SOURCE_DIR}/src)
target_link_libraries(taos_projects_logic PUBLIC Qt6::Core)
set_target_properties(taos_projects_logic PROPERTIES POSITION_INDEPENDENT_CODE ON)

add_executable(tst_projects_logic tests/tst_projects_logic.cpp)
target_link_libraries(tst_projects_logic PRIVATE taos_projects_logic Qt6::Test Qt6::Core)
add_test(NAME apps_tst_projects_logic COMMAND tst_projects_logic)
set_tests_properties(apps_tst_projects_logic PROPERTIES TIMEOUT 120)

# The engine, its models and the read cache, linked into the app and into the tests.
add_library(taos_projects_engine OBJECT src/boardmodels.cpp src/boardmodels.h src/boardcache.cpp src/boardcache.h
            src/boardengine.cpp src/boardengine.h)
target_include_directories(taos_projects_engine PUBLIC ${CMAKE_CURRENT_SOURCE_DIR}/src)
target_link_libraries(taos_projects_engine PUBLIC taos_projects_logic taosqt Qt6::Core Qt6::Gui Qt6::Qml)
set_target_properties(taos_projects_engine PROPERTIES POSITION_INDEPENDENT_CODE ON)

# The engine against the fake controller.
add_executable(tst_projects_engine tests/tst_projects_engine.cpp)
target_link_libraries(tst_projects_engine PRIVATE taos_projects_engine taos_projects_logic taosqt Qt6::Test Qt6::Quick Qt6::QuickControls2 Qt6::Qml)
target_include_directories(tst_projects_engine PRIVATE ${CMAKE_CURRENT_SOURCE_DIR}/../tests)
target_compile_definitions(tst_projects_engine PRIVATE FAKE_APPS_PY="${CMAKE_CURRENT_SOURCE_DIR}/tests/fake_projects_controller.py")
taos_apps_use_common(tst_projects_engine)
add_test(NAME apps_tst_projects_engine COMMAND ${CMAKE_COMMAND} -E env XDG_RUNTIME_DIR=${CMAKE_CURRENT_BINARY_DIR}/rt_engine
         QT_QPA_PLATFORM=offscreen QT_QUICK_BACKEND=software $<TARGET_FILE:tst_projects_engine>)
set_tests_properties(apps_tst_projects_engine PROPERTIES TIMEOUT 300)
