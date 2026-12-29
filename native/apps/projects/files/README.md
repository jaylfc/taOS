# Projects: Files tab

The project's files, live. `FilesTab.qml` is the page; `TabInfo.qml` and `tab.cmake` add the tab. The list,
breadcrumb, upload, reader and engines are shared with the other file views: see
[common/files](../../common/files/README.md). The tab gives them the place `project:<slug>` and the name "this project".
The rules every tab follows are in [native/README.md](../../../README.md#projects-tabs).

Tests: `tests/tst_projects_files*.cpp` (`ctest -R apps_tst_projects_files`) against `tests/fake_files.py`.
`TAOS_FILES_SHOTS=<dir>` saves pictures.
