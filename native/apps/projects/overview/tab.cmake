# SPDX-License-Identifier: AGPL-3.0-or-later
# The Overview tab. Its sources, QML files and tests are listed here and nowhere else.
list(APPEND PROJECTS_TAB_SOURCES
  ${CMAKE_CURRENT_LIST_DIR}/src/overviewengine.cpp
  ${CMAKE_CURRENT_LIST_DIR}/src/overviewengine.h)
list(APPEND PROJECTS_TAB_SOURCES
  ${CMAKE_CURRENT_LIST_DIR}/src/elementsengine.cpp
  ${CMAKE_CURRENT_LIST_DIR}/src/elementsengine.h)
include(${CMAKE_CURRENT_LIST_DIR}/people.cmake)
include(${CMAKE_CURRENT_LIST_DIR}/elements.cmake)
list(APPEND PROJECTS_QML
  overview/TabInfo.qml
  overview/OverviewTab.qml
  overview/StatTile.qml
  overview/ProjectHeader.qml
  overview/RecentCard.qml)
taos_projects_tab_test(overview tests/tst_projects_overview.cpp)
