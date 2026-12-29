# SPDX-License-Identifier: AGPL-3.0-or-later
find_package(Qt6 6.8 REQUIRED COMPONENTS Qml Quick QuickControls2 Test)

set(CAL_DIR ${CMAKE_CURRENT_SOURCE_DIR}/..)

# Each test is the whole app (its real QML and engine) against the fake controller, in Europe/London with a
# British locale and a fixed "now", with its own runtime and config folders.
function(taos_calendar_test name)
  add_executable(${name} ${name}.cpp)
  target_link_libraries(${name} PRIVATE taosqt Qt6::Test Qt6::Quick Qt6::QuickControls2 Qt6::Qml taos_calendar_engine)
  target_include_directories(${name} PRIVATE ${CMAKE_SOURCE_DIR}/tests ${CAL_DIR}/src)
  target_compile_definitions(${name} PRIVATE FAKE_APPS_PY="${CMAKE_SOURCE_DIR}/../testing/fake_controller.py")
  taos_apps_use_common(${name})
  set(_files)
  foreach(f ${TAOS_CALENDAR_QML})
    list(APPEND _files ${CAL_DIR}/${f})
  endforeach()
  qt_add_resources(${name} "${name}_calendar" PREFIX "/my.taos.calendar" BASE ${CAL_DIR} FILES ${_files})
  add_test(NAME apps_${name} COMMAND ${CMAKE_COMMAND} -E env XDG_RUNTIME_DIR=${CMAKE_CURRENT_BINARY_DIR}/rt_${name}
           XDG_CONFIG_HOME=${CMAKE_CURRENT_BINARY_DIR}/config_${name} TZ=Europe/London LANG=en_GB.UTF-8 LC_ALL=en_GB.UTF-8
           TAOS_CALENDAR_NOW=2026-12-29T09:20:00+00:00 TAOS_CALENDAR_RETRY_MS=200
           QT_QPA_PLATFORM=offscreen QT_QUICK_BACKEND=software $<TARGET_FILE:${name}>)
  set_tests_properties(apps_${name} PROPERTIES TIMEOUT 300)
endfunction()

foreach(t tst_calendar_views tst_calendar_changes tst_calendar_states tst_calendar_touch)
  taos_calendar_test(${t})
endforeach()
