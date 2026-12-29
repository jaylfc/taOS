# SPDX-License-Identifier: AGPL-3.0-or-later
find_package(Qt6 6.8 REQUIRED COMPONENTS Qml Quick QuickControls2 Test)
find_program(PYTHON3 python3 REQUIRED)

function(taos_channels_test name)
  add_executable(${name} ${name}.cpp)
  target_link_libraries(${name} PRIVATE taosqt Qt6::Test Qt6::Quick Qt6::QuickControls2 Qt6::Qml taos_channels_engine)
  target_include_directories(${name} PRIVATE ${CMAKE_SOURCE_DIR}/tests)
  target_compile_definitions(${name} PRIVATE FAKE_APPS_PY="${CMAKE_CURRENT_SOURCE_DIR}/fake_channels_controller.py")
  taos_apps_use_common(${name})
  set(_files)
  foreach(f ${TAOS_CHANNELS_QML})
    list(APPEND _files ${CMAKE_CURRENT_SOURCE_DIR}/../${f})
  endforeach()
  qt_add_resources(${name} "${name}_channels" PREFIX "/my.taos.channels" BASE ${CMAKE_CURRENT_SOURCE_DIR}/.. FILES ${_files})
  add_test(NAME apps_${name} COMMAND ${CMAKE_COMMAND} -E env XDG_RUNTIME_DIR=${CMAKE_CURRENT_BINARY_DIR}/rt_${name}
           QT_QPA_PLATFORM=offscreen QT_QUICK_BACKEND=software $<TARGET_FILE:${name}>)
  set_tests_properties(apps_${name} PROPERTIES TIMEOUT 300)
endfunction()

foreach(t tst_channels_engine tst_channels_ui tst_channels_states tst_channels_secrets tst_channels_touch)
  taos_channels_test(${t})
endforeach()
