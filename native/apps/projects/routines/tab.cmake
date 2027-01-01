# SPDX-License-Identifier: AGPL-3.0-or-later
# The Routines tab. Its sources, QML files and tests are listed here and nowhere else.
# QML paths are relative to projects/; C++ sources need full paths; the test path is relative to this folder:
#   list(APPEND PROJECTS_TAB_SOURCES ${CMAKE_CURRENT_LIST_DIR}/src/routinesengine.cpp ${CMAKE_CURRENT_LIST_DIR}/src/routinesengine.h)
#   taos_projects_tab_test(routines tests/tst_projects_routines.cpp)
# src/ is on the include path. In a class, Q_OBJECT goes on its own line or moc skips it.
list(APPEND PROJECTS_QML routines/TabInfo.qml routines/RoutinesTab.qml routines/RoutineRow.qml routines/RoutineSwitch.qml routines/RoutineForm.qml routines/qmldir)
list(APPEND PROJECTS_TAB_SOURCES
    ${CMAKE_CURRENT_LIST_DIR}/src/routinesengine.cpp
    ${CMAKE_CURRENT_LIST_DIR}/src/routinesengine.h
    ${CMAKE_CURRENT_LIST_DIR}/src/cronwords.cpp
    ${CMAKE_CURRENT_LIST_DIR}/src/cronwords.h
)
taos_projects_tab_test(routines tests/tst_projects_routines.cpp)
