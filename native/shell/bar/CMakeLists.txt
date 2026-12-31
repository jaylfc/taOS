# SPDX-License-Identifier: AGPL-3.0-or-later
find_package(PkgConfig REQUIRED)
pkg_check_modules(PULSE REQUIRED IMPORTED_TARGET libpulse)

include(windows.cmake)  # taos_plasma_windows
# taos-bar: the status bar. The data classes live in a static library so the
# unit tests link the very same code the binary uses.
add_library(taosbar_core STATIC
    src/clock.cpp src/clock.h
    src/network.cpp src/network.h
    src/dbusutil.cpp src/dbusutil.h
    src/nmclient.cpp src/wifimodel.cpp src/nmclient.h src/external.cpp src/external.h
    src/bluezclient.cpp src/btmodel.cpp src/bluezclient.h
    src/audiostate.cpp src/audiotypes.h src/audiobackend.h
    src/audio.cpp src/audio.h
    src/pulsebackend.cpp src/pulsebackend.h src/pulsesamples.cpp src/pulsesamples.h
    src/baripc.cpp src/baripc.h
    src/wavfile.cpp src/wavfile.h src/soundstore.cpp src/soundstore.h src/sounddecode.cpp
    src/soundengine.cpp src/soundengine.h
    src/battery.cpp src/battery.h
    src/launcher.cpp src/launcher.h
    src/phoneshade.cpp src/phoneshade.h
    src/systemmenu.cpp src/systemmenu.h src/systemdeps.cpp src/systemdeps.h src/systemrecent.cpp
    src/systempower.cpp src/systemupdates.cpp src/systemforcequit.cpp
    src/workspaces.cpp src/workspaces.h
    src/appmenu/windowtracker.cpp src/appmenu/windowtracker.h src/appmenu/appinfo.cpp src/appmenu/appinfo.h
    src/appmenu/appmenucontroller.cpp src/appmenu/appmenucontroller.h
    src/appmenu/appmenutitles.cpp src/appmenu/windowmenu.cpp src/appmenu/windowmenu.h
    src/appmenu/menuregistrar.cpp src/appmenu/menuregistrar.h src/appmenu/menupairing.cpp src/appmenu/menupairing.h src/appmenu/menurows.cpp src/appmenu/menurows.h
    src/tray/statusicons.cpp src/tray/statusicons.h src/tray/statusimages.h src/tray/sniitem.cpp src/tray/sniitem.h)
target_include_directories(taosbar_core PUBLIC src)
target_link_libraries(taosbar_core PUBLIC taos_plasma_windows taos_common taos_menu_core taosdisplay_core Qt6::Core Qt6::Gui Qt6::DBus Qt6::Network PkgConfig::PULSE)
target_compile_definitions(taosbar_core PUBLIC TAOS_BAR_VERSION="${PROJECT_VERSION}")

qt_add_executable(taos-bar src/main.cpp src/barshell.cpp src/barshell.h src/barmanager.cpp src/barmanager.h src/menuhost.cpp src/menuhost.h)
include(${CMAKE_CURRENT_SOURCE_DIR}/../quicksettings/QuickSettingsQml.cmake)
taos_add_quicksettings_qml(taos-bar)
qt_add_resources(taos-bar bar_resources
    PREFIX /taos/bar
    BASE ${CMAKE_CURRENT_SOURCE_DIR}
    FILES
        qml/Bar.qml
        qml/PhoneBar.qml
        qml/PhoneShade.qml
        qml/StatusArea.qml
        qml/Surface.qml
        qml/TickMeter.qml
        qml/Scanlines.qml
        qml/StripBar.qml
        qml/Tray.qml
        qml/BarItem.qml
        qml/BarMenus.qml
        qml/AppMenuList.qml
        qml/AppMenuPopup.qml
        qml/LauncherGlyph.qml
        qml/SystemMenu.qml
        qml/SystemConfirmCard.qml
        qml/SystemForceQuit.qml
        qml/NetworkIcon.qml
        qml/VolumeIcon.qml
        qml/BatteryIcon.qml
        qml/NetMenu.qml
        qml/NetMenuBody.qml
        qml/PanelHeader.qml
        qml/PanelSlider.qml
        qml/ScrollPanel.qml
        qml/SectionLabel.qml
        qml/PanelNote.qml
        qml/Choice.qml
        qml/WifiNetworks.qml
        qml/EthernetPorts.qml
        qml/BluetoothDevices.qml
        qml/AudioChoiceRow.qml
        qml/BtAudioDevice.qml
        qml/AudioProfiles.qml
        qml/AudioInput.qml
        qml/AudioPairing.qml
        qml/DisplayTrial.qml
        qml/DisplayOutput.qml
        qml/MenuPanel.qml
        qml/MenuRow.qml
        qml/MenuSwitch.qml
        qml/PillField.qml
        qml/Spinner.qml
        qml/SignalGlyph.qml
        qml/LockGlyph.qml
        qml/CheckGlyph.qml
        qml/BluetoothGlyph.qml
        qml/AudioMenu.qml
        qml/AudioMenuBody.qml
        qml/DisplayMenu.qml
        qml/DisplayMenuBody.qml
        qml/MonitorGlyph.qml
        qml/DesktopViewGlyph.qml
        qml/ChoiceChip.qml
        qml/SwatchChip.qml
        qml/AppearanceSection.qml
        qml/MenuFrame.qml
        qml/LevelSlider.qml
        qml/ThickSlider.qml
        qml/LevelMeter.qml
        qml/DeviceGlyph.qml
        qml/BtRequestCard.qml
        qml/MenuSegmented.qml
        qml/PillButton.qml
        qml/ErrorNote.qml
        qml/Disclosure.qml
        qml/SwitchRow.qml
        qml/BudBattery.qml
        qml/PluginSection.qml
        qml/PluginStatus.qml
        qml/PluginBattery.qml
        qml/PluginSegmented.qml
        qml/PluginToggle.qml
        qml/PluginRename.qml
        qml/PluginButton.qml
        qml/MuteButton.qml
        qml/Osd.qml
        qml/VolumeWheel.qml)
target_link_libraries(taos-bar PRIVATE taosbar_core taospairing taostoasts_core taosplugins_core taosquicksettings_core Qt6::Quick Qt6::Qml LayerShellQt::Interface)
install(TARGETS taos-bar RUNTIME DESTINATION bin)

# taos-sound: the command line (and the agent's way) to the sound theme, alert sound, volume feedback and imports.
qt_add_executable(taos-sound src/soundcli.cpp)
target_link_libraries(taos-sound PRIVATE taosbar_core taostoasts_core)
install(TARGETS taos-sound RUNTIME DESTINATION bin)
install(DIRECTORY ../sounds/theme/taos DESTINATION share/sounds)

function(taos_bar_test name)
    qt_add_executable(${name} tests/${name}.cpp tests/fakeaudio.h)
    target_link_libraries(${name} PRIVATE taosbar_core Qt6::Test)
    add_test(NAME ${name} COMMAND ${name})
    set_tests_properties(${name} PROPERTIES ENVIRONMENT "QT_QPA_PLATFORM=offscreen;LC_ALL=C")
endfunction()
taos_bar_test(test_clock)
taos_bar_test(test_network)
taos_bar_test(test_battery)
taos_bar_test(test_systemmenu)
target_link_libraries(test_systemmenu PRIVATE Qt6::DBus Qt6::Network)
taos_bar_test(test_systempower)
target_link_libraries(test_systempower PRIVATE Qt6::DBus)
taos_bar_test(test_theme)
taos_bar_test(test_audiostate)
taos_bar_test(test_audio)
taos_bar_test(test_baripc)
target_link_libraries(test_baripc PRIVATE Qt6::DBus)
target_compile_definitions(test_baripc PRIVATE TAOS_TEST_SOUNDS_ROOT="${CMAKE_CURRENT_SOURCE_DIR}/../sounds" TAOS_BAR_BIN="$<TARGET_FILE:taos-bar>")
add_dependencies(test_baripc taos-bar)
taos_bar_test(test_sounds)
target_compile_definitions(test_sounds PRIVATE TAOS_SOUNDS_SRC="${CMAKE_CURRENT_SOURCE_DIR}/../sounds" TAOS_SOUND_BIN="$<TARGET_FILE:taos-sound>")
add_dependencies(test_sounds taos-sound)
taos_bar_test(test_pulsebackend)
target_compile_definitions(test_pulsebackend PRIVATE TAOS_SOUNDS_SRC="${CMAKE_CURRENT_SOURCE_DIR}/../sounds")
taos_bar_test(test_nmclient)
taos_bar_test(test_bluezclient)
find_program(TAOS_DBUS_DAEMON dbus-daemon)
foreach(t test_nmclient test_bluezclient test_systempower)
    target_link_libraries(${t} PRIVATE Qt6::DBus)
    target_compile_definitions(${t} PRIVATE TAOS_DBUS_DAEMON="${TAOS_DBUS_DAEMON}")
endforeach()
target_compile_definitions(test_theme PRIVATE TAOS_BAR_SOURCE_DIR="${CMAKE_CURRENT_SOURCE_DIR}" TAOS_COMMON_DIR="${TAOS_COMMON_DIR}" TAOS_DISPLAY_FIXTURES="${CMAKE_CURRENT_SOURCE_DIR}/../display/tests/fixtures")

taos_bar_test(test_appmenu)
target_link_libraries(test_appmenu PRIVATE Qt6::DBus)
target_include_directories(test_appmenu PRIVATE ${TAOS_COMMON_DIR}/menu/tests ${CMAKE_CURRENT_SOURCE_DIR}/tests)
target_compile_definitions(test_appmenu PRIVATE TAOS_DBUS_DAEMON="${TAOS_DBUS_DAEMON}")
# The Window rows as a screen reader hears them, in the real AppMenuList.qml.
taos_bar_test(test_windowmenu_qml)
target_link_libraries(test_windowmenu_qml PRIVATE Qt6::Quick Qt6::Qml)
target_compile_definitions(test_windowmenu_qml PRIVATE TAOS_BAR_QML_DIR="${CMAKE_CURRENT_SOURCE_DIR}/qml")
taos_bar_test(test_windowmenu)
target_link_libraries(test_windowmenu PRIVATE Qt6::DBus)
target_include_directories(test_windowmenu PRIVATE ${TAOS_COMMON_DIR}/menu/tests ${CMAKE_CURRENT_SOURCE_DIR}/tests)
target_compile_definitions(test_windowmenu PRIVATE TAOS_DBUS_DAEMON="${TAOS_DBUS_DAEMON}")

# The real SystemMenu.qml over faked system calls.
qt_add_executable(test_systemmenu_qml tests/test_systemmenu_qml.cpp tests/fakeaudio.h src/menuhost.cpp src/menuhost.h)
target_link_libraries(test_systemmenu_qml PRIVATE taosbar_core taosplugins_core Qt6::Quick Qt6::Qml Qt6::Test Qt6::DBus)
target_compile_definitions(test_systemmenu_qml PRIVATE TAOS_BAR_QML_DIR="${CMAKE_CURRENT_SOURCE_DIR}/qml")
add_test(NAME test_systemmenu_qml COMMAND test_systemmenu_qml)
set_tests_properties(test_systemmenu_qml PROPERTIES ENVIRONMENT "QT_QPA_PLATFORM=offscreen;QT_QUICK_BACKEND=software;LC_ALL=C" TIMEOUT 120)

# The network menu keeps no Wi-Fi password.
qt_add_executable(test_netmenu tests/test_netmenu.cpp src/menuhost.cpp src/menuhost.h)
target_link_libraries(test_netmenu PRIVATE taosbar_core taosplugins_core Qt6::Quick Qt6::Qml Qt6::Test Qt6::DBus)
target_compile_definitions(test_netmenu PRIVATE TAOS_DBUS_DAEMON="${TAOS_DBUS_DAEMON}" TAOS_BAR_QML_DIR="${CMAKE_CURRENT_SOURCE_DIR}/qml")
add_test(NAME test_netmenu COMMAND test_netmenu)
set_tests_properties(test_netmenu PROPERTIES ENVIRONMENT "QT_QPA_PLATFORM=offscreen;QT_QUICK_BACKEND=software;LC_ALL=C" TIMEOUT 200)

# The display menu through DisplayMenu.qml: brightness, segmented choices.
qt_add_executable(test_panels tests/test_panels.cpp src/menuhost.cpp src/menuhost.h)
target_link_libraries(test_panels PRIVATE taosbar_core taosplugins_core Qt6::Quick Qt6::Qml Qt6::Test Qt6::DBus)
target_include_directories(test_panels PRIVATE ${CMAKE_CURRENT_SOURCE_DIR}/../display/tests)
target_compile_definitions(test_panels PRIVATE TAOS_BAR_QML_DIR="${CMAKE_CURRENT_SOURCE_DIR}/qml" TAOS_DISPLAY_FIXTURES="${CMAKE_CURRENT_SOURCE_DIR}/../display/tests/fixtures")
add_test(NAME test_panels COMMAND test_panels)
set_tests_properties(test_panels PROPERTIES ENVIRONMENT "QT_QPA_PLATFORM=offscreen;QT_QUICK_BACKEND=software;LC_ALL=C" TIMEOUT 120)

taos_bar_test(test_statusicons)
target_link_libraries(test_statusicons PRIVATE Qt6::DBus Qt6::Quick)
target_include_directories(test_statusicons PRIVATE ${TAOS_COMMON_DIR}/menu/tests ${CMAKE_CURRENT_SOURCE_DIR}/tests)
target_compile_definitions(test_statusicons PRIVATE TAOS_DBUS_DAEMON="${TAOS_DBUS_DAEMON}")

# The bar's titles and the menu overlay, real QML over the fake bridge and fake apps.
qt_add_executable(test_barmenus tests/test_barmenus.cpp tests/fakeaudio.h src/menuhost.cpp src/menuhost.h)
target_link_libraries(test_barmenus PRIVATE taosbar_core taosplugins_core Qt6::Quick Qt6::Qml Qt6::Test Qt6::DBus)
target_include_directories(test_barmenus PRIVATE ${TAOS_COMMON_DIR}/menu/tests ${CMAKE_CURRENT_SOURCE_DIR}/tests)
target_compile_definitions(test_barmenus PRIVATE TAOS_STYLE_DIR="${CMAKE_CURRENT_SOURCE_DIR}/../../qt/style/Taos/Style" TAOS_DBUS_DAEMON="${TAOS_DBUS_DAEMON}" TAOS_BAR_QML_DIR="${CMAKE_CURRENT_SOURCE_DIR}/qml")
add_test(NAME test_barmenus COMMAND test_barmenus)
set_tests_properties(test_barmenus PROPERTIES ENVIRONMENT "QT_QPA_PLATFORM=offscreen;QT_QUICK_BACKEND=software;LC_ALL=C" TIMEOUT 120)

# `taos-bar menu|status|prefs` over a private bus.
qt_add_executable(test_barcommand tests/test_barcommand.cpp tests/fakeaudio.h src/barshell.cpp src/barshell.h
    src/barmanager.cpp src/barmanager.h src/menuhost.cpp src/menuhost.h)
target_link_libraries(test_barcommand PRIVATE taosbar_core taospairing taostoasts_core taosplugins_core Qt6::Quick Qt6::Qml Qt6::Test Qt6::DBus LayerShellQt::Interface)
target_include_directories(test_barcommand PRIVATE ${CMAKE_CURRENT_SOURCE_DIR}/tests)
target_compile_definitions(test_barcommand PRIVATE TAOS_DBUS_DAEMON="${TAOS_DBUS_DAEMON}")
add_test(NAME test_barcommand COMMAND test_barcommand)
set_tests_properties(test_barcommand PROPERTIES ENVIRONMENT "QT_QPA_PLATFORM=offscreen;QT_QUICK_BACKEND=software;LC_ALL=C" TIMEOUT 120)

# Real QML offscreen blur-panel tests for Osd.qml and MenuFrame.qml, plus BarManager::showOsd -> taos-pilld.
qt_add_executable(test_bar_glass tests/test_bar_glass.cpp src/barmanager.cpp src/barmanager.h src/menuhost.cpp src/menuhost.h)
target_link_libraries(test_bar_glass PRIVATE taos_common taosbar_core taospilld_core LayerShellQt::Interface Qt6::Quick Qt6::Qml Qt6::Test Qt6::DBus)
target_compile_definitions(test_bar_glass PRIVATE TAOS_BAR_QML_DIR="${CMAKE_CURRENT_SOURCE_DIR}/qml" TAOS_DBUS_DAEMON="${TAOS_DBUS_DAEMON}")
add_test(NAME test_bar_glass COMMAND test_bar_glass)
set_tests_properties(test_bar_glass PROPERTIES ENVIRONMENT "QT_QPA_PLATFORM=offscreen;QT_QUICK_BACKEND=software;LC_ALL=C" TIMEOUT 120)

# Real QML offscreen tests for the phone safe area in Bar.qml.
qt_add_executable(test_bar_safe_area tests/test_bar_safe_area.cpp tests/barstandins.h tests/fakeaudio.h src/barmanager.cpp src/barmanager.h src/menuhost.cpp src/menuhost.h)
target_link_libraries(test_bar_safe_area PRIVATE taos_common taosbar_core taospilld_core LayerShellQt::Interface Qt6::Quick Qt6::Qml Qt6::Test Qt6::DBus)
target_compile_definitions(test_bar_safe_area PRIVATE TAOS_BAR_QML_DIR="${CMAKE_CURRENT_SOURCE_DIR}/qml")
add_test(NAME test_bar_safe_area COMMAND test_bar_safe_area)
set_tests_properties(test_bar_safe_area PROPERTIES ENVIRONMENT "QT_QPA_PLATFORM=offscreen;QT_QUICK_BACKEND=software;LC_ALL=C" TIMEOUT 120)

# The phone's pull-down panel: the real BarManager and PhoneBar.qml under touch events.
qt_add_executable(test_phone_shade tests/test_phone_shade.cpp tests/barstandins.h src/barmanager.cpp src/barmanager.h src/menuhost.cpp src/menuhost.h)
target_link_libraries(test_phone_shade PRIVATE taos_common taosbar_core taospilld_core LayerShellQt::Interface Qt6::Quick Qt6::Qml Qt6::Test Qt6::DBus)
target_compile_definitions(test_phone_shade PRIVATE TAOS_BAR_QML_DIR="${CMAKE_CURRENT_SOURCE_DIR}/qml")
add_test(NAME test_phone_shade COMMAND test_phone_shade)
set_tests_properties(test_phone_shade PROPERTIES ENVIRONMENT "QT_QPA_PLATFORM=offscreen;QT_QUICK_BACKEND=software;LC_ALL=C" TIMEOUT 120)

# Dev tool: renders the bar and its menus with fake data to a PNG (see tests/qmlshot.cpp).
qt_add_executable(qmlshot tests/qmlshot.cpp tests/fakeaudio.h tests/systemfake.h src/menuhost.cpp src/menuhost.h)
target_link_libraries(qmlshot PRIVATE taosbar_core taosplugins_core Qt6::Quick Qt6::Qml Qt6::Test Qt6::DBus)
target_include_directories(qmlshot PRIVATE tests ${CMAKE_CURRENT_SOURCE_DIR}/../display/tests)
target_compile_definitions(qmlshot PRIVATE TAOS_DBUS_DAEMON="${TAOS_DBUS_DAEMON}" TAOS_BAR_QML_DIR="${CMAKE_CURRENT_SOURCE_DIR}/qml" TAOS_COMMON_DIR="${TAOS_COMMON_DIR}" TAOS_DISPLAY_FIXTURES="${CMAKE_CURRENT_SOURCE_DIR}/../display/tests/fixtures")
