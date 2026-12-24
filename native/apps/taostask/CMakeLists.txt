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

# Live controller + SSE + fallback + sample engine.
set(TAOSTASK_FIXTURES
  tests/fixtures/image_swap_cycle.json
  tests/fixtures/sample_cpu_only.json
  tests/fixtures/sample_single_amd.json
  tests/fixtures/sample_two_mixed.json)

add_library(taos_task_engine OBJECT src/taskengine.cpp src/taskengine.h src/register.cpp)
target_include_directories(taos_task_engine PUBLIC ${CMAKE_CURRENT_SOURCE_DIR}/src)
target_link_libraries(taos_task_engine PUBLIC taos_task_logic taosqt Qt6::Core Qt6::Gui Qt6::Qml)
set_target_properties(taos_task_engine PROPERTIES POSITION_INDEPENDENT_CODE ON)

add_executable(tst_taostask_engine tests/tst_taostask_engine.cpp)
target_link_libraries(tst_taostask_engine PRIVATE taos_task_engine taos_task_logic taosqt
  Qt6::Test Qt6::Quick Qt6::QuickControls2 Qt6::Qml)
target_include_directories(tst_taostask_engine PRIVATE ${CMAKE_CURRENT_SOURCE_DIR}/../tests)
target_compile_definitions(tst_taostask_engine PRIVATE
  FAKE_APPS_PY="${CMAKE_CURRENT_SOURCE_DIR}/tests/fake_gpu_controller.py")
taos_apps_use_common(tst_taostask_engine)
qt_add_resources(tst_taostask_engine "tst_taostask_engine_fixtures"
  PREFIX "/my.taos.task" BASE "${CMAKE_CURRENT_SOURCE_DIR}/tests" FILES ${TAOSTASK_FIXTURES})
add_test(NAME apps_tst_taostask_engine COMMAND ${CMAKE_COMMAND} -E env
  XDG_RUNTIME_DIR=${CMAKE_CURRENT_BINARY_DIR}/rt_engine
  QT_QPA_PLATFORM=offscreen QT_QUICK_BACKEND=software $<TARGET_FILE:tst_taostask_engine>)
set_tests_properties(apps_tst_taostask_engine PROPERTIES TIMEOUT 300)

# ---- the app -------------------------------------------------------------------------------------
set(TAOSTASK_QML
  DesktopLayout.qml
  PhoneLayout.qml
  CompactLayout.qml
  NowView.qml
  GpuLane.qml
  VramMeter.qml
  ResidentTile.qml
  StepTimeline.qml
  JobCard.qml
  WaitingLine.qml
  JobToken.qml
  ActivityFeed.qml
  TasksView.qml
  TaskDetail.qml
  PrioritiesView.qml
  PlacementView.qml
  SettingsView.qml)

taos_add_native_app(
  APP_ID my.taos.task
  DISPLAY_NAME "taOStask"
  COMMENT "See what your graphics cards are doing, what is waiting, and where things run"
  CATEGORIES System Monitor
  QML_MAIN Main.qml
  QML_FILES ${TAOSTASK_QML}
  LIBS Qt6::Quick Qt6::QuickControls2)
taos_apps_use_common(taos-task)
target_link_libraries(taos-task PRIVATE taos_task_engine taos_task_logic)
qt_add_resources(taos-task "taos_task_fixtures"
  PREFIX "/my.taos.task" BASE "${CMAKE_CURRENT_SOURCE_DIR}/tests" FILES ${TAOSTASK_FIXTURES})

# ---- UI tests + offscreen screenshot generator ---------------------------------------------------
add_executable(tst_taostask_ui tests/tst_taostask_ui.cpp)
target_link_libraries(tst_taostask_ui PRIVATE taos_task_engine taos_task_logic taosqt
  Qt6::Test Qt6::Quick Qt6::QuickControls2 Qt6::Qml)
target_include_directories(tst_taostask_ui PRIVATE ${CMAKE_CURRENT_SOURCE_DIR}/../tests)
target_compile_definitions(tst_taostask_ui PRIVATE
  FAKE_APPS_PY="${CMAKE_CURRENT_SOURCE_DIR}/tests/fake_gpu_controller.py"
  TAOSTASK_SRC_DIR="${CMAKE_CURRENT_SOURCE_DIR}"
  COMMON_QML_DIR="${CMAKE_CURRENT_SOURCE_DIR}/../common/qml/Taos/Apps")
if(TARGET taos_common)
  target_link_libraries(tst_taostask_ui PRIVATE taos_common)
  target_compile_definitions(tst_taostask_ui PRIVATE TAOSQT_WITH_STYLE)
endif()
taos_apps_use_common(tst_taostask_ui)
set(_task_qml_abs ${CMAKE_CURRENT_SOURCE_DIR}/Main.qml)
foreach(f ${TAOSTASK_QML})
  list(APPEND _task_qml_abs ${CMAKE_CURRENT_SOURCE_DIR}/${f})
endforeach()
qt_add_resources(tst_taostask_ui "tst_taostask_ui_qml"
  PREFIX "/my.taos.task" BASE ${CMAKE_CURRENT_SOURCE_DIR} FILES ${_task_qml_abs})
qt_add_resources(tst_taostask_ui "tst_taostask_ui_fixtures"
  PREFIX "/my.taos.task" BASE "${CMAKE_CURRENT_SOURCE_DIR}/tests" FILES ${TAOSTASK_FIXTURES})
add_test(NAME apps_tst_taostask_ui COMMAND ${CMAKE_COMMAND} -E env
  XDG_RUNTIME_DIR=${CMAKE_CURRENT_BINARY_DIR}/rt_ui
  QT_QPA_PLATFORM=offscreen QT_QUICK_BACKEND=software $<TARGET_FILE:tst_taostask_ui>)
set_tests_properties(apps_tst_taostask_ui PROPERTIES TIMEOUT 300)

# ---- every pressable has a 44 px touch reach on a phone (../tests/touchwalk.h) --------------------
add_executable(tst_taostask_touch tests/tst_taostask_touch.cpp)
target_link_libraries(tst_taostask_touch PRIVATE taos_task_engine taos_task_logic taosqt
  Qt6::Test Qt6::Quick Qt6::QuickControls2 Qt6::Qml)
target_include_directories(tst_taostask_touch PRIVATE ${CMAKE_CURRENT_SOURCE_DIR}/../tests)
target_compile_definitions(tst_taostask_touch PRIVATE FAKE_APPS_PY="${CMAKE_CURRENT_SOURCE_DIR}/tests/fake_gpu_controller.py")
if(TARGET taos_common)
  target_link_libraries(tst_taostask_touch PRIVATE taos_common)
  target_compile_definitions(tst_taostask_touch PRIVATE TAOSQT_WITH_STYLE)
endif()
taos_apps_use_common(tst_taostask_touch)
qt_add_resources(tst_taostask_touch "tst_taostask_touch_qml"
  PREFIX "/my.taos.task" BASE ${CMAKE_CURRENT_SOURCE_DIR} FILES ${_task_qml_abs})
qt_add_resources(tst_taostask_touch "tst_taostask_touch_fixtures"
  PREFIX "/my.taos.task" BASE "${CMAKE_CURRENT_SOURCE_DIR}/tests" FILES ${TAOSTASK_FIXTURES})
add_test(NAME apps_tst_taostask_touch COMMAND ${CMAKE_COMMAND} -E env
  XDG_RUNTIME_DIR=${CMAKE_CURRENT_BINARY_DIR}/rt_touch $<TARGET_FILE:tst_taostask_touch>)
set_tests_properties(apps_tst_taostask_touch PROPERTIES TIMEOUT 300)
