# SPDX-License-Identifier: AGPL-3.0-or-later
# taosscene: runs shared/scene in QJSEngine and draws it with QRhi (OpenGL only).
set(SHARED ${CMAKE_CURRENT_SOURCE_DIR}/../../../shared/scene)

add_library(taosscene STATIC
    scenecore.cpp scenecore.h
    scenerenderer.cpp scenerenderer.h
    sceneitem.cpp sceneitem.h
    scenedriver.cpp scenedriver.h
    frameclock.cpp frameclock.h
    loadguard.cpp loadguard.h
    motion.cpp motion.h
    sprites.cpp sprites.h)
target_include_directories(taosscene PUBLIC ${CMAKE_CURRENT_SOURCE_DIR})
target_link_libraries(taosscene PUBLIC Qt6::Core Qt6::Gui Qt6::GuiPrivate Qt6::Qml Qt6::Quick)

# The scene files go into the program as they are.
set(scripts core/scene.mjs core/pieces.mjs core/layout.mjs core/route.mjs core/num.mjs core/flow.mjs
            scenes/neurons/draw.mjs scenes/neurons/web.mjs scenes/neurons/paint.mjs scenes/neurons/scatter.mjs
            scenes/neurons/cards.mjs scenes/neurons/hud.mjs
            scenes/neurons/routes.mjs scenes/neurons/beams.mjs)
foreach(f ${scripts})
    set_source_files_properties(${SHARED}/${f} PROPERTIES QT_RESOURCE_ALIAS ${f})
    list(APPEND script_paths ${SHARED}/${f})
endforeach()
qt_add_resources(taosscene "taosscene_scripts" PREFIX /taosscene BASE ${SHARED} FILES ${script_paths})

# Shaders: build.mjs writes the Qt text, qsb compiles it. Nothing generated is committed.
find_program(NODE_EXECUTABLE node REQUIRED)
set(frag glow dust shape line sprite beams beamsout)
set(vert quad full segment sprite)
set(gen ${CMAKE_CURRENT_BINARY_DIR}/glsl)
set(sources ${SHARED}/glsl/build.mjs)
set(outputs)
set(copies)
foreach(n ${frag})
    list(APPEND sources ${SHARED}/glsl/${n}.glsl)
    list(APPEND outputs ${gen}/${n}.frag)
    list(APPEND copies COMMAND ${CMAKE_COMMAND} -E copy ${gen}/qt/${n}.glsl ${gen}/${n}.frag)
endforeach()
foreach(n ${vert})
    list(APPEND sources ${SHARED}/glsl/${n}.vert.glsl)
    list(APPEND outputs ${gen}/${n}.vert)
    list(APPEND copies COMMAND ${CMAKE_COMMAND} -E copy ${gen}/qt/${n}.vert.glsl ${gen}/${n}.vert)
endforeach()
add_custom_command(OUTPUT ${outputs}
    COMMAND ${NODE_EXECUTABLE} ${SHARED}/glsl/build.mjs ${gen}
    ${copies}
    DEPENDS ${sources} VERBATIM)
qt_add_shaders(taosscene "taosscene_shaders" PREFIX /taosscene/shaders BASE ${gen} GLSL "300es,330" FILES ${outputs})
