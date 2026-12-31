# SPDX-License-Identifier: AGPL-3.0-or-later
find_package(Qt6 6.8 REQUIRED COMPONENTS Qml Quick QuickControls2)

add_subdirectory(core)
# The Store program links the real confirmation directory. Tests link the other one (see tests/CMakeLists.txt).
include(${CMAKE_CURRENT_SOURCE_DIR}/../../shell/appgroups/ownerdir.cmake)

set(TAOS_STORE_QML Main.qml StableModel.qml Words.js GetButton.qml AppRow.qml CompactGrid.qml SystemAppsList.qml IconRow.qml Pill.qml ListPage.qml NoBrowserBanner.qml WebAppInstances.qml
    ThemesPage.qml InstalledPage.qml DiscoverPage.qml DiscoverHero.qml ThemeShelf.qml DetailPage.qml DetailHead.qml Facts.qml
    ConsentBlock.qml PluginFacts.qml GroupSection.qml StoreSide.qml StoreHeader.qml StoreNotices.qml AddWebsiteDialog.qml
    GroupPicker.qml MoveToGroupDialog.qml)
set(TAOS_STORE_QML_ABS)
foreach(f ${TAOS_STORE_QML})
  list(APPEND TAOS_STORE_QML_ABS ${CMAKE_CURRENT_SOURCE_DIR}/qml/${f})
endforeach()

# main() is the foundation's generated one plus the Store's QML types (see src/main.cpp for why it is not generated).
taos_add_native_app(
  APP_ID my.taos.store
  DISPLAY_NAME "Store"
  COMMENT "Apps, web apps, models and themes for this device"
  CATEGORIES System Utility
  SOURCES src/main.cpp
  LIBS taos_store_core Qt6::Quick Qt6::QuickControls2 taos_appgroups_ownerdir)
qt_add_resources(taos-store "taos-store_qml" PREFIX "/my.taos.store" BASE ${CMAKE_CURRENT_SOURCE_DIR}/qml FILES ${TAOS_STORE_QML_ABS})
qt_add_resources(taos-store "taos-store_catalog" PREFIX "/my.taos.store/catalog" BASE ${CMAKE_CURRENT_SOURCE_DIR}/catalog
                 FILES ${CMAKE_CURRENT_SOURCE_DIR}/catalog/webapps.json)
# the saved catalogue and its artwork (see assets/NOTICE); `assets/` is read at /my.taos.store/assets
file(GLOB_RECURSE TAOS_STORE_ART CONFIGURE_DEPENDS ${CMAKE_CURRENT_SOURCE_DIR}/assets/icons/* ${CMAKE_CURRENT_SOURCE_DIR}/assets/covers/*)
qt_add_resources(taos-store "taos-store_art" PREFIX "/my.taos.store" BASE ${CMAKE_CURRENT_SOURCE_DIR}
                 FILES ${TAOS_STORE_ART} ${CMAKE_CURRENT_SOURCE_DIR}/catalog/snapshot.json
                 ${CMAKE_CURRENT_SOURCE_DIR}/catalog/art-index.json ${CMAKE_CURRENT_SOURCE_DIR}/catalog/curated.json)
taos_apps_use_common(taos-store)

# The picture scripts start this build. It is the same program with the test lookup of the confirmation
# directory (TAOS_APPGROUPS_OWNER_DIR) in place of the real one, so the scripts never touch /run/user/<uid>/taos.
# Never installed.
add_executable(taos-store-for-tests src/main.cpp)
target_link_libraries(taos-store-for-tests PRIVATE taosqt taos_store_core Qt6::Quick Qt6::QuickControls2
                      taos_appgroups_ownerdir_for_tests)
target_compile_definitions(taos-store-for-tests PRIVATE TAOS_APP_ID="my.taos.store" TAOS_APP_NAME="Store")
qt_add_resources(taos-store-for-tests "taos-store-for-tests_qml" PREFIX "/my.taos.store" BASE ${CMAKE_CURRENT_SOURCE_DIR}/qml FILES ${TAOS_STORE_QML_ABS})
qt_add_resources(taos-store-for-tests "taos-store-for-tests_catalog" PREFIX "/my.taos.store/catalog" BASE ${CMAKE_CURRENT_SOURCE_DIR}/catalog
                 FILES ${CMAKE_CURRENT_SOURCE_DIR}/catalog/webapps.json)
qt_add_resources(taos-store-for-tests "taos-store-for-tests_art" PREFIX "/my.taos.store" BASE ${CMAKE_CURRENT_SOURCE_DIR}
                 FILES ${TAOS_STORE_ART} ${CMAKE_CURRENT_SOURCE_DIR}/catalog/snapshot.json
                 ${CMAKE_CURRENT_SOURCE_DIR}/catalog/art-index.json ${CMAKE_CURRENT_SOURCE_DIR}/catalog/curated.json)
taos_apps_use_common(taos-store-for-tests)
set(TAOS_STORE_QML ${TAOS_STORE_QML} PARENT_SCOPE)
add_test(NAME store_binary_has_no_owner_env
         COMMAND sh ${CMAKE_CURRENT_SOURCE_DIR}/../../shell/appgroups/tests/check-no-owner-env.sh $<TARGET_FILE:taos-store>
                 TAOS_APPGROUPS_OWNER_DIR TAOS_APPGROUPS_BIN)


# Reads the catalogues of Flathub and Debian and writes the Store's search index. The Store starts it beside itself.
find_package(Qt6 6.8 REQUIRED COMPONENTS Sql)
find_package(PkgConfig REQUIRED)
pkg_check_modules(YAML REQUIRED IMPORTED_TARGET yaml-0.1)
find_package(ZLIB REQUIRED)
add_executable(taos-store-index src/systemapps/indexer_main.cpp src/systemapps/indexer_parse.cpp
               src/systemapps/indexer_debian.cpp src/systemapps/indexer_util.cpp src/systemapps/indexer_write.cpp
               src/systemapps/searchfold.cpp src/systemapps/cataloguefiles.cpp)
qt_add_resources(taos-store-index "taos-store-index_maps" PREFIX "/taos-store-index" BASE ${CMAKE_CURRENT_SOURCE_DIR}/catalog
                 FILES ${CMAKE_CURRENT_SOURCE_DIR}/catalog/own-ids.json ${CMAKE_CURRENT_SOURCE_DIR}/catalog/same-app.json)
target_link_libraries(taos-store-index PRIVATE Qt6::Core Qt6::Sql PkgConfig::YAML ZLIB::ZLIB)
add_subdirectory(tests)
