# SPDX-License-Identifier: AGPL-3.0-or-later
# The Lists tab. Its sources, QML files and tests are listed here and nowhere else.
# QML paths are relative to projects/; C++ sources need full paths; the test path is relative to this folder.
# src/ is on the include path. In a class, Q_OBJECT goes on its own line or moc skips it.
list(APPEND PROJECTS_TAB_SOURCES ${CMAKE_CURRENT_LIST_DIR}/src/listsengine.cpp ${CMAKE_CURRENT_LIST_DIR}/src/listsengine.h ${CMAKE_CURRENT_LIST_DIR}/src/listschanges.cpp ${CMAKE_CURRENT_LIST_DIR}/src/listsreorder.cpp ${CMAKE_CURRENT_LIST_DIR}/src/listorder.cpp ${CMAKE_CURRENT_LIST_DIR}/src/listorder.h)
list(APPEND PROJECTS_QML lists/TabInfo.qml lists/ListsTab.qml lists/ListRail.qml lists/EntryRow.qml lists/EntryDetails.qml lists/EntryMenu.qml lists/EntriesView.qml lists/ConfirmBar.qml)
taos_projects_tab_test(lists tests/tst_projects_lists.cpp)
taos_projects_tab_test(lists_late tests/tst_projects_lists_late.cpp)
taos_projects_tab_test(lists_edit tests/tst_projects_lists_edit.cpp)
taos_projects_tab_test(lists_order tests/tst_projects_lists_order.cpp)
# The fake controller itself: a write it still holds must not reach the next test's data.
add_test(NAME apps_tst_projects_lists_fake COMMAND python3 -B ${CMAKE_CURRENT_LIST_DIR}/tests/test_fake_lists.py)
