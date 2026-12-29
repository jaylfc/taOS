# SPDX-License-Identifier: AGPL-3.0-or-later
# Files: the actions part. Its sources, QML files and tests are listed here.
list(APPEND PROJECTS_QML files/FileActions.qml)
list(APPEND PROJECTS_TAB_SOURCES ${CMAKE_CURRENT_LIST_DIR}/src/fileactions.cpp ${CMAKE_CURRENT_LIST_DIR}/src/fileactions.h)
taos_projects_tab_test(files_actions tests/tst_projects_files_actions.cpp)
