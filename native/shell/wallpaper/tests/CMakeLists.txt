# SPDX-License-Identifier: AGPL-3.0-or-later
function(taos_wallpaper_test name)
    qt_add_executable(${name} ${name}.cpp)
    target_link_libraries(${name} PRIVATE taos_wallpaper_core Qt6::Test)
    target_compile_definitions(${name} PRIVATE TAOS_WALLPAPER_TEST=1)
    add_test(NAME ${name} COMMAND ${name})
    set_tests_properties(${name} PROPERTIES
        ENVIRONMENT "QT_QPA_PLATFORM=offscreen;LC_ALL=C"
        TIMEOUT 120)
endfunction()

taos_wallpaper_test(test_shaderwallpaper)
taos_wallpaper_test(test_shaderwallpaperrenderer)
taos_wallpaper_test(test_shaderwallpapermanager)
