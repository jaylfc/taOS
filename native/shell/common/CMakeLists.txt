# SPDX-License-Identifier: AGPL-3.0-or-later
# Code shared by the shell components: the theme system (tokens, validation, catalog,
# appearance.json, live reload), the glass numbers, compositor blur/contrast and the taos-theme tool.
find_package(PkgConfig QUIET)
if(PkgConfig_FOUND)
    pkg_check_modules(TAOS_WL_CLIENT QUIET IMPORTED_TARGET wayland-client)
endif()
find_program(TAOS_WL_SCANNER wayland-scanner)

set(TAOS_GLASS_PROTO_LIBS "")
find_package(Qt6 QUIET COMPONENTS GuiPrivate)
if(TAOS_WL_CLIENT_FOUND AND TAOS_WL_SCANNER AND TARGET Qt6::GuiPrivate)
    enable_language(C)
    set(TAOS_GLASS_PROTO_DIR ${CMAKE_CURRENT_SOURCE_DIR}/../protocols)
    set(TAOS_GLASS_GEN_DIR ${CMAKE_CURRENT_BINARY_DIR}/protocols)
    file(MAKE_DIRECTORY ${TAOS_GLASS_GEN_DIR})
    set(TAOS_GLASS_PROTO_SRCS "")
    foreach(p blur contrast)
        add_custom_command(
            OUTPUT ${TAOS_GLASS_GEN_DIR}/${p}-client-protocol.h ${TAOS_GLASS_GEN_DIR}/${p}-protocol.c
            COMMAND ${TAOS_WL_SCANNER} client-header ${TAOS_GLASS_PROTO_DIR}/${p}.xml ${TAOS_GLASS_GEN_DIR}/${p}-client-protocol.h
            COMMAND ${TAOS_WL_SCANNER} private-code ${TAOS_GLASS_PROTO_DIR}/${p}.xml ${TAOS_GLASS_GEN_DIR}/${p}-protocol.c
            DEPENDS ${TAOS_GLASS_PROTO_DIR}/${p}.xml
            VERBATIM)
        list(APPEND TAOS_GLASS_PROTO_SRCS ${TAOS_GLASS_GEN_DIR}/${p}-protocol.c)
    endforeach()
    add_library(taos_glass_proto STATIC ${TAOS_GLASS_PROTO_SRCS})
    set_source_files_properties(${TAOS_GLASS_PROTO_SRCS} PROPERTIES LANGUAGE C)
    target_include_directories(taos_glass_proto PUBLIC ${TAOS_GLASS_GEN_DIR})
    target_link_libraries(taos_glass_proto PUBLIC PkgConfig::TAOS_WL_CLIENT)
    set_target_properties(taos_glass_proto PROPERTIES POSITION_INDEPENDENT_CODE ON)
    set(TAOS_GLASS_PROTO_LIBS taos_glass_proto Qt6::GuiPrivate)
endif()

add_library(taos_common STATIC
    theme.cpp theme.h glass.cpp glass.h glassregion.cpp glassregion.h contrast.cpp contrast.h
    dockpresence.cpp dockpresence.h
    themedef.cpp themedef.h themecatalog.cpp themecatalog.h
    appearance.cpp appearance.h thememanager.cpp thememanager.h thememanager_lock.cpp
    wallpaperindex.cpp wallpaperindex.h
    desktopview.cpp desktopview.h
    lockwatch.cpp lockwatch.h
    barprefs.cpp barprefs.h
    cli/themecli.cpp cli/themecli.h cli/lockpicturecli.cpp cli/lockpicturecli.h)
target_include_directories(taos_common PUBLIC ${CMAKE_CURRENT_SOURCE_DIR} ${CMAKE_CURRENT_SOURCE_DIR}/cli)
target_link_libraries(taos_common PUBLIC Qt6::Core Qt6::Gui Qt6::DBus ${TAOS_GLASS_PROTO_LIBS})
if(TAOS_GLASS_PROTO_LIBS)
    target_compile_definitions(taos_common PRIVATE TAOS_HAS_WAYLAND_GLASS=1)
endif()

# The one way a shell component starts an application: clean environment, own systemd scope. Qt Core only.
add_library(taos_applaunch STATIC applaunch.cpp applaunch.h decisionstarget.cpp decisionstarget.h)
target_include_directories(taos_applaunch PUBLIC ${CMAKE_CURRENT_SOURCE_DIR})
target_link_libraries(taos_applaunch PUBLIC Qt6::Core)
set_target_properties(taos_applaunch PROPERTIES POSITION_INDEPENDENT_CODE ON)
target_link_libraries(taos_common PUBLIC taos_applaunch)

# Icons of apps installed while the shell runs: every part that draws app icons uses this one watcher.
add_library(taos_iconwatch STATIC iconwatch.cpp iconwatch.h)
target_include_directories(taos_iconwatch PUBLIC ${CMAKE_CURRENT_SOURCE_DIR})
target_link_libraries(taos_iconwatch PUBLIC Qt6::Core Qt6::Gui)
set_target_properties(taos_iconwatch PROPERTIES POSITION_INDEPENDENT_CODE ON)

# Processor, memory and disk readings of this machine: the dock and the overview desktop share this one reader.
add_library(taos_localstats STATIC stats/localstats.cpp stats/localstats.h)
target_include_directories(taos_localstats PUBLIC ${CMAKE_CURRENT_SOURCE_DIR}/stats)
target_link_libraries(taos_localstats PUBLIC Qt6::Core)
set_target_properties(taos_localstats PROPERTIES POSITION_INDEPENDENT_CODE ON)

# The shipped themes travel inside every binary (":/taos/themes"), so nothing needs installing to run.
file(GLOB TAOS_THEME_FILES CONFIGURE_DEPENDS ${CMAKE_CURRENT_SOURCE_DIR}/resources/themes/*/theme.json)
qt_add_resources(taos_common taos_themes PREFIX /taos BASE ${CMAKE_CURRENT_SOURCE_DIR}/resources
    FILES ${TAOS_THEME_FILES})

add_executable(taos-theme cli/main.cpp)
target_link_libraries(taos-theme PRIVATE taos_common)
install(TARGETS taos-theme RUNTIME DESTINATION bin)
install(DIRECTORY resources/themes/ DESTINATION share/taos/themes FILES_MATCHING PATTERN "theme.json")

enable_testing()
function(taos_common_test name)
    qt_add_executable(${name} tests/${name}.cpp)
    target_link_libraries(${name} PRIVATE taos_common Qt6::Test Qt6::Quick Qt6::Qml)
    target_compile_definitions(${name} PRIVATE TAOS_COMMON_DIR="${CMAKE_CURRENT_SOURCE_DIR}" TAOS_THEME_BIN="$<TARGET_FILE:taos-theme>")
    add_test(NAME ${name} COMMAND ${name})
    set_tests_properties(${name} PROPERTIES ENVIRONMENT "QT_QPA_PLATFORM=offscreen;LC_ALL=C" TIMEOUT 120)
endfunction()
if(TARGET Qt6::Test AND TARGET Qt6::Quick AND TARGET Qt6::Qml)
    taos_common_test(test_themes)
    taos_common_test(test_appearance)
    taos_common_test(test_thememanager)
    taos_common_test(test_themecli)
    taos_common_test(test_lockpicture)
    taos_common_test(test_skinlayout)
    taos_common_test(test_applaunch)
    taos_common_test(test_desktopview)
    taos_common_test(test_glassregion)
    taos_common_test(test_dockpresence)
endif()

add_subdirectory(menu)
