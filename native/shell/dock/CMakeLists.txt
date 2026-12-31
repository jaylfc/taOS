# SPDX-License-Identifier: AGPL-3.0-or-later
# taos-dock: the application dock. The logic (desktop entries, model, layout, settings, engines) is a
# static library so the tests link the very code the binary runs.
find_package(Qt6 REQUIRED COMPONENTS Quick Qml)
include(agents.cmake)

add_library(taosdock_core STATIC
    src/windowinfo.cpp src/windowinfo.h src/windowengine.h
    src/swayipc.cpp src/swayipc.h src/swayengine.cpp src/swayengine.h
    src/cliengine.cpp src/cliengine.h
    src/desktopentry.cpp src/desktopentry.h
    src/docksections.cpp src/docksections.h src/dockfile.cpp src/dockfile.h src/dockcontroller_edit.cpp src/dockfold.cpp src/docksectioncli.cpp
    src/dockconfig.cpp src/dockconfig.h src/dockzones.cpp src/dockzones.h src/dockstripmenu.cpp src/dockstripmenu.h
    src/layout.cpp src/layout.h
    src/dockmodel.cpp src/dockmodel.h src/dockmodelmenu.cpp src/dockmodel_compose.cpp src/dockzoneitems.cpp src/dockzoneitems.h
    src/taskbarmodel.cpp src/taskbarmodel.h
    src/dockcontroller.cpp src/dockcontroller.h src/dockcontroller_taskbar.cpp src/dockcontroller_zones.cpp
    src/dockcli.cpp src/dockcli.h src/dockzonecli.cpp
    src/iconprovider.cpp src/iconprovider.h
    src/desktopmode.cpp src/desktopmode.h
    src/dockipc.cpp src/dockipc.h src/dockvalues.h
    src/livesources.cpp src/livesources.h
    src/decisioncount.cpp src/decisioncount.h
    src/mimeapps.cpp src/mimeapps.h
    src/pillclient.cpp src/pillclient_rest.cpp src/pillclient.h
    src/dockmetrics.cpp src/dockmetrics_limits.cpp src/dockmetrics.h src/controllerrequest.h
    src/ailimits.cpp src/ailimits.h src/ailimits_pace.cpp src/ailimits_pace.h src/limitswarn.cpp src/limitswarn.h
    src/windowpreviews.cpp src/windowpreviews.h src/windowpreviews_shot.cpp src/windowpreviews_shot.h
    src/agentspanel.cpp src/agentspanel.h src/limitspanel.cpp src/limitspanel.h src/panelgate.h
    ../common/session/desktopcreds.cpp ../common/session/desktopcreds.h)
target_include_directories(taosdock_core PUBLIC src ../common/session)
target_link_libraries(taosdock_core PUBLIC taos_common taos_usermodel taos_iconwatch taos_localstats taosdock_agents taosquicksettings_core Qt6::Core Qt6::Gui Qt6::Network Qt6::DBus Qt6::Quick Qt6::Qml)
target_compile_definitions(taosdock_core PUBLIC TAOS_DOCK_VERSION="${PROJECT_VERSION}")

set(TAOS_DOCK_SHARED_BAR_QML
    ../bar/qml/NetworkIcon.qml
    ../bar/qml/VolumeIcon.qml
    ../bar/qml/BatteryIcon.qml
    ../bar/qml/BluetoothGlyph.qml
    ../bar/qml/MonitorGlyph.qml
    ../bar/qml/CheckGlyph.qml
    ../bar/qml/LockGlyph.qml
    ../bar/qml/SignalGlyph.qml
    ../bar/qml/DeviceGlyph.qml
    ../bar/qml/MenuRow.qml
    ../bar/qml/MenuSwitch.qml
    ../bar/qml/LevelSlider.qml
    ../bar/qml/ThickSlider.qml
    ../bar/qml/LevelMeter.qml
    ../bar/qml/MuteButton.qml
    ../bar/qml/PillField.qml
    ../bar/qml/PillButton.qml
    ../bar/qml/Spinner.qml
    ../bar/qml/BtRequestCard.qml
    ../bar/qml/ErrorNote.qml
    ../bar/qml/Disclosure.qml
    ../bar/qml/SwitchRow.qml
    ../bar/qml/BudBattery.qml
    ../bar/qml/ChoiceChip.qml
    ../bar/qml/SwatchChip.qml
    ../bar/qml/MenuSegmented.qml
    ../bar/qml/AppearanceSection.qml
    ../bar/qml/PluginSection.qml
    ../bar/qml/PluginStatus.qml
    ../bar/qml/PluginBattery.qml
    ../bar/qml/PluginSegmented.qml
    ../bar/qml/PluginToggle.qml
    ../bar/qml/PluginRename.qml
    ../bar/qml/PluginButton.qml
    ../bar/qml/NetMenuBody.qml
    ../bar/qml/PanelHeader.qml
    ../bar/qml/PanelSlider.qml
    ../bar/qml/ScrollPanel.qml
    ../bar/qml/SectionLabel.qml
    ../bar/qml/PanelNote.qml
    ../bar/qml/Choice.qml
    ../bar/qml/WifiNetworks.qml
    ../bar/qml/EthernetPorts.qml
    ../bar/qml/BluetoothDevices.qml
    ../bar/qml/AudioChoiceRow.qml
    ../bar/qml/BtAudioDevice.qml
    ../bar/qml/AudioProfiles.qml
    ../bar/qml/AudioInput.qml
    ../bar/qml/AudioPairing.qml
    ../bar/qml/DisplayTrial.qml
    ../bar/qml/DisplayOutput.qml
    ../bar/qml/AudioMenuBody.qml
    ../bar/qml/DisplayMenuBody.qml
)

qt_add_executable(taos-dock src/main.cpp src/dockmanager.cpp src/dockoverlay.cpp src/dockmanager.h src/dockcard.cpp src/dockcard.h ../bar/src/menuhost.cpp ../bar/src/menuhost.h
    src/windowpreviews_surface.cpp src/windowpreviews_surface.h)
qt_add_resources(taos-dock dock_resources
    PREFIX /taos/dock
    BASE ${CMAKE_CURRENT_SOURCE_DIR}
    FILES
        qml/Dock.qml
        qml/Taskbar.qml
        qml/TaskbarButton.qml
        qml/DockItem.qml
        qml/WindowPreviews.qml
        qml/DockMenu.qml
        qml/DockCustomise.qml qml/DockEditLayer.qml qml/DockAddList.qml qml/DockLook.qml qml/DockSegments.qml qml/DockButton.qml qml/DockSectionGlyph.qml
        qml/DockSliderRow.qml
        qml/Tip.qml
        qml/MenuGlyph.qml
        qml/MenuPanel.qml
        qml/DockGlass.qml
        qml/ItemFace.qml
        qml/ZoneGlyph.qml
        qml/ClockFace.qml
        qml/StatusFace.qml
        qml/PillFace.qml
        qml/PillRest.qml
        qml/PillGlyph.qml
        qml/PillKey.qml
        qml/PillCover.qml
        qml/PillBars.qml
        qml/PillMedia.qml
        qml/PillTransport.qml
        qml/PillTimerText.qml
        qml/PillTimerStatus.qml
        qml/PillCard.qml
        qml/PillSeek.qml
        qml/PillCode.qml
        qml/MetricFace.qml qml/RingGauge.qml qml/LimitsPanel.qml qml/LimitsCard.qml
        qml/AgentsPanel.qml qml/AgentLine.qml qml/AgentsMenu.qml qml/AgentButton.qml)
include(${CMAKE_CURRENT_SOURCE_DIR}/../quicksettings/QuickSettingsQml.cmake)
taos_add_quicksettings_qml(taos-dock)
qt_add_resources(taos-dock dock_bar_resources
    PREFIX /taos/bar
    BASE ${CMAKE_CURRENT_SOURCE_DIR}/../bar
    FILES ${TAOS_DOCK_SHARED_BAR_QML})
target_link_libraries(taos-dock PRIVATE taosdock_core taosbar_core taostoasts_core taosplugins_core LayerShellQt::Interface)
install(TARGETS taos-dock RUNTIME DESTINATION bin)

function(taos_dock_test name)
    qt_add_executable(${name} tests/${name}.cpp)
    target_link_libraries(${name} PRIVATE taosdock_core Qt6::Test)
    target_compile_definitions(${name} PRIVATE TAOS_DOCK_FIXTURES="${CMAKE_CURRENT_SOURCE_DIR}/tests/fixtures")
    add_test(NAME ${name} COMMAND ${name})
    set_tests_properties(${name} PROPERTIES ENVIRONMENT "QT_QPA_PLATFORM=offscreen;LC_ALL=C" TIMEOUT 120)
endfunction()
install(FILES ../sway/47-taos-dock.conf DESTINATION share/taos/sway)

taos_dock_test(test_desktopentry)
taos_dock_test(test_dock_layout)
taos_dock_test(test_dockconfig)
taos_dock_test(test_dockmodel)
taos_dock_test(test_sway_integration)
taos_dock_test(test_modefollow)
taos_dock_test(test_dockmenu)
taos_dock_test(test_taskbarmodel)
taos_dock_test(test_dockzones)
taos_dock_test(test_decisioncount)
taos_dock_test(test_dockmetrics)
taos_dock_test(test_dockwhere)
taos_dock_test(test_dockailimits)
taos_dock_test(test_docksize)
taos_dock_test(test_dockailimitswarn)
target_include_directories(test_dockailimitswarn PRIVATE ${CMAKE_CURRENT_SOURCE_DIR}/../bar/tests)
target_link_libraries(test_dockailimitswarn PRIVATE taosbar_core)
target_compile_definitions(test_dockailimitswarn PRIVATE TAOS_DBUS_DAEMON="dbus-daemon")
taos_dock_test(test_docksections)
set_tests_properties(test_dockailimits test_dockailimitswarn PROPERTIES ENVIRONMENT "QT_QPA_PLATFORM=offscreen;LC_ALL=C.UTF-8;TZ=UTC")

# Dev tool: renders the dock, its menu and the settings popover offscreen (tests/dockshot.cpp).
qt_add_executable(dockshot tests/dockshot.cpp)
qt_add_resources(dockshot dockshot_bar_resources
    PREFIX /taos/bar
    BASE ${CMAKE_CURRENT_SOURCE_DIR}/../bar
    FILES ${TAOS_DOCK_SHARED_BAR_QML})
target_link_libraries(dockshot PRIVATE taosdock_core Qt6::Quick Qt6::Qml)
target_compile_definitions(dockshot PRIVATE TAOS_DOCK_FIXTURES="${CMAKE_CURRENT_SOURCE_DIR}/tests/fixtures"
    TAOS_DOCK_TESTS_DIR="${CMAKE_CURRENT_SOURCE_DIR}/tests" TAOS_DOCK_ICONS="${CMAKE_CURRENT_SOURCE_DIR}/../../apps/icons")

qt_add_executable(test_dockqml tests/test_dockqml.cpp)
target_link_libraries(test_dockqml PRIVATE taosdock_core Qt6::Test Qt6::Quick Qt6::Qml)
target_compile_definitions(test_dockqml PRIVATE TAOS_DOCK_FIXTURES="${CMAKE_CURRENT_SOURCE_DIR}/tests/fixtures"
    TAOS_DOCK_QML_DIR="${CMAKE_CURRENT_SOURCE_DIR}/qml")
add_test(NAME test_dockqml COMMAND test_dockqml)
set_tests_properties(test_dockqml PROPERTIES ENVIRONMENT "LC_ALL=C" TIMEOUT 120)
qt_add_executable(test_docksizeqml tests/test_docksizeqml.cpp)
qt_add_resources(test_docksizeqml docksize_bar_resources
    PREFIX /taos/bar
    BASE ${CMAKE_CURRENT_SOURCE_DIR}/../bar
    FILES ${TAOS_DOCK_SHARED_BAR_QML})
target_link_libraries(test_docksizeqml PRIVATE taosdock_core Qt6::Test Qt6::Quick Qt6::Qml)
target_compile_definitions(test_docksizeqml PRIVATE TAOS_DOCK_FIXTURES="${CMAKE_CURRENT_SOURCE_DIR}/tests/fixtures"
    TAOS_DOCK_QML_DIR="${CMAKE_CURRENT_SOURCE_DIR}/qml")
add_test(NAME test_docksizeqml COMMAND test_docksizeqml)
set_tests_properties(test_docksizeqml PROPERTIES ENVIRONMENT "LC_ALL=C" TIMEOUT 120)
qt_add_executable(test_dockcustomiseqml tests/test_dockcustomiseqml.cpp)
qt_add_resources(test_dockcustomiseqml dockcustomise_bar_resources
    PREFIX /taos/bar
    BASE ${CMAKE_CURRENT_SOURCE_DIR}/../bar
    FILES ${TAOS_DOCK_SHARED_BAR_QML})
target_link_libraries(test_dockcustomiseqml PRIVATE taosdock_core Qt6::Test Qt6::Quick Qt6::Qml)
target_compile_definitions(test_dockcustomiseqml PRIVATE TAOS_DOCK_FIXTURES="${CMAKE_CURRENT_SOURCE_DIR}/tests/fixtures"
    TAOS_DOCK_QML_DIR="${CMAKE_CURRENT_SOURCE_DIR}/qml")
add_test(NAME test_dockcustomiseqml COMMAND test_dockcustomiseqml)
set_tests_properties(test_dockcustomiseqml PROPERTIES ENVIRONMENT "LC_ALL=C.UTF-8" TIMEOUT 120)
qt_add_executable(test_dockailimitsqml tests/test_dockailimitsqml.cpp)
target_link_libraries(test_dockailimitsqml PRIVATE taosdock_core Qt6::Test Qt6::Quick Qt6::Qml)
target_compile_definitions(test_dockailimitsqml PRIVATE TAOS_DOCK_FIXTURES="${CMAKE_CURRENT_SOURCE_DIR}/tests/fixtures"
    TAOS_DOCK_QML_DIR="${CMAKE_CURRENT_SOURCE_DIR}/qml")
add_test(NAME test_dockailimitsqml COMMAND test_dockailimitsqml)
set_tests_properties(test_dockailimitsqml PROPERTIES ENVIRONMENT "LC_ALL=C.UTF-8;TZ=UTC" TIMEOUT 120)
qt_add_executable(test_iconrefresh tests/test_iconrefresh.cpp)
target_link_libraries(test_iconrefresh PRIVATE taosdock_core Qt6::Test Qt6::Quick Qt6::Qml)
target_compile_definitions(test_iconrefresh PRIVATE TAOS_DOCK_ICONS="${CMAKE_CURRENT_SOURCE_DIR}/../../apps/icons")
target_compile_definitions(test_iconrefresh PRIVATE TAOS_DOCK_QML_DIR="${CMAKE_CURRENT_SOURCE_DIR}/qml")
add_test(NAME test_iconrefresh COMMAND test_iconrefresh)
set_tests_properties(test_iconrefresh PROPERTIES ENVIRONMENT "QT_QPA_PLATFORM=offscreen;QT_QUICK_BACKEND=software;LC_ALL=C" TIMEOUT 120)
qt_add_executable(test_docklocation tests/test_docklocation.cpp)
target_link_libraries(test_docklocation PRIVATE taosdock_core Qt6::Test Qt6::Quick Qt6::Qml)
target_compile_definitions(test_docklocation PRIVATE TAOS_DOCK_QML_DIR="${CMAKE_CURRENT_SOURCE_DIR}/qml")
add_test(NAME test_docklocation COMMAND test_docklocation)
set_tests_properties(test_docklocation PROPERTIES ENVIRONMENT "QT_QPA_PLATFORM=offscreen;LC_ALL=C" TIMEOUT 120)
qt_add_executable(test_dockmenuqml tests/test_dockmenuqml.cpp)
target_link_libraries(test_dockmenuqml PRIVATE taosdock_core Qt6::Test Qt6::Quick Qt6::Qml)
target_compile_definitions(test_dockmenuqml PRIVATE TAOS_DOCK_FIXTURES="${CMAKE_CURRENT_SOURCE_DIR}/tests/fixtures"
    TAOS_DOCK_QML_DIR="${CMAKE_CURRENT_SOURCE_DIR}/qml")
add_test(NAME test_dockmenuqml COMMAND test_dockmenuqml)
set_tests_properties(test_dockmenuqml PROPERTIES ENVIRONMENT "LC_ALL=C" TIMEOUT 120)
qt_add_executable(test_dockstatusqml tests/test_dockstatusqml.cpp tests/fakescreensaver.h ../bar/src/menuhost.cpp ../bar/src/menuhost.h)
qt_add_resources(test_dockstatusqml dockstatus_bar_resources
    PREFIX /taos/bar
    BASE ${CMAKE_CURRENT_SOURCE_DIR}/../bar
    FILES ${TAOS_DOCK_SHARED_BAR_QML})
target_link_libraries(test_dockstatusqml PRIVATE taosdock_core taosbar_core taostoasts_core taosplugins_core Qt6::Test Qt6::Quick Qt6::Qml Qt6::DBus)
target_include_directories(test_dockstatusqml PRIVATE ${CMAKE_CURRENT_SOURCE_DIR}/../bar/tests)
target_compile_definitions(test_dockstatusqml PRIVATE TAOS_DOCK_QML_DIR="${CMAKE_CURRENT_SOURCE_DIR}/qml" TAOS_QUICKSETTINGS_QML_DIR="${CMAKE_CURRENT_SOURCE_DIR}/../quicksettings/qml" TAOS_DBUS_DAEMON="dbus-daemon")
add_test(NAME test_dockstatusqml COMMAND test_dockstatusqml)
set_tests_properties(test_dockstatusqml PROPERTIES ENVIRONMENT "QT_QPA_PLATFORM=offscreen;QT_QUICK_BACKEND=software;LC_ALL=C" TIMEOUT 120)

qt_add_executable(test_quicksettings tests/test_quicksettings.cpp tests/quicksettings_overlay.inc tests/fakescreensaver.h ../bar/tests/fakeaudio.h ../bar/src/menuhost.cpp ../bar/src/menuhost.h
    src/dockmanager.cpp src/dockoverlay.cpp src/dockmanager.h src/dockcard.cpp src/dockcard.h)
qt_add_resources(test_quicksettings quicksettings_dock_resources PREFIX /taos/dock BASE ${CMAKE_CURRENT_SOURCE_DIR} FILES
    qml/Dock.qml qml/Taskbar.qml qml/TaskbarButton.qml qml/DockItem.qml qml/DockMenu.qml qml/DockCustomise.qml qml/DockEditLayer.qml
    qml/DockAddList.qml qml/DockLook.qml qml/DockSegments.qml qml/DockButton.qml qml/DockSectionGlyph.qml qml/DockSliderRow.qml
    qml/Tip.qml qml/MenuGlyph.qml qml/MenuPanel.qml qml/DockGlass.qml qml/ItemFace.qml qml/ZoneGlyph.qml qml/ClockFace.qml
    qml/StatusFace.qml qml/PillFace.qml qml/PillRest.qml qml/PillGlyph.qml qml/PillKey.qml qml/PillCover.qml qml/PillBars.qml qml/PillMedia.qml
    qml/PillTransport.qml qml/PillTimerText.qml qml/PillTimerStatus.qml qml/PillCard.qml qml/PillSeek.qml qml/PillCode.qml
    qml/MetricFace.qml qml/RingGauge.qml qml/LimitsPanel.qml qml/LimitsCard.qml)
taos_add_quicksettings_qml(test_quicksettings)
qt_add_resources(test_quicksettings quicksettings_bar_resources
    PREFIX /taos/bar
    BASE ${CMAKE_CURRENT_SOURCE_DIR}/../bar
    FILES ${TAOS_DOCK_SHARED_BAR_QML})
target_link_libraries(test_quicksettings PRIVATE taosdock_core taosbar_core taostoasts_core taosplugins_core LayerShellQt::Interface Qt6::Test Qt6::Quick Qt6::Qml Qt6::DBus)
target_include_directories(test_quicksettings PRIVATE ${CMAKE_CURRENT_SOURCE_DIR}/../bar/tests)
target_compile_definitions(test_quicksettings PRIVATE TAOS_DOCK_QML_DIR="${CMAKE_CURRENT_SOURCE_DIR}/qml" TAOS_QUICKSETTINGS_QML_DIR="${CMAKE_CURRENT_SOURCE_DIR}/../quicksettings/qml" TAOS_DBUS_DAEMON="dbus-daemon")
add_test(NAME test_quicksettings COMMAND test_quicksettings)
set_tests_properties(test_quicksettings PROPERTIES ENVIRONMENT "QT_QPA_PLATFORM=offscreen;QT_QUICK_BACKEND=software;LC_ALL=C.UTF-8" TIMEOUT 200)

# Standalone quick settings: not the dock, proves the module works on its own.
qt_add_executable(test_quicksettings_standalone ../quicksettings/tests/test_quicksettings_standalone.cpp ../bar/src/menuhost.cpp ../bar/src/menuhost.h ../bar/tests/fakeaudio.h)
taos_add_quicksettings_qml(test_quicksettings_standalone)
qt_add_resources(test_quicksettings_standalone test_quicksettings_standalone_bar_resources
    PREFIX /taos/bar
    BASE ${CMAKE_CURRENT_SOURCE_DIR}/../bar
    FILES ${TAOS_DOCK_SHARED_BAR_QML})
target_link_libraries(test_quicksettings_standalone PRIVATE
    taosquicksettings_core taosbar_core taostoasts_core taosplugins_core Qt6::Test Qt6::Quick Qt6::Qml Qt6::DBus)
target_include_directories(test_quicksettings_standalone PRIVATE
    ${CMAKE_CURRENT_SOURCE_DIR}/../bar/tests)
target_compile_definitions(test_quicksettings_standalone PRIVATE TAOS_DBUS_DAEMON="dbus-daemon")
add_test(NAME test_quicksettings_standalone COMMAND test_quicksettings_standalone)
set_tests_properties(test_quicksettings_standalone PROPERTIES
    ENVIRONMENT "QT_QPA_PLATFORM=offscreen;QT_QUICK_BACKEND=software;LC_ALL=C.UTF-8" TIMEOUT 120)

qt_add_executable(test_quickswitch ../quicksettings/tests/test_quickswitch.cpp ../quicksettings/tests/fakekwin.h)
target_link_libraries(test_quickswitch PRIVATE taosquicksettings_core Qt6::Test)
add_test(NAME test_quickswitch COMMAND test_quickswitch)

# Phone pull-down panel content (QsPhonePanel): real QML with fake engines.
qt_add_executable(test_phone_panel ../quicksettings/tests/test_phone_panel.cpp tests/fakescreensaver.h ../bar/src/menuhost.cpp ../bar/src/menuhost.h ../bar/tests/fakeaudio.h)
taos_add_quicksettings_qml(test_phone_panel)
qt_add_resources(test_phone_panel test_phone_panel_bar_resources
    PREFIX /taos/bar
    BASE ${CMAKE_CURRENT_SOURCE_DIR}/../bar
    FILES
        ../bar/qml/PhoneBar.qml
        ../bar/qml/PhoneShade.qml
        ../bar/qml/Bar.qml
        ../bar/qml/StatusArea.qml
        ../bar/qml/Surface.qml
        ../bar/qml/TickMeter.qml
        ../bar/qml/Scanlines.qml
        ../bar/qml/StripBar.qml
        ../bar/qml/Tray.qml
        ../bar/qml/BarItem.qml
        ../bar/qml/BarMenus.qml
        ../bar/qml/AppMenuList.qml
        ../bar/qml/AppMenuPopup.qml
        ../bar/qml/LauncherGlyph.qml
        ../bar/qml/SystemMenu.qml
        ../bar/qml/SystemConfirmCard.qml
        ../bar/qml/SystemForceQuit.qml
        ../bar/qml/NetworkIcon.qml
        ../bar/qml/VolumeIcon.qml
        ../bar/qml/BatteryIcon.qml
        ../bar/qml/NetMenu.qml
        ../bar/qml/NetMenuBody.qml
        ../bar/qml/PanelHeader.qml
        ../bar/qml/PanelSlider.qml
        ../bar/qml/ScrollPanel.qml
        ../bar/qml/SectionLabel.qml
        ../bar/qml/PanelNote.qml
        ../bar/qml/Choice.qml
        ../bar/qml/WifiNetworks.qml
        ../bar/qml/EthernetPorts.qml
        ../bar/qml/BluetoothDevices.qml
        ../bar/qml/AudioChoiceRow.qml
        ../bar/qml/BtAudioDevice.qml
        ../bar/qml/AudioProfiles.qml
        ../bar/qml/AudioInput.qml
        ../bar/qml/AudioPairing.qml
        ../bar/qml/DisplayTrial.qml
        ../bar/qml/DisplayOutput.qml
        ../bar/qml/MenuPanel.qml
        ../bar/qml/MenuRow.qml
        ../bar/qml/MenuSwitch.qml
        ../bar/qml/PillField.qml
        ../bar/qml/Spinner.qml
        ../bar/qml/SignalGlyph.qml
        ../bar/qml/LockGlyph.qml
        ../bar/qml/CheckGlyph.qml
        ../bar/qml/BluetoothGlyph.qml
        ../bar/qml/AudioMenu.qml
        ../bar/qml/AudioMenuBody.qml
        ../bar/qml/DisplayMenu.qml
        ../bar/qml/DisplayMenuBody.qml
        ../bar/qml/MonitorGlyph.qml
        ../bar/qml/DesktopViewGlyph.qml
        ../bar/qml/ChoiceChip.qml
        ../bar/qml/SwatchChip.qml
        ../bar/qml/AppearanceSection.qml
        ../bar/qml/MenuFrame.qml
        ../bar/qml/LevelSlider.qml
        ../bar/qml/ThickSlider.qml
        ../bar/qml/LevelMeter.qml
        ../bar/qml/DeviceGlyph.qml
        ../bar/qml/BtRequestCard.qml
        ../bar/qml/MenuSegmented.qml
        ../bar/qml/PillButton.qml
        ../bar/qml/ErrorNote.qml
        ../bar/qml/Disclosure.qml
        ../bar/qml/SwitchRow.qml
        ../bar/qml/BudBattery.qml
        ../bar/qml/PluginSection.qml
        ../bar/qml/PluginStatus.qml
        ../bar/qml/PluginBattery.qml
        ../bar/qml/PluginSegmented.qml
        ../bar/qml/PluginToggle.qml
        ../bar/qml/PluginRename.qml
        ../bar/qml/PluginButton.qml
        ../bar/qml/MuteButton.qml
        ../bar/qml/Osd.qml
        ../bar/qml/VolumeWheel.qml)
target_link_libraries(test_phone_panel PRIVATE
    taosquicksettings_core taosbar_core taospilld_core taostoasts_core taosplugins_core
    LayerShellQt::Interface Qt6::Test Qt6::Quick Qt6::Qml Qt6::DBus)
target_include_directories(test_phone_panel PRIVATE
    ${CMAKE_CURRENT_SOURCE_DIR}/../bar/tests
    ${CMAKE_CURRENT_SOURCE_DIR}/../bar/src)
target_compile_definitions(test_phone_panel PRIVATE
    TAOS_BAR_QML_DIR="${CMAKE_CURRENT_SOURCE_DIR}/../bar/qml"
    TAOS_DBUS_DAEMON="dbus-daemon")
add_test(NAME test_phone_panel COMMAND test_phone_panel)
set_tests_properties(test_phone_panel PROPERTIES
    ENVIRONMENT "QT_QPA_PLATFORM=offscreen;QT_QUICK_BACKEND=software;LC_ALL=C.UTF-8" TIMEOUT 120)

qt_add_executable(test_dockpill tests/test_dockpill.cpp src/dockmanager.cpp src/dockoverlay.cpp src/dockmanager.h src/dockcard.cpp src/dockcard.h ../bar/src/barmanager.cpp ../bar/src/barmanager.h ../bar/src/menuhost.cpp ../bar/src/menuhost.h ../toasts/src/toastmanager.cpp ../toasts/src/toastmanager.h)
qt_add_resources(test_dockpill dockpill_dock_resources
    PREFIX /taos/dock
    BASE ${CMAKE_CURRENT_SOURCE_DIR}
    FILES qml/Dock.qml qml/Taskbar.qml qml/TaskbarButton.qml qml/DockItem.qml qml/DockMenu.qml
        qml/DockCustomise.qml qml/DockEditLayer.qml qml/DockAddList.qml qml/DockLook.qml qml/DockSegments.qml qml/DockButton.qml qml/DockSectionGlyph.qml qml/DockSliderRow.qml qml/Tip.qml qml/MenuGlyph.qml qml/MenuPanel.qml qml/DockGlass.qml
        qml/ItemFace.qml qml/ZoneGlyph.qml qml/ClockFace.qml qml/StatusFace.qml qml/PillFace.qml qml/PillRest.qml
        qml/PillGlyph.qml qml/PillKey.qml qml/PillCover.qml qml/PillBars.qml qml/PillMedia.qml qml/PillTransport.qml
        qml/PillTimerText.qml qml/PillTimerStatus.qml qml/PillCard.qml qml/PillSeek.qml qml/PillCode.qml
        qml/MetricFace.qml qml/RingGauge.qml qml/LimitsPanel.qml qml/LimitsCard.qml
        qml/AgentsPanel.qml qml/AgentLine.qml qml/AgentsMenu.qml qml/AgentButton.qml)
taos_add_quicksettings_qml(test_dockpill)
qt_add_resources(test_dockpill dockpill_toasts_resources
    PREFIX /taos/toasts
    BASE ${CMAKE_CURRENT_SOURCE_DIR}/../toasts
    FILES ../toasts/qml/ToastStack.qml ../toasts/qml/Toast.qml ../toasts/qml/ToastPanel.qml ../toasts/qml/ToastButton.qml ../toasts/qml/ReplyField.qml
        ../toasts/qml/ToastGlyph.qml ../toasts/qml/ToastPicture.qml ../toasts/qml/ToastActions.qml)
target_link_libraries(test_dockpill PRIVATE taosdock_core taosbar_core taostoasts_core taospilld_core taosplugins_core LayerShellQt::Interface Qt6::Test Qt6::Quick Qt6::Qml Qt6::DBus)
target_include_directories(test_dockpill PRIVATE ${CMAKE_CURRENT_SOURCE_DIR}/../bar/tests ${CMAKE_CURRENT_SOURCE_DIR}/../toasts/src)
target_compile_definitions(test_dockpill PRIVATE TAOS_DOCK_FIXTURES="${CMAKE_CURRENT_SOURCE_DIR}/tests/fixtures"
    TAOS_DOCK_QML_DIR="${CMAKE_CURRENT_SOURCE_DIR}/qml" TAOS_BAR_QML_DIR="${CMAKE_CURRENT_SOURCE_DIR}/../bar/qml" TAOS_DBUS_DAEMON="dbus-daemon")
add_test(NAME test_dockpill COMMAND test_dockpill)

qt_add_executable(test_dockpillwaiting tests/test_dockpillwaiting.cpp)
target_link_libraries(test_dockpillwaiting PRIVATE taosdock_core taosbar_core taospilld_core Qt6::Test Qt6::Quick Qt6::Qml Qt6::DBus)
target_include_directories(test_dockpillwaiting PRIVATE ${CMAKE_CURRENT_SOURCE_DIR}/../bar/tests)
target_compile_definitions(test_dockpillwaiting PRIVATE TAOS_DOCK_FIXTURES="${CMAKE_CURRENT_SOURCE_DIR}/tests/fixtures"
    TAOS_DOCK_QML_DIR="${CMAKE_CURRENT_SOURCE_DIR}/qml" TAOS_DBUS_DAEMON="dbus-daemon")
add_test(NAME test_dockpillwaiting COMMAND test_dockpillwaiting)
set_tests_properties(test_dockpillwaiting PROPERTIES ENVIRONMENT "QT_QPA_PLATFORM=offscreen;QT_QUICK_BACKEND=software;LC_ALL=C;QT_LINUX_ACCESSIBILITY_ALWAYS_ON=1" TIMEOUT 120)
# The answers of a question in the pill: which is painted, in what order, and where Enter lands.
qt_add_executable(test_dockpillanswers tests/test_dockpillanswers.cpp)
target_link_libraries(test_dockpillanswers PRIVATE taosdock_core taosbar_core taospilld_core Qt6::Test Qt6::Quick Qt6::Qml Qt6::DBus)
target_include_directories(test_dockpillanswers PRIVATE ${CMAKE_CURRENT_SOURCE_DIR}/../bar/tests)
target_compile_definitions(test_dockpillanswers PRIVATE TAOS_DOCK_QML_DIR="${CMAKE_CURRENT_SOURCE_DIR}/qml" TAOS_DBUS_DAEMON="dbus-daemon")
add_test(NAME test_dockpillanswers COMMAND test_dockpillanswers)
set_tests_properties(test_dockpillanswers PROPERTIES ENVIRONMENT "QT_QPA_PLATFORM=offscreen;QT_QUICK_BACKEND=software;LC_ALL=C.UTF-8" TIMEOUT 120)
set_tests_properties(test_dockpill PROPERTIES ENVIRONMENT "QT_QPA_PLATFORM=offscreen;QT_QUICK_BACKEND=software;LC_ALL=C" TIMEOUT 120)

qt_add_executable(test_dockmedia tests/test_dockmedia.cpp ../pilld/tests/fakeplayer.h)
target_link_libraries(test_dockmedia PRIVATE taosdock_core taosbar_core taospilld_core Qt6::Test Qt6::Quick Qt6::Qml Qt6::DBus)
target_include_directories(test_dockmedia PRIVATE ${CMAKE_CURRENT_SOURCE_DIR}/../bar/tests ${CMAKE_CURRENT_SOURCE_DIR}/../pilld/tests)
target_compile_definitions(test_dockmedia PRIVATE TAOS_DOCK_QML_DIR="${CMAKE_CURRENT_SOURCE_DIR}/qml" TAOS_DBUS_DAEMON="dbus-daemon")
add_test(NAME test_dockmedia COMMAND test_dockmedia)
set_tests_properties(test_dockmedia PROPERTIES ENVIRONMENT "QT_QPA_PLATFORM=offscreen;QT_QUICK_BACKEND=software;LC_ALL=C" TIMEOUT 120)

qt_add_executable(test_dockcard tests/test_dockcard.cpp ../pilld/tests/fakeplayer.h src/dockmanager.cpp src/dockoverlay.cpp src/dockmanager.h src/dockcard.cpp src/dockcard.h ../bar/src/menuhost.cpp ../bar/src/menuhost.h)
qt_add_resources(test_dockcard dockcard_resources
    PREFIX /taos/dock
    BASE ${CMAKE_CURRENT_SOURCE_DIR}
    FILES qml/Dock.qml qml/Taskbar.qml qml/TaskbarButton.qml qml/DockItem.qml qml/DockMenu.qml
        qml/DockCustomise.qml qml/DockEditLayer.qml qml/DockAddList.qml qml/DockLook.qml qml/DockSegments.qml qml/DockButton.qml qml/DockSectionGlyph.qml qml/DockSliderRow.qml qml/Tip.qml qml/MenuGlyph.qml qml/MenuPanel.qml qml/DockGlass.qml
        qml/ItemFace.qml qml/ZoneGlyph.qml qml/ClockFace.qml qml/StatusFace.qml qml/PillFace.qml qml/PillRest.qml
        qml/PillGlyph.qml qml/PillKey.qml qml/PillCover.qml qml/PillBars.qml qml/PillMedia.qml qml/PillTransport.qml
        qml/PillTimerText.qml qml/PillTimerStatus.qml qml/PillCard.qml qml/PillSeek.qml qml/PillCode.qml
        qml/MetricFace.qml qml/RingGauge.qml qml/LimitsPanel.qml qml/LimitsCard.qml
        qml/AgentsPanel.qml qml/AgentLine.qml qml/AgentsMenu.qml qml/AgentButton.qml)
taos_add_quicksettings_qml(test_dockcard)
target_link_libraries(test_dockcard PRIVATE taosdock_core taosbar_core taospilld_core taosplugins_core LayerShellQt::Interface Qt6::Test Qt6::Quick Qt6::Qml Qt6::DBus)
target_include_directories(test_dockcard PRIVATE ${CMAKE_CURRENT_SOURCE_DIR}/../bar/tests ${CMAKE_CURRENT_SOURCE_DIR}/../pilld/tests)
target_compile_definitions(test_dockcard PRIVATE TAOS_DOCK_FIXTURES="${CMAKE_CURRENT_SOURCE_DIR}/tests/fixtures" TAOS_DBUS_DAEMON="dbus-daemon")
add_test(NAME test_dockcard COMMAND test_dockcard)
set_tests_properties(test_dockcard PROPERTIES ENVIRONMENT "QT_QPA_PLATFORM=offscreen;QT_QUICK_BACKEND=software;LC_ALL=C" TIMEOUT 120)

# The pill tells the truth: fake controller, notifyd's feed, taos-pilld on a private bus and the drawn pill.
qt_add_executable(test_dockwaiting tests/test_dockwaiting.cpp)
target_link_libraries(test_dockwaiting PRIVATE taosdock_core taosbar_core taospilld_core taosnotifyd_core taostoasts_core Qt6::Test Qt6::Quick Qt6::Qml Qt6::DBus)
target_include_directories(test_dockwaiting PRIVATE ${CMAKE_CURRENT_SOURCE_DIR}/../bar/tests ${CMAKE_CURRENT_SOURCE_DIR}/../toasts/src)
target_compile_definitions(test_dockwaiting PRIVATE TAOS_DOCK_FIXTURES="${CMAKE_CURRENT_SOURCE_DIR}/tests/fixtures"
    TAOS_DOCK_QML_DIR="${CMAKE_CURRENT_SOURCE_DIR}/qml" TAOS_DBUS_DAEMON="dbus-daemon"
    TAOS_FAKE_CHAT_CONTROLLER="${CMAKE_CURRENT_SOURCE_DIR}/../../apps/messages/tests/fake_chat_controller.py")
add_test(NAME test_dockwaiting COMMAND test_dockwaiting)
set_tests_properties(test_dockwaiting PROPERTIES ENVIRONMENT "QT_QPA_PLATFORM=offscreen;QT_QUICK_BACKEND=software;LC_ALL=C" TIMEOUT 150)

# Window previews on the drawn dock: the panel's own surface, a fake taos-window, lock screen and KWin ScreenShot2.
qt_add_executable(test_dockpreviews tests/test_dockpreviews.cpp tests/dockpreviews_fakes.h tests/fakescreensaver.h
    src/windowpreviews_surface.cpp src/windowpreviews_surface.h)
qt_add_resources(test_dockpreviews dockpreviews_resources
    PREFIX /taos/dock
    BASE ${CMAKE_CURRENT_SOURCE_DIR}
    FILES qml/WindowPreviews.qml qml/DockGlass.qml)
target_link_libraries(test_dockpreviews PRIVATE taosdock_core taosbar_core LayerShellQt::Interface Qt6::Test Qt6::Quick Qt6::Qml Qt6::DBus)
target_include_directories(test_dockpreviews PRIVATE ${CMAKE_CURRENT_SOURCE_DIR}/../bar/tests)
target_compile_definitions(test_dockpreviews PRIVATE TAOS_DOCK_FIXTURES="${CMAKE_CURRENT_SOURCE_DIR}/tests/fixtures"
    TAOS_DOCK_QML_DIR="${CMAKE_CURRENT_SOURCE_DIR}/qml" TAOS_DOCK_ICONS="${CMAKE_CURRENT_SOURCE_DIR}/../../apps/icons" TAOS_DBUS_DAEMON="dbus-daemon")
add_test(NAME test_dockpreviews COMMAND test_dockpreviews)
set_tests_properties(test_dockpreviews PROPERTIES ENVIRONMENT "QT_QPA_PLATFORM=offscreen;QT_QUICK_BACKEND=software;LC_ALL=C.UTF-8" TIMEOUT 150)

# What the owner allows the pictures: only while the panel is open, in memory only, never locked, never a window that
# forbids it. The same rig as test_dockpreviews.
qt_add_executable(test_dockpreviewslimits tests/test_dockpreviewslimits.cpp tests/dockpreviews_fakes.h tests/fakescreensaver.h
    src/windowpreviews_surface.cpp src/windowpreviews_surface.h)
qt_add_resources(test_dockpreviewslimits dockpreviewslimits_resources PREFIX /taos/dock BASE ${CMAKE_CURRENT_SOURCE_DIR}
    FILES qml/WindowPreviews.qml qml/DockGlass.qml)
target_link_libraries(test_dockpreviewslimits PRIVATE taosdock_core taosbar_core LayerShellQt::Interface Qt6::Test Qt6::Quick Qt6::Qml Qt6::DBus)
target_include_directories(test_dockpreviewslimits PRIVATE ${CMAKE_CURRENT_SOURCE_DIR}/../bar/tests)
target_compile_definitions(test_dockpreviewslimits PRIVATE TAOS_DOCK_FIXTURES="${CMAKE_CURRENT_SOURCE_DIR}/tests/fixtures"
    TAOS_DOCK_QML_DIR="${CMAKE_CURRENT_SOURCE_DIR}/qml" TAOS_DOCK_ICONS="${CMAKE_CURRENT_SOURCE_DIR}/../../apps/icons" TAOS_DBUS_DAEMON="dbus-daemon")
add_test(NAME test_dockpreviewslimits COMMAND test_dockpreviewslimits)
set_tests_properties(test_dockpreviewslimits PROPERTIES ENVIRONMENT "QT_QPA_PLATFORM=offscreen;QT_QUICK_BACKEND=software;LC_ALL=C.UTF-8" TIMEOUT 150)

# The agents panel on the drawn dock: a fake controller (the Agents app's own), a fake taos-window and lock screen.
# The AI limits panel stands on the same rig, with the limits tests' own fake controller.
foreach(_t test_dockagents test_dockailimitspanel)
    qt_add_executable(${_t} tests/${_t}.cpp tests/dockagents_rig.h tests/dockagents_shots.inc tests/dockailimits_shots.inc tests/fakescreensaver.h
        src/dockmanager.cpp src/dockoverlay.cpp src/dockmanager.h src/dockcard.cpp src/dockcard.h ../bar/src/menuhost.cpp ../bar/src/menuhost.h)
    qt_add_resources(${_t} ${_t}_resources PREFIX /taos/dock BASE ${CMAKE_CURRENT_SOURCE_DIR} FILES
        qml/Dock.qml qml/Taskbar.qml qml/TaskbarButton.qml qml/DockItem.qml qml/DockMenu.qml qml/DockCustomise.qml qml/DockEditLayer.qml
        qml/DockAddList.qml qml/DockLook.qml qml/DockSegments.qml qml/DockButton.qml qml/DockSectionGlyph.qml qml/DockSliderRow.qml
        qml/Tip.qml qml/MenuGlyph.qml qml/MenuPanel.qml qml/DockGlass.qml qml/ItemFace.qml qml/ZoneGlyph.qml qml/ClockFace.qml
        qml/StatusFace.qml qml/PillFace.qml qml/PillRest.qml qml/PillGlyph.qml qml/PillKey.qml qml/PillCover.qml qml/PillBars.qml qml/PillMedia.qml
        qml/PillTransport.qml qml/PillTimerText.qml qml/PillTimerStatus.qml qml/PillCard.qml qml/PillSeek.qml qml/PillCode.qml
        qml/MetricFace.qml qml/RingGauge.qml qml/LimitsPanel.qml qml/LimitsCard.qml qml/AgentsPanel.qml qml/AgentLine.qml qml/AgentsMenu.qml qml/AgentButton.qml)
    target_link_libraries(${_t} PRIVATE taosdock_core taosbar_core taostoasts_core taosplugins_core LayerShellQt::Interface Qt6::Test Qt6::Quick Qt6::Qml Qt6::DBus)
    target_include_directories(${_t} PRIVATE ${CMAKE_CURRENT_SOURCE_DIR}/../bar/tests)
    target_compile_definitions(${_t} PRIVATE TAOS_DOCK_FIXTURES="${CMAKE_CURRENT_SOURCE_DIR}/tests/fixtures" TAOS_DBUS_DAEMON="dbus-daemon" TAOS_THEMES_DIR="${CMAKE_CURRENT_SOURCE_DIR}/../themes"
        TAOS_DOCK_ICONS="${CMAKE_CURRENT_SOURCE_DIR}/../../apps/icons" FAKE_AGENTS_PY="${TAOS_DOCK_NATIVE_DIR}/apps/agents/tests/fake_agents_controller.py")
    add_test(NAME ${_t} COMMAND ${_t})
    set_tests_properties(${_t} PROPERTIES ENVIRONMENT "QT_QPA_PLATFORM=offscreen;QT_QUICK_BACKEND=software;LC_ALL=C.UTF-8" TIMEOUT 200)
endforeach()

# The Agents app's words (Tone.qml) for the panel: the same file, not a copy.
foreach(_t taos-dock test_dockagents test_dockailimitspanel)
    qt_add_resources(${_t} ${_t}_agents_words PREFIX /taos/agents BASE ${TAOS_DOCK_NATIVE_DIR}/apps/agents
        FILES ${TAOS_DOCK_NATIVE_DIR}/apps/agents/qmldir ${TAOS_DOCK_NATIVE_DIR}/apps/agents/Tone.qml)
endforeach()
