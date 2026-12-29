# SPDX-License-Identifier: AGPL-3.0-or-later
find_package(Qt6 6.8 REQUIRED COMPONENTS Qml Quick QuickControls2)

# The engine as an OBJECT library: linked straight into the app and the tests
# so its QML registration is not dropped.
add_library(taos_calendar_engine OBJECT
  src/calendarengine.cpp src/calendarengine.h src/calendarviews.cpp src/calendarforms.cpp
  src/calendarwrites.cpp src/calendarsend.cpp
  src/caltime.cpp src/caltime.h src/callayout.cpp src/callayout.h)
target_include_directories(taos_calendar_engine PUBLIC ${CMAKE_CURRENT_SOURCE_DIR}/src)
target_link_libraries(taos_calendar_engine PUBLIC taosqt Qt6::Core Qt6::Gui Qt6::Qml)
set_target_properties(taos_calendar_engine PROPERTIES POSITION_INDEPENDENT_CODE ON)

set(TAOS_CALENDAR_QML Main.qml qmldir
  CalendarList.qml AgendaCard.qml CalToolbar.qml DateField.qml DetailsContent.qml
  EventBlock.qml EventChip.qml EventDetails.qml EventEditor.qml
  GridSkeleton.qml MiniMonth.qml MonthView.qml NoticeBar.qml
  PhoneView.qml ScopeSheet.qml SideLabel.qml Sidebar.qml
  TimeField.qml TimeGrid.qml)
set(_files ${TAOS_CALENDAR_QML})
list(REMOVE_ITEM _files Main.qml)
taos_add_native_app(
  APP_ID my.taos.calendar
  DISPLAY_NAME "Calendar"
  COMMENT "Your days, weeks and months"
  CATEGORIES Office Calendar
  QML_MAIN Main.qml
  QML_FILES ${_files}
  LIBS Qt6::Quick Qt6::QuickControls2 taos_calendar_engine)
taos_apps_use_common(taos-calendar)
add_subdirectory(tests)
