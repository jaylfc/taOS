# SPDX-License-Identifier: AGPL-3.0-or-later
# Files: the reader part. Its sources, QML files and tests are listed here.
list(APPEND PROJECTS_QML files/DocView.qml files/DocOutline.qml)
list(APPEND PROJECTS_TAB_SOURCES ${CMAKE_CURRENT_LIST_DIR}/src/docengine.cpp ${CMAKE_CURRENT_LIST_DIR}/src/docengine.h
     ${CMAKE_CURRENT_LIST_DIR}/src/docstyle.cpp ${CMAKE_CURRENT_LIST_DIR}/src/docstyle.h)
taos_projects_tab_test(files_docs tests/tst_projects_files_docs.cpp)
# the reader writes into the view's text document (QtQuick); the engine target is made after the tabs are listed
cmake_language(DEFER CALL target_link_libraries taos_projects_engine PUBLIC Qt6::Quick)
