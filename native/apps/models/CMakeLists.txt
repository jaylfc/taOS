# SPDX-License-Identifier: AGPL-3.0-or-later
find_package(Qt6 6.8 REQUIRED COMPONENTS Qml Quick QuickControls2)

# The engine as an OBJECT library: linked straight into the app and the tests
# so its QML registrations are not dropped.
add_library(taos_models_engine OBJECT
  src/providersengine.cpp src/providersengine.h src/providerrows.cpp src/providerchanges.cpp
  src/providerkeys.cpp src/providerpriority.cpp
  src/providerkinds.cpp src/providerkinds.h
  src/modelscatalogengine.cpp src/modelscatalogengine.h src/modelscatalogrows.cpp
  src/offlinemodelengine.cpp src/offlinemodelengine.h)
target_include_directories(taos_models_engine PUBLIC ${CMAKE_CURRENT_SOURCE_DIR}/src)
target_link_libraries(taos_models_engine PUBLIC taosqt Qt6::Core Qt6::Gui Qt6::Qml)
set_target_properties(taos_models_engine PROPERTIES POSITION_INDEPENDENT_CODE ON)

set(TAOS_MODELS_QML Main.qml ComputersPage.qml OfflineModelPage.qml ProviderMark.qml ProviderList.qml
  ProviderRow.qml ProviderPage.qml ModelList.qml CardGroup.qml CardRow.qml NoteCard.qml
  Sheet.qml AddSheet.qml EditSheet.qml RemoveSheet.qml qmldir)
# the Store's artwork for the services that have it (see ../store/assets/NOTICE)
set(TAOS_MODELS_LOGO_DIR ${CMAKE_CURRENT_SOURCE_DIR}/../store/assets/icons)
set(TAOS_MODELS_LOGOS ${TAOS_MODELS_LOGO_DIR}/openai.png ${TAOS_MODELS_LOGO_DIR}/deepseek.png
  ${TAOS_MODELS_LOGO_DIR}/ollama.png)
taos_add_native_app(
  APP_ID my.taos.models
  DISPLAY_NAME "Models"
  COMMENT "Local models, cloud AI services, and the offline model"
  QML_MAIN Main.qml
  QML_FILES ComputersPage.qml OfflineModelPage.qml ProviderMark.qml ProviderList.qml ProviderRow.qml
  ProviderPage.qml ModelList.qml CardGroup.qml CardRow.qml NoteCard.qml Sheet.qml AddSheet.qml
  EditSheet.qml RemoveSheet.qml qmldir
  LIBS Qt6::Quick Qt6::QuickControls2 taos_models_engine)
taos_apps_use_common(taos-models)
qt_add_resources(taos-models "taos-models_logos" PREFIX "/my.taos.models/icons" BASE ${TAOS_MODELS_LOGO_DIR}
  FILES ${TAOS_MODELS_LOGOS})
add_subdirectory(tests)
