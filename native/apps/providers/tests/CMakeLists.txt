# SPDX-License-Identifier: AGPL-3.0-or-later
find_package(Qt6 6.8 REQUIRED COMPONENTS Qml Quick QuickControls2 Test)
find_program(PYTHON3 python3 REQUIRED)

set(PROVIDERS_DIR ${CMAKE_CURRENT_SOURCE_DIR}/..)
set(FAKE_PROVIDERS_PY ${CMAKE_CURRENT_SOURCE_DIR}/fake_providers_controller.py)

function(taos_providers_test name)
  add_executable(${name} ${name}.cpp)
  target_link_libraries(${name} PRIVATE taosqt Qt6::Test Qt6::Quick Qt6::QuickControls2 Qt6::Qml taos_providers_engine)
  target_include_directories(${name} PRIVATE ${CMAKE_SOURCE_DIR}/tests ${PROVIDERS_DIR}/src)
  target_compile_definitions(${name} PRIVATE FAKE_APPS_PY="${FAKE_PROVIDERS_PY}")
  taos_apps_use_common(${name})
  set(_files)
  foreach(f ${TAOS_PROVIDERS_QML})
    list(APPEND _files ${PROVIDERS_DIR}/${f})
  endforeach()
  qt_add_resources(${name} "${name}_providers" PREFIX "/my.taos.providers" BASE ${PROVIDERS_DIR} FILES ${_files})
  qt_add_resources(${name} "${name}_logos" PREFIX "/my.taos.providers/icons" BASE ${TAOS_PROVIDERS_LOGO_DIR}
    FILES ${TAOS_PROVIDERS_LOGOS})
  add_test(NAME apps_${name} COMMAND ${CMAKE_COMMAND} -E env XDG_RUNTIME_DIR=${CMAKE_CURRENT_BINARY_DIR}/rt_${name}
           QT_QPA_PLATFORM=offscreen QT_QUICK_BACKEND=software $<TARGET_FILE:${name}>)
  set_tests_properties(apps_${name} PROPERTIES TIMEOUT 300)
endfunction()

foreach(t tst_providers_engine tst_providers_ui tst_providers_touch)
  taos_providers_test(${t})
endforeach()
