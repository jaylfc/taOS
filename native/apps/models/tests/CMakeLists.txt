# SPDX-License-Identifier: AGPL-3.0-or-later
find_package(Qt6 6.8 REQUIRED COMPONENTS Qml Quick QuickControls2 Test)
find_program(PYTHON3 python3 REQUIRED)

set(MODELS_DIR ${CMAKE_CURRENT_SOURCE_DIR}/..)
set(FAKE_MODELS_PY ${CMAKE_CURRENT_SOURCE_DIR}/fake_providers_controller.py)

function(taos_models_test name)
  add_executable(${name} ${name}.cpp)
  target_link_libraries(${name} PRIVATE taosqt Qt6::Test Qt6::Quick Qt6::QuickControls2 Qt6::Qml taos_models_engine)
  target_include_directories(${name} PRIVATE ${CMAKE_SOURCE_DIR}/tests ${MODELS_DIR}/src)
  target_compile_definitions(${name} PRIVATE FAKE_APPS_PY="${FAKE_MODELS_PY}")
  taos_apps_use_common(${name})
  set(_files)
  foreach(f ${TAOS_MODELS_QML})
    list(APPEND _files ${MODELS_DIR}/${f})
  endforeach()
  qt_add_resources(${name} "${name}_models" PREFIX "/my.taos.models" BASE ${MODELS_DIR} FILES ${_files})
  qt_add_resources(${name} "${name}_logos" PREFIX "/my.taos.models/icons" BASE ${TAOS_MODELS_LOGO_DIR}
    FILES ${TAOS_MODELS_LOGOS})
  add_test(NAME apps_${name} COMMAND ${CMAKE_COMMAND} -E env XDG_RUNTIME_DIR=${CMAKE_CURRENT_BINARY_DIR}/rt_${name}
           QT_QPA_PLATFORM=offscreen QT_QUICK_BACKEND=software $<TARGET_FILE:${name}>)
  set_tests_properties(apps_${name} PROPERTIES TIMEOUT 300)
endfunction()

foreach(t tst_providers_engine tst_models_engine tst_providers_ui tst_providers_touch
          tst_models_fixes)
  taos_models_test(${t})
endforeach()
