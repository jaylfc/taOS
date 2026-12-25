# SPDX-License-Identifier: AGPL-3.0-or-later
# taos-saver-host: the screensaver program. Started and ended by taos-power only.
find_package(LayerShellQt REQUIRED)
find_package(PkgConfig REQUIRED)
pkg_check_modules(WaylandClient REQUIRED IMPORTED_TARGET wayland-client)
find_package(OpenGL REQUIRED COMPONENTS EGL)
find_program(WAYLAND_SCANNER wayland-scanner REQUIRED)

set(xml ${CMAKE_CURRENT_SOURCE_DIR}/protocols/kde-lockscreen-overlay-v1.xml)
set(header ${CMAKE_CURRENT_BINARY_DIR}/kde-lockscreen-overlay-client.h)
set(code ${CMAKE_CURRENT_BINARY_DIR}/kde-lockscreen-overlay.c)
add_custom_command(OUTPUT ${header} ${code}
    COMMAND ${WAYLAND_SCANNER} client-header ${xml} ${header}
    COMMAND ${WAYLAND_SCANNER} private-code ${xml} ${code}
    DEPENDS ${xml} VERBATIM)
enable_language(C)

add_executable(taos-saver-host
    main.cpp host.cpp host.h saverwindow.cpp saverwindow.h
    lockpermit.cpp lockpermit.h chipcheck.cpp chipcheck.h ${header} ${code})
qt_add_resources(taos-saver-host "saver_qml" PREFIX /saver FILES CloseButton.qml)
target_include_directories(taos-saver-host PRIVATE ${CMAKE_CURRENT_BINARY_DIR})
target_link_libraries(taos-saver-host PRIVATE taosscene Qt6::Quick Qt6::Qml Qt6::GuiPrivate
    LayerShellQt::Interface PkgConfig::WaylandClient OpenGL::EGL)
if(TAOS_SAVER_TEST_OPTIONS)
    target_compile_definitions(taos-saver-host PRIVATE TAOS_SAVER_TEST_OPTIONS)
endif()
install(TARGETS taos-saver-host DESTINATION bin)
