# SPDX-License-Identifier: AGPL-3.0-or-later
# The engine of the Files app. There is no page and no program yet, so nothing is installed.
find_package(Qt6 6.8 REQUIRED COMPONENTS Core Network Qml Quick QuickControls2 Test)
find_program(PYTHON3 python3 REQUIRED)

add_library(taos_files_app OBJECT
  src/localfiles.cpp src/localfiles.h src/dirwatch.cpp src/dirwatch.h
  src/placefolder.cpp src/placefolder_local.cpp src/placefolder.h
  src/placesengine.cpp src/placesengine.h src/placesources.cpp src/placesources.h)
target_include_directories(taos_files_app PUBLIC ${CMAKE_CURRENT_SOURCE_DIR}/src)
target_link_libraries(taos_files_app PUBLIC taos_file_parts taosqt Qt6::Core Qt6::Qml)

function(taos_files_test name)
  add_executable(${name} tests/${name}.cpp)
  target_link_libraries(${name} PRIVATE taos_files_app Qt6::Test Qt6::Quick Qt6::QuickControls2 Qt6::Qml)
  target_include_directories(${name} PRIVATE ${CMAKE_CURRENT_SOURCE_DIR}/../tests)
  target_compile_definitions(${name} PRIVATE
    FAKE_APPS_PY="${CMAKE_CURRENT_SOURCE_DIR}/tests/fake_files_app.py")
  taos_apps_use_common(${name})
  taos_apps_use_file_parts(${name})
  add_test(NAME apps_${name} COMMAND ${CMAKE_COMMAND} -E env XDG_RUNTIME_DIR=${CMAKE_CURRENT_BINARY_DIR}/rt_${name}
           QT_QPA_PLATFORM=offscreen QT_QUICK_BACKEND=software $<TARGET_FILE:${name}>)
  set_tests_properties(apps_${name} PROPERTIES TIMEOUT 300)
endfunction()

foreach(t tst_files_local tst_files_actions tst_files_folder tst_files_places)
  taos_files_test(${t})
endforeach()
# it times the event loop: nothing else may run beside it
set_tests_properties(apps_tst_files_local PROPERTIES RUN_SERIAL TRUE)
