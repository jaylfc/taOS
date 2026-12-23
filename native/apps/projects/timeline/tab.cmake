# SPDX-License-Identifier: AGPL-3.0-or-later
# The Timeline tab. Its sources, QML files and tests are listed here and nowhere else.
# QML paths are relative to projects/; C++ sources need full paths; the test path is relative to this folder:
#   list(APPEND PROJECTS_TAB_SOURCES ${CMAKE_CURRENT_LIST_DIR}/src/timelineengine.cpp ${CMAKE_CURRENT_LIST_DIR}/src/timelineengine.h)
#   taos_projects_tab_test(timeline tests/tst_projects_timeline.cpp)
# src/ is on the include path. In a class, Q_OBJECT goes on its own line or moc skips it.
list(APPEND PROJECTS_QML timeline/TabInfo.qml timeline/TimelineTab.qml)
