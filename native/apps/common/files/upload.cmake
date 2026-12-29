# SPDX-License-Identifier: AGPL-3.0-or-later
# File parts: the upload part. Its QML files and C++ sources are listed here.
list(APPEND TAOS_FILE_PARTS_QML UploadArea.qml TransferBar.qml)
list(APPEND TAOS_FILE_PARTS_SOURCES ${CMAKE_CURRENT_LIST_DIR}/src/uploads.cpp ${CMAKE_CURRENT_LIST_DIR}/src/uploads.h)
