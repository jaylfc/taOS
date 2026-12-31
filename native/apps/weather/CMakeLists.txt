# SPDX-License-Identifier: AGPL-3.0-or-later
find_package(Qt6 6.8 REQUIRED COMPONENTS Qml Quick QuickControls2 Network)

add_library(taos_weather_engine OBJECT
  src/weatherengine.cpp src/weatherengine.h src/weathermodel.cpp src/weathermodel.h)
target_include_directories(taos_weather_engine PUBLIC ${CMAKE_CURRENT_SOURCE_DIR}/src)
target_link_libraries(taos_weather_engine PUBLIC taosqt Qt6::Core Qt6::Gui Qt6::Qml Qt6::Network)
set_target_properties(taos_weather_engine PROPERTIES POSITION_INDEPENDENT_CODE ON)

set(TAOS_WEATHER_QML Main.qml ForecastPane.qml WeatherIcon.qml PlaceList.qml qmldir)
taos_add_native_app(
  APP_ID my.taos.weather
  DISPLAY_NAME "Weather"
  COMMENT "The weather for the place you chose"
  QML_MAIN Main.qml
  QML_FILES ForecastPane.qml WeatherIcon.qml PlaceList.qml qmldir
  LIBS Qt6::Quick Qt6::QuickControls2 taos_weather_engine)
taos_apps_use_common(taos-weather)
add_subdirectory(tests)
