# SPDX-License-Identifier: AGPL-3.0-or-later
# Tests of Survival Studio. The engine test and the CLI run with no display; the window test loads the real QML
# offscreen in a private home, against the apps' fake controller.
find_package(Qt6 6.8 REQUIRED COMPONENTS Test Quick QuickControls2)
find_program(PYTHON3 python3)

add_executable(tst_survival_engine tst_survival_engine.cpp)
target_link_libraries(tst_survival_engine PRIVATE taos_survival_core Qt6::Test)
target_include_directories(tst_survival_engine PRIVATE ${CMAKE_CURRENT_SOURCE_DIR})
target_compile_definitions(tst_survival_engine PRIVATE SURVIVAL_CLI="$<TARGET_FILE:taos-survival-cli>"
                           SURVIVAL_CATALOG_DIR="${CMAKE_CURRENT_SOURCE_DIR}/../catalog")
add_dependencies(tst_survival_engine taos-survival-cli)
taos_survival_rpath(tst_survival_engine)
add_test(NAME apps_tst_survival_engine COMMAND ${CMAKE_COMMAND} -E env QT_QPA_PLATFORM=offscreen
         TAOS_SURVIVAL_ALLOW_FILE_URLS=1 $<TARGET_FILE:tst_survival_engine>)
set_tests_properties(apps_tst_survival_engine PROPERTIES TIMEOUT 300)

add_executable(tst_survival_packs tst_survival_packs.cpp)
target_link_libraries(tst_survival_packs PRIVATE taos_survival_core Qt6::Test)
target_include_directories(tst_survival_packs PRIVATE ${CMAKE_CURRENT_SOURCE_DIR})
target_compile_definitions(tst_survival_packs PRIVATE SURVIVAL_CATALOG_DIR="${CMAKE_CURRENT_SOURCE_DIR}/../catalog" SURVIVAL_TEST_DATA="${CMAKE_CURRENT_SOURCE_DIR}/data")
taos_survival_rpath(tst_survival_packs)
add_test(NAME apps_tst_survival_packs COMMAND ${CMAKE_COMMAND} -E env QT_QPA_PLATFORM=offscreen
         TAOS_SURVIVAL_ALLOW_FILE_URLS=1 $<TARGET_FILE:tst_survival_packs>)
set_tests_properties(apps_tst_survival_packs PROPERTIES TIMEOUT 300)

# The command line program with a socket the test chooses. Never installed: the shipped one takes no socket from its caller.
add_executable(taos-survival-cli-for-tests ../cli/survival_cli.cpp ownersocketpath_for_tests.cpp)
target_link_libraries(taos-survival-cli-for-tests PRIVATE taos_survival_core)
taos_survival_rpath(taos-survival-cli-for-tests)
taos_survival_catalog(taos-survival-cli-for-tests)
add_test(NAME apps_survival_cli_has_no_test_socket
         COMMAND sh ${CMAKE_SOURCE_DIR}/../shell/appgroups/tests/check-no-owner-env.sh $<TARGET_FILE:taos-survival-cli>
                 TAOS_SURVIVAL_OWNER_SOCKET_FOR_TESTS TAOS_SURVIVAL_DIR)

add_executable(tst_survival_gear tst_survival_gear.cpp)
target_link_libraries(tst_survival_gear PRIVATE taos_survival_core Qt6::Test)
target_compile_definitions(tst_survival_gear PRIVATE SURVIVAL_CLI="$<TARGET_FILE:taos-survival-cli>" SURVIVAL_CLI_FOR_TESTS="$<TARGET_FILE:taos-survival-cli-for-tests>" SURVIVAL_CATALOG_DIR="${CMAKE_CURRENT_SOURCE_DIR}/../catalog" SURVIVAL_TEST_DATA="${CMAKE_CURRENT_SOURCE_DIR}/data")
add_dependencies(tst_survival_gear taos-survival-cli taos-survival-cli-for-tests)
taos_survival_rpath(tst_survival_gear)
add_test(NAME apps_tst_survival_gear COMMAND ${CMAKE_COMMAND} -E env QT_QPA_PLATFORM=offscreen $<TARGET_FILE:tst_survival_gear>)
set_tests_properties(apps_tst_survival_gear PROPERTIES TIMEOUT 120)

if(PYTHON3)
  add_executable(tst_survival_ui tst_survival_ui.cpp fakemesh.h)
  target_link_libraries(tst_survival_ui PRIVATE taosqt Qt6::Test Qt6::Quick Qt6::QuickControls2 Qt6::Qml taos_survival_faces)
  target_include_directories(tst_survival_ui PRIVATE ${CMAKE_CURRENT_SOURCE_DIR} ${CMAKE_SOURCE_DIR}/tests)
  target_compile_definitions(tst_survival_ui PRIVATE SURVIVAL_TEST_DATA="${CMAKE_CURRENT_SOURCE_DIR}/data" MESH_FIXTURES_DIR="${CMAKE_CURRENT_SOURCE_DIR}/fixtures" FAKE_APPS_PY="${CMAKE_SOURCE_DIR}/tests/fake_apps_controller.py")
  taos_apps_use_common(tst_survival_ui)
  set(_files)
  foreach(f ${TAOS_SURVIVAL_QML})
    list(APPEND _files ${CMAKE_CURRENT_SOURCE_DIR}/../qml/${f})
  endforeach()
  qt_add_resources(tst_survival_ui "tst_survival_ui_qml" PREFIX "/my.taos.survival" BASE ${CMAKE_CURRENT_SOURCE_DIR}/../qml FILES ${_files})
  taos_survival_catalog(tst_survival_ui)
  taos_survival_rpath(tst_survival_ui)
  # a private runtime dir and home: the owner's session, themes and data are never touched
  add_test(NAME apps_tst_survival_ui COMMAND ${CMAKE_COMMAND} -E env XDG_RUNTIME_DIR=${CMAKE_CURRENT_BINARY_DIR}/rt_ui
           HOME=${CMAKE_CURRENT_BINARY_DIR}/home_ui XDG_DATA_HOME=${CMAKE_CURRENT_BINARY_DIR}/home_ui/data
           XDG_CONFIG_HOME=${CMAKE_CURRENT_BINARY_DIR}/home_ui/config TMPDIR=${CMAKE_CURRENT_BINARY_DIR}
           TAOS_APPEARANCE_MIRROR_DIR=${CMAKE_CURRENT_BINARY_DIR}/home_ui/mirror
           TAOS_SYSTEM_APPEARANCE=${CMAKE_CURRENT_BINARY_DIR}/home_ui/etc-appearance.json
           TAOS_SYSTEM_THEME_DIR=${CMAKE_CURRENT_BINARY_DIR}/home_ui/system-themes
           TAOS_SURVIVAL_NO_SYSTEMCTL=1 TAOS_SURVIVAL_NO_OWNER_SOCKET=1 TAOS_SURVIVAL_ALLOW_FILE_URLS=1 QT_QPA_PLATFORM=offscreen QT_QUICK_BACKEND=software $<TARGET_FILE:tst_survival_ui>)
  set_tests_properties(apps_tst_survival_ui PROPERTIES TIMEOUT 300)
endif()

# taOStak: the mesh and firmware engines' faces, against stand-in engines that answer with the real engines' captured JSON.
add_executable(tst_survival_mesh tst_survival_mesh.cpp fakemesh.h)
target_link_libraries(tst_survival_mesh PRIVATE taos_survival_faces Qt6::Test)
target_include_directories(tst_survival_mesh PRIVATE ${CMAKE_CURRENT_SOURCE_DIR})
# the real taos-firmware binary, when one is built: the test of the app's nonce flow against the real engine runs only with it
set(TAOS_FIRMWARE_BIN "" CACHE FILEPATH "release taos-firmware binary for tst_survival_mesh")
target_compile_definitions(tst_survival_mesh PRIVATE MESH_FIXTURES_DIR="${CMAKE_CURRENT_SOURCE_DIR}/fixtures" TAOS_FIRMWARE_BIN="${TAOS_FIRMWARE_BIN}")
taos_survival_rpath(tst_survival_mesh)
add_test(NAME apps_tst_survival_mesh COMMAND ${CMAKE_COMMAND} -E env QT_QPA_PLATFORM=offscreen TAOS_SURVIVAL_NO_SYSTEMCTL=1 TAOS_SURVIVAL_NO_OWNER_SOCKET=1
         XDG_RUNTIME_DIR=${CMAKE_CURRENT_BINARY_DIR}/rt_mesh HOME=${CMAKE_CURRENT_BINARY_DIR}/home_mesh TMPDIR=${CMAKE_CURRENT_BINARY_DIR}
         $<TARGET_FILE:tst_survival_mesh>)
set_tests_properties(apps_tst_survival_mesh PROPERTIES TIMEOUT 300)

# Moving a board between networks: the sequence and its order, against the same stand-in engines.
add_executable(tst_survival_switch tst_survival_switch.cpp fakemesh.h)
target_link_libraries(tst_survival_switch PRIVATE taos_survival_faces Qt6::Test)
target_include_directories(tst_survival_switch PRIVATE ${CMAKE_CURRENT_SOURCE_DIR})
target_compile_definitions(tst_survival_switch PRIVATE MESH_FIXTURES_DIR="${CMAKE_CURRENT_SOURCE_DIR}/fixtures")
taos_survival_rpath(tst_survival_switch)
add_test(NAME apps_tst_survival_switch COMMAND ${CMAKE_COMMAND} -E env QT_QPA_PLATFORM=offscreen TAOS_SURVIVAL_NO_SYSTEMCTL=1 TAOS_SURVIVAL_NO_OWNER_SOCKET=1
         XDG_RUNTIME_DIR=${CMAKE_CURRENT_BINARY_DIR}/rt_switch HOME=${CMAKE_CURRENT_BINARY_DIR}/home_switch TMPDIR=${CMAKE_CURRENT_BINARY_DIR}
         $<TARGET_FILE:tst_survival_switch>)
set_tests_properties(apps_tst_survival_switch PROPERTIES TIMEOUT 300)

# Stand-in engines for pictures (shots.sh) and for running the app without radios. Never installed.
add_executable(fake-survival-engines fake_engines_main.cpp fakemesh.h)
target_link_libraries(fake-survival-engines PRIVATE Qt6::Test Qt6::Network Qt6::Core)
target_include_directories(fake-survival-engines PRIVATE ${CMAKE_CURRENT_SOURCE_DIR})
target_compile_definitions(fake-survival-engines PRIVATE MESH_FIXTURES_DIR="${CMAKE_CURRENT_SOURCE_DIR}/fixtures")

# Writes the test ZIM and PMTiles into a folder, for pictures. Never installed.
add_executable(make-survival-fixture-packs make_fixture_packs.cpp fixtures.h)
target_link_libraries(make-survival-fixture-packs PRIVATE taos_survival_core)
target_include_directories(make-survival-fixture-packs PRIVATE ${CMAKE_CURRENT_SOURCE_DIR})
taos_survival_rpath(make-survival-fixture-packs)
