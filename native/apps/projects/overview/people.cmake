# SPDX-License-Identifier: AGPL-3.0-or-later
list(APPEND PROJECTS_QML overview/PeopleCard.qml)
list(APPEND PROJECTS_TAB_SOURCES
  ${CMAKE_CURRENT_LIST_DIR}/src/overviewpeople.cpp
  ${CMAKE_CURRENT_LIST_DIR}/src/overviewpeople.h)
# The test path is relative to this folder, as the other tabs register theirs.
taos_projects_tab_test(overview_people tests/tst_projects_overview_people.cpp)
