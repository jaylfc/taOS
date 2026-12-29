# SPDX-License-Identifier: AGPL-3.0-or-later
# File parts: the reader part. Its QML files and C++ sources are listed here.
list(APPEND TAOS_FILE_PARTS_QML DocView.qml DocOutline.qml)
list(APPEND TAOS_FILE_PARTS_SOURCES ${CMAKE_CURRENT_LIST_DIR}/src/docengine.cpp ${CMAKE_CURRENT_LIST_DIR}/src/docengine.h ${CMAKE_CURRENT_LIST_DIR}/src/docstyle.cpp ${CMAKE_CURRENT_LIST_DIR}/src/docstyle.h)
