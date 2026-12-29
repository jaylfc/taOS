# SPDX-License-Identifier: AGPL-3.0-or-later
# The Settings tab. Its sources, QML files and tests are listed here and nowhere else.
list(APPEND PROJECTS_TAB_SOURCES
  ${CMAKE_CURRENT_LIST_DIR}/src/settingsengine.cpp
  ${CMAKE_CURRENT_LIST_DIR}/src/settingsengine.h
  ${CMAKE_CURRENT_LIST_DIR}/src/boardleave.cpp)
list(APPEND PROJECTS_QML
  settings/TabInfo.qml
  settings/SettingsTab.qml
  settings/DangerZone.qml
  settings/ArchivedProjects.qml)
taos_projects_tab_test(settings tests/tst_projects_settings.cpp)
