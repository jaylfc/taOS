# SPDX-License-Identifier: AGPL-3.0-or-later
find_package(Qt6 6.8 REQUIRED COMPONENTS Qml Quick QuickControls2 Test)
find_program(PYTHON3 python3 REQUIRED)

set(ROUTINES_DIR ${CMAKE_CURRENT_SOURCE_DIR}/..)
set(FAKE_ROUTINES_PY ${CMAKE_CURRENT_SOURCE_DIR}/fake_routines_controller.py)

function(taos_routines_test name)
  add_executable(${name} ${name}.cpp)
  target_link_libraries(${name} PRIVATE taosqt Qt6::Test Qt6::Quick Qt6::QuickControls2 Qt6::Qml taos_routines_engine)
  target_include_directories(${name} PRIVATE ${CMAKE_SOURCE_DIR}/tests ${ROUTINES_DIR}/src)
  target_compile_definitions(${name} PRIVATE FAKE_APPS_PY="${FAKE_ROUTINES_PY}")
  taos_apps_use_common(${name})
  set(_files)
  foreach(f ${TAOS_ROUTINES_QML})
    list(APPEND _files ${ROUTINES_DIR}/${f})
  endforeach()
  qt_add_resources(${name} "${name}_routines" PREFIX "/my.taos.routines" BASE ${ROUTINES_DIR} FILES ${_files})
  add_test(NAME apps_${name} COMMAND ${CMAKE_COMMAND} -E env XDG_RUNTIME_DIR=${CMAKE_CURRENT_BINARY_DIR}/rt_${name}
           QT_QPA_PLATFORM=offscreen QT_QUICK_BACKEND=software $<TARGET_FILE:${name}>)
  set_tests_properties(apps_${name} PROPERTIES TIMEOUT 300)
endfunction()

foreach(t tst_routines_cron tst_routines_engine tst_routines_ui tst_routines_touch)
  taos_routines_test(${t})
endforeach()
