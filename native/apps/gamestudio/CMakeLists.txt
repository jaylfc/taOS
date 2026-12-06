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

# ---- the app ---------------------------------------------------------------------------------------------------
find_package(Qt6 6.8 REQUIRED COMPONENTS Qml Quick QuickControls2)
set(TAOS_GAME_QML Main.qml Page.qml HomePage.qml CreatePage.qml ShapePage.qml AssetsPage.qml AssetPanel.qml RoomSoon.qml
                  ImportDialog.qml)
# The faces: the studio object over the engine and the project conversation, which rides on the Messages engine.
add_library(taos_game_faces STATIC src/gamestudio.cpp src/gamestudio.h src/studiochat.cpp src/studiochat.h)
target_include_directories(taos_game_faces PUBLIC src)
target_link_libraries(taos_game_faces PUBLIC taos_game_core taos_messages_engine taosqt Qt6::Quick Qt6::Qml)
function(taos_game_qml target)
  set(_abs)
  foreach(f ${TAOS_GAME_QML})
    list(APPEND _abs ${TAOS_GAME_DIR_SRC}/qml/${f})
  endforeach()
  qt_add_resources(${target} "${target}_game_qml" PREFIX "/my.taos.gamestudio" BASE ${TAOS_GAME_DIR_SRC}/qml FILES ${_abs})
endfunction()
taos_add_native_app(
  APP_ID my.taos.gamestudio
  DISPLAY_NAME "Game Studio"
  COMMENT "Make games with an agent beside you"
  CATEGORIES Development Game
  SOURCES src/main.cpp
  LIBS taos_game_faces Qt6::Quick Qt6::QuickControls2)
taos_game_qml(taos-gamestudio)
taos_game_catalog(taos-gamestudio)
taos_apps_use_common(taos-gamestudio)

add_subdirectory(tests)
