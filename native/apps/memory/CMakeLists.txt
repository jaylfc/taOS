# SPDX-License-Identifier: AGPL-3.0-or-later
find_package(Qt6 6.8 REQUIRED COMPONENTS Network Qml Quick QuickControls2)

# The engine as an OBJECT library: linked straight into the app and the tests
# so its QML registration is not dropped.
add_library(taos_memory_engine OBJECT
  src/memoryengine.cpp src/memoryengine.h src/memoryviews.cpp src/memorysessions.cpp
  src/memorychanges.cpp src/memorywords.cpp src/memorywords.h)
target_include_directories(taos_memory_engine PUBLIC ${CMAKE_CURRENT_SOURCE_DIR}/src)
target_link_libraries(taos_memory_engine PUBLIC taosqt Qt6::Core Qt6::Gui Qt6::Qml Qt6::Network)
set_target_properties(taos_memory_engine PROPERTIES POSITION_INDEPENDENT_CODE ON)

set(TAOS_MEMORY_PAGES PageFrame.qml SectionTitle.qml Disc.qml PickRow.qml PageList.qml OverviewPage.qml DateButton.qml MonthGrid.qml
  SessionsPage.qml SessionReader.qml HowPage.qml AgentsPage.qml SettingField.qml SettingsPage.qml ModelSheet.qml
  ServiceSheet.qml qmldir)
set(TAOS_MEMORY_QML Main.qml ${TAOS_MEMORY_PAGES})
taos_add_native_app(
  APP_ID my.taos.memory
  DISPLAY_NAME "Memory"
  COMMENT "What your agents remember, and how it is sorted"
  QML_MAIN Main.qml
  QML_FILES ${TAOS_MEMORY_PAGES}
  LIBS Qt6::Quick Qt6::QuickControls2 taos_memory_engine)
taos_apps_use_common(taos-memory)
add_subdirectory(tests)
