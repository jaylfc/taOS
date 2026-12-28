# SPDX-License-Identifier: AGPL-3.0-or-later
find_package(Qt6 6.8 REQUIRED COMPONENTS Qml Quick QuickControls2)

# The engine as an OBJECT library: linked straight into the app and the tests
# so its QML registration is not dropped.
add_library(taos_providers_engine OBJECT
  src/providersengine.cpp src/providersengine.h src/providerrows.cpp src/providerchanges.cpp
  src/providerkinds.cpp src/providerkinds.h)
target_include_directories(taos_providers_engine PUBLIC ${CMAKE_CURRENT_SOURCE_DIR}/src)
target_link_libraries(taos_providers_engine PUBLIC taosqt Qt6::Core Qt6::Gui Qt6::Qml)
set_target_properties(taos_providers_engine PROPERTIES POSITION_INDEPENDENT_CODE ON)

set(TAOS_PROVIDERS_QML Main.qml ProviderMark.qml ProviderList.qml ProviderRow.qml ProviderPage.qml ModelList.qml CardGroup.qml
  CardRow.qml NoteCard.qml Sheet.qml AddSheet.qml EditSheet.qml RemoveSheet.qml qmldir)
# the Store's artwork for the services that have it (see ../store/assets/NOTICE)
set(TAOS_PROVIDERS_LOGO_DIR ${CMAKE_CURRENT_SOURCE_DIR}/../store/assets/icons)
set(TAOS_PROVIDERS_LOGOS ${TAOS_PROVIDERS_LOGO_DIR}/openai.png ${TAOS_PROVIDERS_LOGO_DIR}/deepseek.png
  ${TAOS_PROVIDERS_LOGO_DIR}/ollama.png)
taos_add_native_app(
  APP_ID my.taos.providers
  DISPLAY_NAME "Providers"
  COMMENT "The AI services and programs your agents get models from"
  QML_MAIN Main.qml
  QML_FILES ProviderMark.qml ProviderList.qml ProviderRow.qml ProviderPage.qml ModelList.qml CardGroup.qml
  CardRow.qml NoteCard.qml Sheet.qml AddSheet.qml EditSheet.qml RemoveSheet.qml qmldir
  LIBS Qt6::Quick Qt6::QuickControls2 taos_providers_engine)
taos_apps_use_common(taos-providers)
qt_add_resources(taos-providers "taos-providers_logos" PREFIX "/my.taos.providers/icons" BASE ${TAOS_PROVIDERS_LOGO_DIR}
  FILES ${TAOS_PROVIDERS_LOGOS})
add_subdirectory(tests)
