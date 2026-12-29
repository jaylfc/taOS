# SPDX-License-Identifier: AGPL-3.0-or-later
# The Files tab. Its QML and tests are listed here; what it shows files with is shared (common/files/files.cmake).
# QML paths are relative to projects/; C++ sources need full paths; the test path is relative to this folder.
# src/ is on the include path. In a class, Q_OBJECT goes on its own line or moc skips it.
list(APPEND PROJECTS_QML files/TabInfo.qml files/FilesTab.qml)
foreach(name files files_actions files_docs files_upload)
  taos_projects_tab_test(${name} tests/tst_projects_${name}.cpp)
endforeach()
