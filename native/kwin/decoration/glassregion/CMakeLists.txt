# SPDX-License-Identifier: AGPL-3.0-or-later
cmake_minimum_required(VERSION 3.21)
project(taos-kwin-glassregion VERSION 0.1.0 LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_AUTOMOC ON)

find_package(Qt6 6.5 REQUIRED COMPONENTS Core Gui Qml)
find_package(Qt6 6.5 QUIET COMPONENTS Test)
if(COMMAND qt_policy)
    qt_policy(SET QTP0001 NEW)
endif()

set(TAOS_COMMON_DIR "${CMAKE_CURRENT_SOURCE_DIR}/../../../shell/common")
file(GLOB TAOS_THEME_FILES CONFIGURE_DEPENDS ${TAOS_COMMON_DIR}/resources/themes/*/theme.json)

add_library(taos_themeparse STATIC
    ${TAOS_COMMON_DIR}/themedef.cpp
    ${TAOS_COMMON_DIR}/themedef.h
    ${TAOS_COMMON_DIR}/appearance.cpp
    ${TAOS_COMMON_DIR}/appearance.h
    ${TAOS_COMMON_DIR}/themecatalog.cpp
    ${TAOS_COMMON_DIR}/themecatalog.h
    ${TAOS_COMMON_DIR}/contrast.cpp
    ${TAOS_COMMON_DIR}/contrast.h
)
target_include_directories(taos_themeparse PUBLIC ${TAOS_COMMON_DIR})
target_link_libraries(taos_themeparse PUBLIC Qt6::Core Qt6::Gui)
set_target_properties(taos_themeparse PROPERTIES POSITION_INDEPENDENT_CODE ON)
qt_add_resources(taos_themeparse taos_themes PREFIX /taos BASE ${TAOS_COMMON_DIR}/resources
    FILES ${TAOS_THEME_FILES})

qt_add_qml_module(taosglassregion
    URI org.taos.kwin.glassregion
    VERSION 1.0
    OUTPUT_DIRECTORY ${CMAKE_CURRENT_BINARY_DIR}/org/taos/kwin/glassregion
    SOURCES
        glassregion.h
        glassregion.cpp
        iconcheck.h
        iconcheck.cpp
        accentsource.h
        accentsource.cpp
)
target_link_libraries(taosglassregion PRIVATE Qt6::Core Qt6::Gui Qt6::Qml taos_themeparse)
set_target_properties(taosglassregion taosglassregionplugin PROPERTIES
    INSTALL_RPATH "$ORIGIN"
)

# Record the Qt major.minor ABI this plugin was compiled against so taos-kwin-session
# only exposes it to KWin when the system Qt minor matches (preventing ABI crashes).
file(WRITE "${CMAKE_CURRENT_BINARY_DIR}/org/taos/kwin/glassregion/qt-abi"
    "${Qt6Core_VERSION_MAJOR}.${Qt6Core_VERSION_MINOR}\n")

install(TARGETS taosglassregion taosglassregionplugin
    LIBRARY DESTINATION org/taos/kwin/glassregion
    ARCHIVE DESTINATION org/taos/kwin/glassregion
)
install(FILES
    ${CMAKE_CURRENT_BINARY_DIR}/org/taos/kwin/glassregion/qmldir
    ${CMAKE_CURRENT_BINARY_DIR}/org/taos/kwin/glassregion/qt-abi
    DESTINATION org/taos/kwin/glassregion
)

if(Qt6Test_FOUND)
    enable_testing()
    qt_add_executable(test_glassregion test_glassregion.cpp glassregion.cpp glassregion.h iconcheck.cpp iconcheck.h
        accentsource.cpp accentsource.h)
    target_link_libraries(test_glassregion PRIVATE Qt6::Core Qt6::Gui Qt6::Qml Qt6::Test taos_themeparse)
    target_compile_definitions(test_glassregion PRIVATE
        TAOS_DECO_UI_DIR="${CMAKE_CURRENT_SOURCE_DIR}/../taos/contents/ui"
    )
    add_test(NAME test_glassregion COMMAND test_glassregion)
    set_tests_properties(test_glassregion PROPERTIES ENVIRONMENT "QT_QPA_PLATFORM=offscreen;LC_ALL=C;XDG_CACHE_HOME=${CMAKE_CURRENT_BINARY_DIR}/xdg-cache")
endif()
