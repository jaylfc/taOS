# SPDX-License-Identifier: AGPL-3.0-or-later
# The Notes tab. Its sources, QML files and tests are listed here and nowhere else.
list(APPEND PROJECTS_TAB_SOURCES
    ${CMAKE_CURRENT_LIST_DIR}/src/notedraft.cpp
    ${CMAKE_CURRENT_LIST_DIR}/src/notedraft.h
    ${CMAKE_CURRENT_LIST_DIR}/src/notesengine.cpp
    ${CMAKE_CURRENT_LIST_DIR}/src/notesengine_draft.cpp
    ${CMAKE_CURRENT_LIST_DIR}/src/notesengine.h)
list(APPEND PROJECTS_QML notes/TabInfo.qml notes/NotesTab.qml notes/NoteList.qml notes/NoteView.qml notes/NoteEditor.qml
    notes/NoteLeaveDialog.qml)
taos_projects_tab_test(notes tests/tst_projects_notes.cpp)
taos_projects_tab_test(notes_edit tests/tst_projects_notes_edit.cpp)
