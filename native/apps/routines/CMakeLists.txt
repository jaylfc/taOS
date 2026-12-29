# SPDX-License-Identifier: AGPL-3.0-or-later
find_package(Qt6 6.8 REQUIRED COMPONENTS Qml Quick QuickControls2)

# The engine as an OBJECT library: linked straight into the app and the tests
# so its QML registration is not dropped.
add_library(taos_routines_engine OBJECT
  src/routinesengine.cpp src/routinesengine.h src/routinerows.cpp src/routinechanges.cpp
  src/cron.cpp src/cron.h)
target_include_directories(taos_routines_engine PUBLIC ${CMAKE_CURRENT_SOURCE_DIR}/src)
target_link_libraries(taos_routines_engine PUBLIC taosqt Qt6::Core Qt6::Gui Qt6::Qml)
set_target_properties(taos_routines_engine PROPERTIES POSITION_INDEPENDENT_CODE ON)

set(TAOS_ROUTINES_QML Main.qml RoutineList.qml RoutineRow.qml RoutinePage.qml NewSheet.qml RoutineForm.qml
  SchedulePicker.qml PresetStep.qml qmldir)
taos_add_native_app(
  APP_ID my.taos.routines
  DISPLAY_NAME "Routines"
  COMMENT "What your agents and the controller do on a schedule"
  QML_MAIN Main.qml
  QML_FILES RoutineList.qml RoutineRow.qml RoutinePage.qml NewSheet.qml RoutineForm.qml
  SchedulePicker.qml PresetStep.qml qmldir
  LIBS Qt6::Quick Qt6::QuickControls2 taos_routines_engine)
taos_apps_use_common(taos-routines)
add_subdirectory(tests)
