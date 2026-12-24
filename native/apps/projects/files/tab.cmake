# SPDX-License-Identifier: AGPL-3.0-or-later
# The Files tab. Its sources, QML files and tests are listed here and in the parts' .cmake files.
# QML paths are relative to projects/; C++ sources need full paths; the test path is relative to this folder.
# src/ is on the include path. In a class, Q_OBJECT goes on its own line or moc skips it.
list(APPEND PROJECTS_QML files/TabInfo.qml files/FilesTab.qml files/FileList.qml files/FileRow.qml files/Breadcrumb.qml files/FileMenu.qml)
list(APPEND PROJECTS_TAB_SOURCES ${CMAKE_CURRENT_LIST_DIR}/src/filesengine.cpp ${CMAKE_CURRENT_LIST_DIR}/src/filesengine.h ${CMAKE_CURRENT_LIST_DIR}/src/fileactions.cpp ${CMAKE_CURRENT_LIST_DIR}/src/fileactions.h)
taos_projects_tab_test(files tests/tst_projects_files.cpp tests/tst_projects_files_actions.cpp)
foreach(files_part actions upload download grid reader)
  include(${CMAKE_CURRENT_LIST_DIR}/${files_part}.cmake)
endforeach()
