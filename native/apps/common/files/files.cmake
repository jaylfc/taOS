# SPDX-License-Identifier: AGPL-3.0-or-later
# The file parts (the list, breadcrumb, live folder, upload and reader) that an app shows a place's files with.
# An app or a test takes them with
#   taos_apps_use_file_parts(<target>)
# and its QML says `import Taos.FileParts 1.0`. Each part's .cmake lists its own QML and C++.
include_guard(GLOBAL)

set(TAOS_FILE_PARTS_QML qmldir FileList.qml FileRow.qml Breadcrumb.qml)
set(TAOS_FILE_PARTS_SOURCES ${CMAKE_CURRENT_LIST_DIR}/src/filesengine.cpp ${CMAKE_CURRENT_LIST_DIR}/src/filesengine.h
    ${CMAKE_CURRENT_LIST_DIR}/src/filerows.cpp ${CMAKE_CURRENT_LIST_DIR}/src/filerows.h)
foreach(files_part actions upload download grid reader)
  include(${CMAKE_CURRENT_LIST_DIR}/${files_part}.cmake)
endforeach()

# An OBJECT library, so that the QML registrations are not dropped by the linker.
add_library(taos_file_parts OBJECT ${TAOS_FILE_PARTS_SOURCES})
target_include_directories(taos_file_parts PUBLIC ${CMAKE_CURRENT_LIST_DIR}/src)
# QtQuick: the reader writes into the view's text document
target_link_libraries(taos_file_parts PUBLIC taosqt Qt6::Core Qt6::Gui Qt6::Qml Qt6::Quick)
set_target_properties(taos_file_parts PROPERTIES POSITION_INDEPENDENT_CODE ON)

# kept for the function, which is called from other directories
set_property(GLOBAL PROPERTY TAOS_FILE_PARTS_DIR ${CMAKE_CURRENT_LIST_DIR})
set_property(GLOBAL PROPERTY TAOS_FILE_PARTS_QML ${TAOS_FILE_PARTS_QML})

# Adds the file parts to an app (or test) target that already takes taos_apps_use_common.
function(taos_apps_use_file_parts target)
  target_link_libraries(${target} PRIVATE taos_file_parts)
  get_property(_dir GLOBAL PROPERTY TAOS_FILE_PARTS_DIR)
  get_property(_qml GLOBAL PROPERTY TAOS_FILE_PARTS_QML)
  list(TRANSFORM _qml PREPEND ${_dir}/)
  qt_add_resources(${target} "${target}_file_parts_qml" PREFIX "/taos/qml/Taos/FileParts" BASE ${_dir} FILES ${_qml})
endfunction()

# The parts on their own, against the fake controller of the Projects app.
add_executable(tst_file_parts ${CMAKE_CURRENT_LIST_DIR}/tests/tst_file_parts.cpp)
target_link_libraries(tst_file_parts PRIVATE Qt6::Test Qt6::Quick Qt6::QuickControls2 Qt6::Qml)
target_include_directories(tst_file_parts PRIVATE ${CMAKE_CURRENT_LIST_DIR}/../../tests)
target_compile_definitions(tst_file_parts PRIVATE FILE_PARTS_DIR="${CMAKE_CURRENT_LIST_DIR}"
                           FAKE_APPS_PY="${CMAKE_CURRENT_LIST_DIR}/../../projects/tests/fake_projects_controller.py")
taos_apps_use_common(tst_file_parts)
taos_apps_use_file_parts(tst_file_parts)
add_test(NAME apps_tst_file_parts COMMAND ${CMAKE_COMMAND} -E env XDG_RUNTIME_DIR=${CMAKE_CURRENT_BINARY_DIR}/rt_file_parts
         QT_QPA_PLATFORM=offscreen QT_QUICK_BACKEND=software $<TARGET_FILE:tst_file_parts>)
set_tests_properties(apps_tst_file_parts PROPERTIES TIMEOUT 300)
