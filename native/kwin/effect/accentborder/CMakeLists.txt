# SPDX-License-Identifier: AGPL-3.0-or-later
# taos_accent_border: a KWin effect. Needs Debian's kwin-dev; the result fits the KWin it was built with and no other.
cmake_minimum_required(VERSION 3.21)
project(taos-kwin-accentborder VERSION 0.1.0 LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 20)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_AUTOMOC ON)
list(APPEND CMAKE_AUTOMOC_MACRO_NAMES KWIN_EFFECT_FACTORY_SUPPORTED)

find_package(ECM REQUIRED NO_MODULE)
list(APPEND CMAKE_MODULE_PATH ${ECM_MODULE_PATH} ${ECM_FIND_MODULE_DIR}) # KWin asks for epoxy through it
find_package(Qt6 6.5 REQUIRED COMPONENTS Core Gui Widgets) # Widgets: only because KWin links it
find_package(KF6CoreAddons REQUIRED)
find_package(KWin REQUIRED)
find_package(PkgConfig REQUIRED)
pkg_check_modules(EPOXY REQUIRED IMPORTED_TARGET epoxy)

set(TAOS_COMMON_DIR "${CMAKE_CURRENT_SOURCE_DIR}/../../../shell/common")
set(TAOS_ACCENT_DIR "${CMAKE_CURRENT_SOURCE_DIR}/../../decoration/glassregion")
file(GLOB TAOS_THEME_FILES CONFIGURE_DEPENDS ${TAOS_COMMON_DIR}/resources/themes/*/theme.json)

# the colour comes from the same code as the line of the taOS window frame
add_library(taos_themeparse STATIC
    ${TAOS_COMMON_DIR}/themedef.cpp ${TAOS_COMMON_DIR}/themedef.h
    ${TAOS_COMMON_DIR}/appearance.cpp ${TAOS_COMMON_DIR}/appearance.h
    ${TAOS_COMMON_DIR}/themecatalog.cpp ${TAOS_COMMON_DIR}/themecatalog.h
    ${TAOS_COMMON_DIR}/contrast.cpp ${TAOS_COMMON_DIR}/contrast.h
)
target_include_directories(taos_themeparse PUBLIC ${TAOS_COMMON_DIR})
target_link_libraries(taos_themeparse PUBLIC Qt6::Core Qt6::Gui)
set_target_properties(taos_themeparse PROPERTIES POSITION_INDEPENDENT_CODE ON)
qt_add_resources(taos_themeparse taos_themes PREFIX /taos BASE ${TAOS_COMMON_DIR}/resources
    FILES ${TAOS_THEME_FILES})

set(BUILD_SHARED_LIBS ON) # otherwise KDE's function makes a static library, which KWin cannot load
kcoreaddons_add_plugin(taos_accent_border
    SOURCES accentborder.cpp accentborder.h ${TAOS_ACCENT_DIR}/accentsource.cpp ${TAOS_ACCENT_DIR}/accentsource.h
    INSTALL_NAMESPACE "kwin/effects/plugins"
)
set_target_properties(taos_accent_border PROPERTIES PREFIX "")
target_include_directories(taos_accent_border PRIVATE ${TAOS_ACCENT_DIR})
target_link_libraries(taos_accent_border PRIVATE Qt6::Core Qt6::Gui KF6::CoreAddons KWin::kwin PkgConfig::EPOXY taos_themeparse)
# one fixed place, whatever the distribution calls its plugin folder
install(TARGETS taos_accent_border LIBRARY DESTINATION kwin/effects/plugins COMPONENT taos)
