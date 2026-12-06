# SPDX-License-Identifier: AGPL-3.0-or-later
# Game Studio: projects, templates, assets with provenance, proposals, a preview and the agent beside them.
# The engine (no Qt Quick) is shared by the window, the taos-game command line and the tests.
find_package(Qt6 6.8 REQUIRED COMPONENTS Core Gui Test)

set(TAOS_GAME_DIR_SRC ${CMAKE_CURRENT_SOURCE_DIR})
set(_engine engine/gamepaths.cpp engine/level.cpp engine/projects.cpp engine/assets.cpp engine/proposals.cpp
            engine/preview.cpp engine/creator.cpp)
add_library(taos_game_core STATIC ${_engine}
  engine/gamepaths.h engine/level.h engine/projects.h engine/assets.h engine/proposals.h engine/preview.h engine/creator.h)
target_include_directories(taos_game_core PUBLIC engine)
target_link_libraries(taos_game_core PUBLIC Qt6::Core Qt6::Gui)
set_target_properties(taos_game_core PROPERTIES POSITION_INDEPENDENT_CODE ON)

# The template catalogue and the Blender script travel inside every binary that links the engine.
function(taos_game_catalog target)
  qt_add_resources(${target} "${target}_game_catalog" PREFIX "/taos-game" BASE ${TAOS_GAME_DIR_SRC}
                   FILES ${TAOS_GAME_DIR_SRC}/catalog/templates.json ${TAOS_GAME_DIR_SRC}/tools/make_asset.py)
endfunction()

add_executable(taos-game cli/taos_game_cli.cpp)
target_link_libraries(taos-game PRIVATE taos_game_core)
taos_game_catalog(taos-game)
install(TARGETS taos-game RUNTIME DESTINATION bin)

add_subdirectory(tests)
