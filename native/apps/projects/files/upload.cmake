# SPDX-License-Identifier: AGPL-3.0-or-later
# Files: the upload part. Its sources, QML files and tests are listed here.
list(APPEND PROJECTS_QML files/UploadArea.qml files/TransferBar.qml)
list(APPEND PROJECTS_TAB_SOURCES ${CMAKE_CURRENT_LIST_DIR}/src/uploads.cpp ${CMAKE_CURRENT_LIST_DIR}/src/uploads.h)
taos_projects_tab_test(files_upload tests/tst_projects_files_upload.cpp)
