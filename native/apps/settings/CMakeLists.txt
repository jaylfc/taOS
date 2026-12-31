# SPDX-License-Identifier: AGPL-3.0-or-later
cmake_minimum_required(VERSION 3.21)
project(taos-native-settings VERSION 0.1.0 LANGUAGES CXX)

# Standalone build of the Settings app on the foundation (native/qt) and the shell engines (native/shell).
#   cmake -S native/apps/settings -B build -G Ninja -DCMAKE_PREFIX_PATH=<qt> -DTAOS_CARGO_OFFLINE=ON
set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_AUTOMOC ON)

set(TAOS_QT_DIR ${CMAKE_CURRENT_SOURCE_DIR}/../../qt)
set(TAOS_SHELL_DIR ${CMAKE_CURRENT_SOURCE_DIR}/../../shell)
add_subdirectory(${TAOS_QT_DIR} foundation EXCLUDE_FROM_ALL)   # taosqt, taos_common, taos_window_core
set(TAOS_APP_TEMPLATE_DIR ${TAOS_QT_DIR}/app)
list(APPEND CMAKE_MODULE_PATH ${TAOS_QT_DIR}/cmake)
include(TaosNativeApp)

find_package(Qt6 6.8 REQUIRED COMPONENTS Core Gui Network DBus Qml Quick QuickControls2 QuickShapes Test)
find_package(PkgConfig REQUIRED)
pkg_check_modules(PULSE REQUIRED IMPORTED_TARGET libpulse)
enable_testing()

# The shell engines, compiled from their own sources, unmodified: the display engine and the bar's audio,
# NetworkManager and BlueZ models. (There is no standalone models library for them yet; see the PARITY notes.)
set(ENGINE_SOURCES
  ${TAOS_SHELL_DIR}/display/src/displaymodel.cpp ${TAOS_SHELL_DIR}/display/src/displayconfig.cpp
  ${TAOS_SHELL_DIR}/display/src/swayrunner.cpp ${TAOS_SHELL_DIR}/display/src/kscreenrunner.cpp ${TAOS_SHELL_DIR}/display/src/displaycontroller.cpp
  ${TAOS_SHELL_DIR}/display/src/outputwatcher.cpp ${TAOS_SHELL_DIR}/display/src/displaycontroller.h
  ${TAOS_SHELL_DIR}/display/src/outputwatcher.h ${TAOS_SHELL_DIR}/display/src/swayrunner.h ${TAOS_SHELL_DIR}/display/src/kscreenrunner.h
  ${TAOS_SHELL_DIR}/bar/src/dbusutil.cpp ${TAOS_SHELL_DIR}/bar/src/network.cpp ${TAOS_SHELL_DIR}/bar/src/network.h
  ${TAOS_SHELL_DIR}/bar/src/nmclient.cpp ${TAOS_SHELL_DIR}/bar/src/external.cpp ${TAOS_SHELL_DIR}/bar/src/bluezclient.cpp
  ${TAOS_SHELL_DIR}/bar/src/wifimodel.cpp ${TAOS_SHELL_DIR}/bar/src/btmodel.cpp
  ${TAOS_SHELL_DIR}/bar/src/audiostate.cpp ${TAOS_SHELL_DIR}/bar/src/audio.cpp ${TAOS_SHELL_DIR}/bar/src/pulsebackend.cpp ${TAOS_SHELL_DIR}/bar/src/pulsesamples.cpp
  ${TAOS_SHELL_DIR}/bar/src/audiobackend.h ${TAOS_SHELL_DIR}/bar/src/pulsebackend.h
  ${TAOS_SHELL_DIR}/toasts/src/toastsettings.cpp ${TAOS_SHELL_DIR}/toasts/src/toastsettings.h
  ${TAOS_SHELL_DIR}/bar/src/wavfile.cpp ${TAOS_SHELL_DIR}/bar/src/soundstore.cpp ${TAOS_SHELL_DIR}/bar/src/sounddecode.cpp
  ${TAOS_SHELL_DIR}/bar/src/soundengine.cpp)
include(${TAOS_SHELL_DIR}/plugins/core.cmake)   # the plugin registry and faces (shared with the Store's core)
add_library(settings_engines STATIC ${ENGINE_SOURCES})
# The sound engine is shared with the bar, which does not forbid implicit ASCII conversions; Settings does.
set_source_files_properties(
  ${TAOS_SHELL_DIR}/bar/src/wavfile.cpp ${TAOS_SHELL_DIR}/bar/src/soundstore.cpp ${TAOS_SHELL_DIR}/bar/src/sounddecode.cpp
  ${TAOS_SHELL_DIR}/bar/src/soundengine.cpp
  PROPERTIES COMPILE_OPTIONS "-UQT_NO_CAST_FROM_ASCII;-UQT_NO_CAST_TO_ASCII")
target_include_directories(settings_engines PUBLIC ${TAOS_SHELL_DIR}/display/src ${TAOS_SHELL_DIR}/bar/src ${TAOS_SHELL_DIR}/toasts/src)
target_link_libraries(settings_engines PUBLIC Qt6::Core Qt6::Gui Qt6::DBus Qt6::Network PkgConfig::PULSE taos_common taos_window_core taosplugins_core)
set_target_properties(settings_engines PROPERTIES POSITION_INDEPENDENT_CODE ON)

add_compile_definitions(QT_DISABLE_DEPRECATED_BEFORE=0x060800 QT_NO_CAST_FROM_ASCII
                        QT_NO_CAST_TO_ASCII QT_NO_URL_CAST_FROM_STRING)

# The shared parts of the look (Taos.Apps): linked into the app as objects and resources, so nothing new is installed.
add_subdirectory(${CMAKE_CURRENT_SOURCE_DIR}/../common apps-common)

# Settings > Apps shows the web apps engine and the Store's overview of installed apps.
add_subdirectory(${CMAKE_CURRENT_SOURCE_DIR}/../store/core store-core)
# owner.cpp (inside the Store core) calls ownerDir(). Settings links the real directory, after that core.
include(${CMAKE_CURRENT_SOURCE_DIR}/../../shell/appgroups/ownerdir.cmake)

add_library(settings_core STATIC
  src/catalog.cpp src/navigator.cpp src/instance.cpp src/filesettings.cpp src/framesettings.cpp src/powersettings.cpp src/displaypage.cpp
  src/aboutinfo.cpp src/shortcuts.cpp src/context.cpp src/gpuplacement.cpp src/gpugroupapp.cpp src/gpupage.cpp src/gpupagegroups.cpp src/updatepage.cpp
  src/updateplan.cpp src/updateplan_view.cpp src/saversettings.cpp src/defaultapps.cpp
  ${TAOS_SHELL_DIR}/dock/src/desktopentry.cpp ${TAOS_SHELL_DIR}/dock/src/mimeapps.cpp)   # which app opens a type: the dock's finder
target_sources(settings_core PRIVATE src/inputdevices.cpp)   # is a keyboard one can type on attached?
target_include_directories(settings_core PUBLIC src)
target_include_directories(settings_core PRIVATE ${TAOS_SHELL_DIR}/dock/src ${TAOS_SHELL_DIR}/common)   # dockvalues.h: dock.json's size words
target_link_libraries(settings_core PUBLIC settings_engines taos_store_core taosqt Qt6::Core Qt6::Qml Qt6::Network)
set_target_properties(settings_core PROPERTIES POSITION_INDEPENDENT_CODE ON)

file(GLOB SETTINGS_QML CONFIGURE_DEPENDS ${CMAKE_CURRENT_SOURCE_DIR}/qml/*.qml)
set(SETTINGS_QML_ABS ${SETTINGS_QML})
set(SETTINGS_RES_BASE ${CMAKE_CURRENT_SOURCE_DIR}/qml)

taos_add_native_app(
  APP_ID my.taos.settings
  DISPLAY_NAME "Settings"
  COMMENT "System settings: appearance, displays, dock, notifications, sound, network and more"
  CATEGORIES Settings System
  SOURCES src/main.cpp
  LIBS settings_core Qt6::Quick Qt6::QuickControls2 Qt6::QuickShapes taos_appgroups_ownerdir)
taos_apps_use_common(taos-settings)
qt_add_resources(taos-settings "settings_qml" PREFIX "/my.taos.settings" BASE ${SETTINGS_RES_BASE} FILES ${SETTINGS_QML_ABS})

# The picture script of Settings > Apps starts this build. It is the same program with the test lookup of the
# confirmation directory (TAOS_APPGROUPS_OWNER_DIR) in place of the real one, so the script never touches
# /run/user/<uid>/taos. Never installed.
add_executable(taos-settings-for-tests src/main.cpp)
target_link_libraries(taos-settings-for-tests PRIVATE settings_core Qt6::Quick Qt6::QuickControls2 Qt6::QuickShapes
                      taos_appgroups_ownerdir_for_tests)
taos_apps_use_common(taos-settings-for-tests)
target_compile_definitions(taos-settings-for-tests PRIVATE TAOS_APP_ID="my.taos.settings" TAOS_APP_NAME="Settings")
qt_add_resources(taos-settings-for-tests "taos-settings-for-tests_qml" PREFIX "/my.taos.settings" BASE ${SETTINGS_RES_BASE} FILES ${SETTINGS_QML_ABS})
install(FILES ${CMAKE_CURRENT_SOURCE_DIR}/icons/my.taos.settings.svg
        DESTINATION share/icons/hicolor/scalable/apps)

add_subdirectory(tests)
