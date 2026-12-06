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
