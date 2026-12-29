# SPDX-License-Identifier: AGPL-3.0-or-later
find_package(Qt6 6.8 REQUIRED COMPONENTS Qml Quick QuickControls2)
# The engine as an OBJECT library: linked straight into the app and the tests
# so its QML registration is not dropped.
add_library(taos_calculator_engine OBJECT
  src/calcengine.cpp src/calcengine.h src/calcmath.cpp src/calcmath.h)
target_include_directories(taos_calculator_engine PUBLIC ${CMAKE_CURRENT_SOURCE_DIR}/src)
target_link_libraries(taos_calculator_engine PUBLIC taosqt Qt6::Core Qt6::Gui Qt6::Qml)
set_target_properties(taos_calculator_engine PROPERTIES POSITION_INDEPENDENT_CODE ON)
set(TAOS_CALCULATOR_QML Main.qml Keypad.qml Key.qml Display.qml HistoryList.qml qmldir)
taos_add_native_app(
  APP_ID my.taos.calculator
  DISPLAY_NAME "Calculator"
  COMMENT "Sums, with a history of this session"
  QML_MAIN Main.qml
  QML_FILES Keypad.qml Key.qml Display.qml HistoryList.qml qmldir
  LIBS Qt6::Quick Qt6::QuickControls2 taos_calculator_engine)
taos_apps_use_common(taos-calculator)
add_subdirectory(tests)
