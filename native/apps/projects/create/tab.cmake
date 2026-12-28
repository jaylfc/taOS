# SPDX-License-Identifier: AGPL-3.0-or-later
# The new project form (not a tab: it never shows in the tab registry). Its sources, QML files and test are listed
# here and nowhere else, as in a tab folder.
list(APPEND PROJECTS_QML create/NewProject.qml)
list(APPEND PROJECTS_QML create/ElementsStep.qml)
list(APPEND PROJECTS_TAB_SOURCES ${CMAKE_CURRENT_LIST_DIR}/src/createengine.cpp ${CMAKE_CURRENT_LIST_DIR}/src/createengine.h
     ${CMAKE_CURRENT_LIST_DIR}/src/boardadopt.cpp ${CMAKE_CURRENT_LIST_DIR}/src/createelements.cpp ${CMAKE_CURRENT_LIST_DIR}/src/createelements.h)
taos_projects_tab_test(create tests/tst_projects_create.cpp)
taos_projects_tab_test(create_elements tests/tst_projects_create_elements.cpp)
