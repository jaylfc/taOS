# SPDX-License-Identifier: AGPL-3.0-or-later
add_library(taos_channels_engine OBJECT src/channelsengine.cpp src/channelrows.cpp src/channelchanges.cpp)
set_target_properties(taos_channels_engine PROPERTIES AUTOMOC ON POSITION_INDEPENDENT_CODE ON)
target_link_libraries(taos_channels_engine PUBLIC taosqt Qt6::Qml)
target_include_directories(taos_channels_engine PUBLIC ${CMAKE_CURRENT_SOURCE_DIR}/src)

set(TAOS_CHANNELS_QML Main.qml ChannelList.qml ChannelRow.qml ChannelPage.qml ChannelForm.qml AddSheet.qml KindTile.qml StateGlyph.qml NoChannel.qml kinds.js qmldir
  CACHE INTERNAL "")
taos_add_native_app(
  APP_ID my.taos.channels
  DISPLAY_NAME "Channels"
  COMMENT "How people reach your agents from other apps"
  QML_MAIN Main.qml
  QML_FILES ChannelList.qml ChannelRow.qml ChannelPage.qml ChannelForm.qml AddSheet.qml KindTile.qml StateGlyph.qml NoChannel.qml kinds.js qmldir
  LIBS Qt6::Quick Qt6::QuickControls2 taos_channels_engine)
taos_apps_use_common(taos-channels)
add_subdirectory(tests)
