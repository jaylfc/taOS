# SPDX-License-Identifier: AGPL-3.0-or-later
# The Canvas tab. Its sources, QML files and tests are listed here and nowhere else.
# QML paths are relative to projects/; C++ sources need full paths; the test path is relative to this folder:
#   list(APPEND PROJECTS_TAB_SOURCES ${CMAKE_CURRENT_LIST_DIR}/src/canvasengine.cpp ${CMAKE_CURRENT_LIST_DIR}/src/canvasengine.h)
#   taos_projects_tab_test(canvas tests/tst_projects_canvas.cpp)
# src/ is on the include path. In a class, Q_OBJECT goes on its own line or moc skips it.
# This card builds the live model and the readable outline. The drawn surface
# comes next, so TabInfo.ready stays false here and the tab stays hidden.
# The parts: edit.cmake (editing), shapes.cmake (shapes on the surface), media.cmake (pictures and copies).
include(${CMAKE_CURRENT_LIST_DIR}/edit.cmake)
include(${CMAKE_CURRENT_LIST_DIR}/shapes.cmake)
include(${CMAKE_CURRENT_LIST_DIR}/media.cmake)
list(APPEND PROJECTS_QML canvas/TabInfo.qml canvas/CanvasTab.qml canvas/CanvasOutline.qml)
list(APPEND PROJECTS_TAB_SOURCES ${CMAKE_CURRENT_LIST_DIR}/src/canvasengine.cpp ${CMAKE_CURRENT_LIST_DIR}/src/canvasengine.h
                                ${CMAKE_CURRENT_LIST_DIR}/src/canvasmodel.cpp ${CMAKE_CURRENT_LIST_DIR}/src/canvasmodel.h)
taos_projects_tab_test(canvas tests/tst_projects_canvas.cpp)
