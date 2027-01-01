# SPDX-License-Identifier: AGPL-3.0-or-later
find_package(Qt6 6.8 REQUIRED COMPONENTS Qml Quick QuickControls2)

# The engine (list, filters, actions) as an OBJECT library: linked straight into
# the app and the tests so its QML registration is not dropped.
add_library(taos_agents_engine OBJECT src/agentdirectory.cpp src/agentview.cpp src/agentlayout.cpp src/agentlistmodel.cpp src/agentdirectory.h src/agentlistmodel.h)
target_include_directories(taos_agents_engine PUBLIC ${CMAKE_CURRENT_SOURCE_DIR}/src)
target_link_libraries(taos_agents_engine PUBLIC taosqt Qt6::Core Qt6::Gui Qt6::Qml)
set_target_properties(taos_agents_engine PROPERTIES POSITION_INDEPENDENT_CODE ON)

set(TAOS_AGENTS_QML Main.qml
  AgentRow.qml AgentList.qml AgentSide.qml MenuChoice.qml FilterMenu.qml
  OrganiseMenu.qml RenameSheet.qml LabelsSheet.qml
  ColourSwatches.qml ColourSheet.qml GroupPickerSheet.qml GroupMenu.qml
  ActivityList.qml AgentFacts.qml DetailPane.qml Tone.qml qmldir)
set(TAOS_AGENTS_PARTS ${TAOS_AGENTS_QML})
list(REMOVE_ITEM TAOS_AGENTS_PARTS Main.qml)
taos_add_native_app(
  APP_ID my.taos.agents
  DISPLAY_NAME "Agents"
  COMMENT "The agents deployed for you, where they run and what they are doing"
  QML_MAIN Main.qml
  QML_FILES ${TAOS_AGENTS_PARTS}
  LIBS Qt6::Quick Qt6::QuickControls2 taos_agents_engine)
taos_apps_use_common(taos-agents)
# The same QML list, for the tests that load the app against a fake controller.
set(TAOS_AGENTS_QML ${TAOS_AGENTS_QML} PARENT_SCOPE)
add_subdirectory(tests)
