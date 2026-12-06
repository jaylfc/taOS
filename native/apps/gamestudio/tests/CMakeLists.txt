# SPDX-License-Identifier: AGPL-3.0-or-later
# Tests of Game Studio. The engine tests run with no display, each against a private folder; the outside tools
# (the engine binary, Blender, the Blender bridge) are stand-in scripts, never the person's own programs.
find_package(Qt6 6.8 REQUIRED COMPONENTS Test)

function(taos_game_engine_test name)
  add_executable(${name} ${name}.cpp)
  target_link_libraries(${name} PRIVATE taos_game_core Qt6::Test)
  target_compile_definitions(${name} PRIVATE GAME_CLI="$<TARGET_FILE:taos-game>"
    FAKE_GODOT="${CMAKE_CURRENT_SOURCE_DIR}/fake_godot.sh" FAKE_BLENDER="${CMAKE_CURRENT_SOURCE_DIR}/fake_blender.sh"
    FAKE_BLENDER_MCP="${CMAKE_CURRENT_SOURCE_DIR}/fake_blender_mcp.sh")
  add_dependencies(${name} taos-game)
  taos_game_catalog(${name})
  add_test(NAME apps_${name} COMMAND ${CMAKE_COMMAND} -E env QT_QPA_PLATFORM=offscreen
           HOME=${CMAKE_CURRENT_BINARY_DIR}/home_${name} XDG_DATA_HOME=${CMAKE_CURRENT_BINARY_DIR}/home_${name}/data
           XDG_RUNTIME_DIR=${CMAKE_CURRENT_BINARY_DIR}/rt_${name} TMPDIR=${CMAKE_CURRENT_BINARY_DIR}
           TAOS_GAME_DIR=${CMAKE_CURRENT_BINARY_DIR}/home_${name}/game $<TARGET_FILE:${name}>)
  set_tests_properties(apps_${name} PROPERTIES TIMEOUT 180)
endfunction()

taos_game_engine_test(tst_game_engine)
taos_game_engine_test(tst_game_preview)
taos_game_engine_test(tst_game_creator)

# The faces: the project conversation against the stand-in controller, and the real window loaded offscreen at the
# three window classes. A private home, runtime dir and data folder: nobody's own session or projects are touched.
find_package(Qt6 6.8 REQUIRED COMPONENTS Quick QuickControls2)
find_program(PYTHON3 python3)
if(PYTHON3)
  add_executable(tst_game_ui tst_game_ui.cpp)
  target_link_libraries(tst_game_ui PRIVATE taos_game_faces taosqt Qt6::Test Qt6::Quick Qt6::QuickControls2 Qt6::Qml)
  target_include_directories(tst_game_ui PRIVATE ${CMAKE_SOURCE_DIR}/tests)
  target_compile_definitions(tst_game_ui PRIVATE FAKE_APPS_PY="${CMAKE_CURRENT_SOURCE_DIR}/fake_game_controller.py"
    FAKE_GODOT="${CMAKE_CURRENT_SOURCE_DIR}/fake_godot.sh" FAKE_BLENDER="${CMAKE_CURRENT_SOURCE_DIR}/fake_blender.sh"
    FAKE_BLENDER_MCP="${CMAKE_CURRENT_SOURCE_DIR}/fake_blender_mcp.sh")
  taos_apps_use_common(tst_game_ui)
  taos_game_qml(tst_game_ui)
  taos_game_catalog(tst_game_ui)
  add_test(NAME apps_tst_game_ui COMMAND ${CMAKE_COMMAND} -E env XDG_RUNTIME_DIR=${CMAKE_CURRENT_BINARY_DIR}/rt_ui
           HOME=${CMAKE_CURRENT_BINARY_DIR}/home_ui XDG_DATA_HOME=${CMAKE_CURRENT_BINARY_DIR}/home_ui/data
           XDG_CONFIG_HOME=${CMAKE_CURRENT_BINARY_DIR}/home_ui/config XDG_CACHE_HOME=${CMAKE_CURRENT_BINARY_DIR}/home_ui/cache
           TMPDIR=${CMAKE_CURRENT_BINARY_DIR} TAOS_APPEARANCE_MIRROR_DIR=${CMAKE_CURRENT_BINARY_DIR}/home_ui/mirror
           TAOS_SYSTEM_APPEARANCE=${CMAKE_CURRENT_BINARY_DIR}/home_ui/etc-appearance.json
           TAOS_SYSTEM_THEME_DIR=${CMAKE_CURRENT_BINARY_DIR}/home_ui/system-themes
           QT_QPA_PLATFORM=offscreen QT_QUICK_BACKEND=software $<TARGET_FILE:tst_game_ui>)
  set_tests_properties(apps_tst_game_ui PROPERTIES TIMEOUT 600)
endif()
