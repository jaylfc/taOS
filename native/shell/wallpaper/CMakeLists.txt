# SPDX-License-Identifier: AGPL-3.0-or-later
# Shader Wallpaper Engine: shared renderer for live wallpapers and screensavers

find_package(Qt6 6.8 REQUIRED COMPONENTS Core Gui Qml Quick ShaderTools)

add_library(taos_wallpaper_core STATIC
    shaderwallpaper.cpp shaderwallpaper.h
    shaderwallpaperrenderer.cpp shaderwallpaperrenderer.h
    shaderwallpapermanager.cpp shaderwallpapermanager.h
)
target_include_directories(taos_wallpaper_core PUBLIC ${CMAKE_CURRENT_SOURCE_DIR})
target_link_libraries(taos_wallpaper_core PUBLIC Qt6::Core Qt6::Gui Qt6::Qml Qt6::Quick Qt6::ShaderTools taos_common)
target_compile_definitions(taos_wallpaper_core PUBLIC TAOS_WALLPAPER_VERSION="${PROJECT_VERSION}")

# QML module for ShaderWallpaperItem
qt_add_qml_module(taos_wallpaper_qml
    URI Taos.Wallpaper
    VERSION 1.0
    QML_FILES qml/ShaderWallpaperItem.qml
    PLUGIN_TARGET taos_wallpaper_qmlplugin
    SOURCES qmlplugin.cpp
)
target_link_libraries(taos_wallpaper_qmlplugin PRIVATE taos_wallpaper_core Qt6::Core Qt6::Qml Qt6::Quick)

function(taos_wallpaper_test name)
    qt_add_executable(${name} tests/${name}.cpp)
    target_link_libraries(${name} PRIVATE taos_wallpaper_core Qt6::Test)
    target_compile_definitions(${name} PRIVATE TAOS_WALLPAPER_TEST=1)
    add_test(NAME ${name} COMMAND ${name})
    set_tests_properties(${name} PROPERTIES
        ENVIRONMENT "QT_QPA_PLATFORM=offscreen;LC_ALL=C"
        TIMEOUT 120)
endfunction()

add_subdirectory(tests)

# Install QML module
install(TARGETS taos_wallpaper_qmlplugin
    LIBRARY DESTINATION ${QML_INSTALL_DIR}/Taos/Wallpaper
)
install(FILES qml/ShaderWallpaperItem.qml
    DESTINATION ${QML_INSTALL_DIR}/Taos/Wallpaper
)
install(FILES qmldir
    DESTINATION ${QML_INSTALL_DIR}/Taos/Wallpaper
)
