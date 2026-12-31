# SPDX-License-Identifier: AGPL-3.0-or-later
find_package(Qt6 6.8 REQUIRED COMPONENTS Qml Quick QuickControls2 Test Sql)
find_package(ZLIB REQUIRED)
find_program(PYTHON3 python3 REQUIRED)

set(STORE_DIR ${CMAKE_CURRENT_SOURCE_DIR}/..)
set(FAKE_STORE_PY ${CMAKE_CURRENT_SOURCE_DIR}/fake_store_controller.py)
set(FAKE_BROWSER_SH ${STORE_DIR}/../../shell/webapp/tests/fakebrowser.sh)

function(taos_store_test name)
  add_executable(${name} ${name}.cpp)
  target_link_libraries(${name} PRIVATE taosqt Qt6::Test Qt6::Quick Qt6::QuickControls2 Qt6::Qml taos_store_core taos_appgroups_ownerdir_for_tests)
  target_include_directories(${name} PRIVATE ${CMAKE_SOURCE_DIR}/tests ${STORE_DIR}/src)
  target_compile_definitions(${name} PRIVATE FAKE_APPS_PY="${FAKE_STORE_PY}" FAKE_BROWSER="${FAKE_BROWSER_SH}" FAKE_APPGROUPS="${CMAKE_CURRENT_SOURCE_DIR}/fake_appgroups.sh"
                             WEBAPPS_JSON="${STORE_DIR}/catalog/webapps.json" SNAPSHOT_JSON="${STORE_DIR}/catalog/snapshot.json")
  taos_apps_use_common(${name})
  set(_files)
  foreach(f ${TAOS_STORE_QML})
    list(APPEND _files ${STORE_DIR}/qml/${f})
  endforeach()
  qt_add_resources(${name} "${name}_store" PREFIX "/my.taos.store" BASE ${STORE_DIR}/qml FILES ${_files})
  qt_add_resources(${name} "${name}_catalog" PREFIX "/my.taos.store/catalog" BASE ${STORE_DIR}/catalog FILES ${STORE_DIR}/catalog/webapps.json)
  # a private runtime dir and home: the owner's session, themes and web apps are never touched
  add_test(NAME apps_${name} COMMAND ${CMAKE_COMMAND} -E env XDG_RUNTIME_DIR=${CMAKE_CURRENT_BINARY_DIR}/rt_${name}
           HOME=${CMAKE_CURRENT_BINARY_DIR}/home_${name} XDG_DATA_HOME=${CMAKE_CURRENT_BINARY_DIR}/home_${name}/data
           XDG_CONFIG_HOME=${CMAKE_CURRENT_BINARY_DIR}/home_${name}/config
           TAOS_APPEARANCE_MIRROR_DIR=${CMAKE_CURRENT_BINARY_DIR}/home_${name}/mirror
           TAOS_SYSTEM_APPEARANCE=${CMAKE_CURRENT_BINARY_DIR}/home_${name}/etc-appearance.json
           TAOS_SYSTEM_THEME_DIR=${CMAKE_CURRENT_BINARY_DIR}/home_${name}/system-themes
           TAOS_APPGROUPS_OWNER_DIR=${CMAKE_CURRENT_BINARY_DIR}/rt_${name}/taos
           TAOS_WEBAPP_NO_NETWORK=1 QT_QPA_PLATFORM=offscreen QT_QUICK_BACKEND=software $<TARGET_FILE:${name}>)
  set_tests_properties(apps_${name} PROPERTIES TIMEOUT 300)
endfunction()

taos_store_test(tst_store_logic)
taos_store_test(tst_store_ui)
taos_store_test(tst_store_touch)
taos_store_test(tst_store_pills)
# the programs of Flathub and Debian in the window
taos_store_test(tst_store_sysapps)
target_compile_definitions(tst_store_sysapps PRIVATE TAOS_STORE_INDEXER="$<TARGET_FILE:taos-store-index>" TAOS_STORE_DIR="${STORE_DIR}")
add_dependencies(tst_store_sysapps taos-store-index)
# the new look: its own catalogue files (TAOS_STORE_CATALOG_DIR), the Store's cover pictures
taos_store_test(tst_store_look)
file(GLOB _covers ${STORE_DIR}/assets/covers/*)
qt_add_resources(tst_store_look "tst_store_look_covers" PREFIX "/my.taos.store" BASE ${STORE_DIR} FILES ${_covers})
set_tests_properties(apps_tst_store_look PROPERTIES TIMEOUT 600)

# pictures of every state, for review (shots.sh runs it; it is not a test)
add_executable(store_shots EXCLUDE_FROM_ALL store_shots.cpp)
target_link_libraries(store_shots PRIVATE taosqt taos_common Qt6::Test Qt6::Quick Qt6::QuickControls2 Qt6::Qml taos_store_core taos_appgroups_ownerdir_for_tests)
target_include_directories(store_shots PRIVATE ${CMAKE_SOURCE_DIR}/tests ${STORE_DIR}/src)
target_compile_definitions(store_shots PRIVATE FAKE_APPS_PY="${FAKE_STORE_PY}" FAKE_BROWSER="${FAKE_BROWSER_SH}"
  FAKE_APPGROUPS="${CMAKE_CURRENT_SOURCE_DIR}/fake_appgroups.sh" WEBAPPS_JSON="${STORE_DIR}/catalog/webapps.json"
  SNAPSHOT_JSON="${STORE_DIR}/catalog/snapshot.json" TAOS_STORE_INDEXER="$<TARGET_FILE:taos-store-index>" TAOS_STORE_DIR="${STORE_DIR}")
add_dependencies(store_shots taos-store-index)
taos_apps_use_common(store_shots)
set(_shot_qml)
foreach(f ${TAOS_STORE_QML})
  list(APPEND _shot_qml ${STORE_DIR}/qml/${f})
endforeach()
qt_add_resources(store_shots "store_shots_qml" PREFIX "/my.taos.store" BASE ${STORE_DIR}/qml FILES ${_shot_qml})
file(GLOB_RECURSE _shot_art ${STORE_DIR}/assets/icons/* ${STORE_DIR}/assets/covers/*)
qt_add_resources(store_shots "store_shots_art" PREFIX "/my.taos.store" BASE ${STORE_DIR}
  FILES ${_shot_art} ${STORE_DIR}/catalog/webapps.json ${STORE_DIR}/catalog/snapshot.json ${STORE_DIR}/catalog/art-index.json
        ${STORE_DIR}/catalog/curated.json)

# The search index: the reader of the catalogues, the part inside the Store, and what brings the catalogues here.
set(_SYS ${STORE_DIR}/src/systemapps)
foreach(name tst_index_reader tst_index_search tst_index_build tst_store_catalogues)
  add_executable(${name} ${name}.cpp ${_SYS}/sysindex.cpp ${_SYS}/sysindex.h ${_SYS}/sysindex_query.cpp ${_SYS}/sysindex_worker.h
                 ${_SYS}/searchfold.cpp ${_SYS}/cataloguefiles.cpp ${_SYS}/storecatalogues.cpp ${_SYS}/storecatalogues.h ${_SYS}/appsource.h
                 index_test_util.h fakesource.h)
  target_link_libraries(${name} PRIVATE Qt6::Test Qt6::Core Qt6::Sql ZLIB::ZLIB)
  target_include_directories(${name} PRIVATE ${STORE_DIR}/src)
  target_compile_definitions(${name} PRIVATE TAOS_STORE_INDEXER="$<TARGET_FILE:taos-store-index>" TAOS_STORE_DIR="${STORE_DIR}")
  set_target_properties(${name} PROPERTIES AUTOMOC ON)
  add_dependencies(${name} taos-store-index)
  add_test(NAME apps_${name} COMMAND ${name})
  set_tests_properties(apps_${name} PROPERTIES TIMEOUT 120)
endforeach()
