# SPDX-License-Identifier: AGPL-3.0-or-later
remove_definitions(-DQT_NO_CAST_FROM_ASCII -DQT_NO_CAST_TO_ASCII)
set(SHELL_TESTS ${TAOS_SHELL_DIR})
function(taos_settings_test name)
  add_executable(${name} ${name}.cpp ${SHELL_TESTS}/bar/tests/fakeaudio.h)
  target_link_libraries(${name} PRIVATE settings_core taos_appgroups_ownerdir Qt6::Test Qt6::Quick Qt6::QuickControls2 Qt6::QuickShapes)
  target_include_directories(${name} PRIVATE ${SHELL_TESTS}/display/tests ${SHELL_TESTS}/bar/tests)
  find_program(TAOS_DBUS_DAEMON dbus-daemon)
  target_link_libraries(${name} PRIVATE Qt6::DBus)
  target_compile_definitions(${name} PRIVATE TAOS_DBUS_DAEMON="${TAOS_DBUS_DAEMON}" TAOS_DISPLAY_FIXTURES="${SHELL_TESTS}/display/tests/fixtures"
                             TAOS_SOUND_THEME_DIR="${SHELL_TESTS}/sounds/theme/taos"
                             SETTINGS_QML_DIR="${CMAKE_CURRENT_SOURCE_DIR}/../qml")
  taos_apps_use_common(${name})
  qt_add_resources(${name} "${name}_qml" PREFIX "/my.taos.settings" BASE ${SETTINGS_RES_BASE} FILES ${SETTINGS_QML_ABS})
endfunction()

taos_settings_test(tst_settings)
taos_settings_test(tst_dockpage)
add_test(NAME settings_dockpage COMMAND ${CMAKE_COMMAND} -E env QT_QPA_PLATFORM=offscreen $<TARGET_FILE:tst_dockpage>)
set_tests_properties(settings_dockpage PROPERTIES TIMEOUT 60)
taos_settings_test(tst_framesettings)
add_test(NAME settings_frame COMMAND ${CMAKE_COMMAND} -E env QT_QPA_PLATFORM=offscreen $<TARGET_FILE:tst_framesettings>)
set_tests_properties(settings_frame PROPERTIES TIMEOUT 60)
taos_settings_test(tst_defaultapps)
target_include_directories(tst_defaultapps PRIVATE ${SHELL_TESTS}/dock/src ${CMAKE_CURRENT_SOURCE_DIR}/../../tests)
target_compile_definitions(tst_defaultapps PRIVATE FAKE_APPS_PY="${CMAKE_CURRENT_SOURCE_DIR}/fake_gpu_controller.py")
add_test(NAME settings_defaultapps COMMAND ${CMAKE_COMMAND} -E env QT_QPA_PLATFORM=offscreen QT_QUICK_BACKEND=software $<TARGET_FILE:tst_defaultapps>)
set_tests_properties(settings_defaultapps PROPERTIES TIMEOUT 120)
taos_settings_test(tst_barsettings)
target_include_directories(tst_barsettings PRIVATE ${CMAKE_CURRENT_SOURCE_DIR}/../../tests)
target_compile_definitions(tst_barsettings PRIVATE FAKE_APPS_PY="${CMAKE_CURRENT_SOURCE_DIR}/fake_gpu_controller.py")
add_test(NAME settings_barsettings COMMAND ${CMAKE_COMMAND} -E env QT_QPA_PLATFORM=offscreen $<TARGET_FILE:tst_barsettings>)
set_tests_properties(settings_barsettings PROPERTIES TIMEOUT 60)
taos_settings_test(tst_power)
target_compile_definitions(tst_power PRIVATE TAOS_POWER_LIB="${CMAKE_CURRENT_SOURCE_DIR}/../../../kwin/power")
add_test(NAME settings_power COMMAND ${CMAKE_COMMAND} -E env QT_QPA_PLATFORM=offscreen $<TARGET_FILE:tst_power>)
set_tests_properties(settings_power PROPERTIES TIMEOUT 120)
add_test(NAME settings_logic COMMAND ${CMAKE_COMMAND} -E env QT_QPA_PLATFORM=offscreen QT_QUICK_BACKEND=software $<TARGET_FILE:tst_settings>)
set_tests_properties(settings_logic PROPERTIES TIMEOUT 300)

# Appearance > Lock screen: the same picture as the desktop, or the person's own.
taos_settings_test(tst_lockpicture)
target_include_directories(tst_lockpicture PRIVATE ${SHELL_TESTS}/common/tests ${CMAKE_CURRENT_SOURCE_DIR}/../../tests)
target_compile_definitions(tst_lockpicture PRIVATE FAKE_APPS_PY="${CMAKE_CURRENT_SOURCE_DIR}/fake_gpu_controller.py")
add_test(NAME settings_lockpicture COMMAND ${CMAKE_COMMAND} -E env QT_QPA_PLATFORM=offscreen QT_QUICK_BACKEND=software
         XDG_RUNTIME_DIR=${CMAKE_CURRENT_BINARY_DIR}/rt_lockpicture $<TARGET_FILE:tst_lockpicture>)
set_tests_properties(settings_lockpicture PROPERTIES TIMEOUT 120)

# Lock and screen, the page itself: controls after a save that was refused.
taos_settings_test(tst_lockpage)
add_test(NAME settings_power_page COMMAND ${CMAKE_COMMAND} -E env QT_QPA_PLATFORM=offscreen QT_QUICK_BACKEND=software
         XDG_RUNTIME_DIR=${CMAKE_CURRENT_BINARY_DIR}/rt_lock $<TARGET_FILE:tst_lockpage>)
set_tests_properties(settings_power_page PROPERTIES TIMEOUT 120)

# Lock and screen > Screensaver: the rows of this computer's account, the switches, and the states.
taos_settings_test(tst_saversettings)
target_include_directories(tst_saversettings PRIVATE ${CMAKE_CURRENT_SOURCE_DIR}/../../tests)
target_compile_definitions(tst_saversettings PRIVATE FAKE_APPS_PY="${CMAKE_CURRENT_SOURCE_DIR}/fake_saver_controller.py")
add_test(NAME settings_savers COMMAND ${CMAKE_COMMAND} -E env QT_QPA_PLATFORM=offscreen QT_QUICK_BACKEND=software
         XDG_RUNTIME_DIR=${CMAKE_CURRENT_BINARY_DIR}/rt_saver $<TARGET_FILE:tst_saversettings>)
set_tests_properties(settings_savers PROPERTIES TIMEOUT 120)

# Graphics cards & memory: rules on the GPU fixtures, the controller and taos-appgroups bindings, and the page.
taos_settings_test(tst_gpuplacementpage)
target_include_directories(tst_gpuplacementpage PRIVATE ${CMAKE_CURRENT_SOURCE_DIR}/../../tests)
target_compile_definitions(tst_gpuplacementpage PRIVATE GPU_FIXTURES="${CMAKE_CURRENT_SOURCE_DIR}/fixtures/gpu"
                           FAKE_APPS_PY="${CMAKE_CURRENT_SOURCE_DIR}/fake_gpu_controller.py"
                           FAKE_APPGROUPS="${CMAKE_CURRENT_SOURCE_DIR}/fake-taos-appgroups.sh")
add_test(NAME settings_gpuplacementpage COMMAND ${CMAKE_COMMAND} -E env QT_QPA_PLATFORM=offscreen QT_QUICK_BACKEND=software
         XDG_RUNTIME_DIR=${CMAKE_CURRENT_BINARY_DIR}/rt_gpu $<TARGET_FILE:tst_gpuplacementpage>)
set_tests_properties(settings_gpuplacementpage PROPERTIES TIMEOUT 300)

# Software update "Update everything" card: the plan against a fake controller.
taos_settings_test(tst_updateplan)
target_include_directories(tst_updateplan PRIVATE ${CMAKE_CURRENT_SOURCE_DIR}/../../tests)
target_compile_definitions(tst_updateplan PRIVATE FAKE_APPS_PY="${CMAKE_CURRENT_SOURCE_DIR}/fake_plan_controller.py")
add_test(NAME settings_updateplan COMMAND ${CMAKE_COMMAND} -E env QT_QPA_PLATFORM=offscreen QT_QUICK_BACKEND=software
         XDG_RUNTIME_DIR=${CMAKE_CURRENT_BINARY_DIR}/rt_updateplan $<TARGET_FILE:tst_updateplan>)
set_tests_properties(settings_updateplan PROPERTIES TIMEOUT 120)
# Its pictures: plan_shots <outdir>
taos_settings_test(plan_shots)
target_include_directories(plan_shots PRIVATE ${CMAKE_CURRENT_SOURCE_DIR}/../../tests)
target_compile_definitions(plan_shots PRIVATE FAKE_APPS_PY="${CMAKE_CURRENT_SOURCE_DIR}/fake_plan_controller.py")

# Settings > Controller against the fake controller.
taos_settings_test(tst_controllerpage)
target_include_directories(tst_controllerpage PRIVATE ${CMAKE_CURRENT_SOURCE_DIR}/../../tests)
target_compile_definitions(tst_controllerpage PRIVATE FAKE_APPS_PY="${CMAKE_CURRENT_SOURCE_DIR}/../../tests/fake_apps_controller.py")
add_test(NAME settings_controllerpage COMMAND ${CMAKE_COMMAND} -E env QT_QPA_PLATFORM=offscreen QT_QUICK_BACKEND=software
         XDG_RUNTIME_DIR=${CMAKE_CURRENT_BINARY_DIR}/rt_controller $<TARGET_FILE:tst_controllerpage>)
set_tests_properties(settings_controllerpage PROPERTIES TIMEOUT 200)

# Software update: the page's states and actions against a stand-in engine (never pkexec).
taos_settings_test(tst_updatepage)
add_test(NAME settings_updatepage COMMAND ${CMAKE_COMMAND} -E env QT_QPA_PLATFORM=offscreen QT_QUICK_BACKEND=software
         XDG_RUNTIME_DIR=${CMAKE_CURRENT_BINARY_DIR}/rt_update $<TARGET_FILE:tst_updatepage>)
set_tests_properties(settings_updatepage PROPERTIES TIMEOUT 100)
# Its pictures, with the normal (OpenGL) renderer: xvfb-run -a update_shots <outdir>
taos_settings_test(update_shots)
# Keyboard shortcuts on a phone: the /proc/bus/input/devices parser, then the page, search and jump.
taos_settings_test(tst_inputdevices)
add_test(NAME settings_inputdevices COMMAND $<TARGET_FILE:tst_inputdevices>)
set_tests_properties(settings_inputdevices PROPERTIES TIMEOUT 120)
taos_settings_test(tst_keyboardshortcuts)
target_include_directories(tst_keyboardshortcuts PRIVATE ${CMAKE_CURRENT_SOURCE_DIR}/../../tests)
target_compile_definitions(tst_keyboardshortcuts PRIVATE FAKE_APPS_PY="${CMAKE_CURRENT_SOURCE_DIR}/fake_gpu_controller.py")
add_test(NAME settings_keyboardshortcuts COMMAND ${CMAKE_COMMAND} -E env XDG_RUNTIME_DIR=${CMAKE_CURRENT_BINARY_DIR}/rt_keys
         $<TARGET_FILE:tst_keyboardshortcuts>)
set_tests_properties(settings_keyboardshortcuts PROPERTIES TIMEOUT 200)

# The new look: groups, keys, every setting on its page, previews, no QML warnings.
taos_settings_test(tst_newlook)
target_include_directories(tst_newlook PRIVATE ${CMAKE_CURRENT_SOURCE_DIR}/../../tests)
target_compile_definitions(tst_newlook PRIVATE FAKE_APPS_PY="${CMAKE_CURRENT_SOURCE_DIR}/fake_gpu_controller.py")
add_test(NAME settings_newlook COMMAND ${CMAKE_COMMAND} -E env XDG_RUNTIME_DIR=${CMAKE_CURRENT_BINARY_DIR}/rt_newlook
         $<TARGET_FILE:tst_newlook>)
set_tests_properties(settings_newlook PROPERTIES TIMEOUT 300)

# Renders every first-cut page against fake engines and temporary folders: settings-shots <outdir>
taos_settings_test(settings_shots)

# Graphics cards & memory screenshots on every GPU fixture: gpu_shots <outdir>
# Every page of the new look, dark and light, at a desktop's and a phone's size: look_shots <outdir>
taos_settings_test(look_shots)
target_include_directories(look_shots PRIVATE ${CMAKE_CURRENT_SOURCE_DIR}/../../tests)
target_compile_definitions(look_shots PRIVATE FAKE_APPS_PY="${CMAKE_CURRENT_SOURCE_DIR}/fake_gpu_controller.py"
                           FAKE_APPGROUPS="${CMAKE_CURRENT_SOURCE_DIR}/fake-taos-appgroups.sh")

taos_settings_test(gpu_shots)
target_include_directories(gpu_shots PRIVATE ${CMAKE_CURRENT_SOURCE_DIR}/../../tests)
target_compile_definitions(gpu_shots PRIVATE FAKE_APPS_PY="${CMAKE_CURRENT_SOURCE_DIR}/fake_gpu_controller.py"
                           FAKE_APPGROUPS="${CMAKE_CURRENT_SOURCE_DIR}/fake-taos-appgroups.sh")

# Settings > Network keeps no Wi-Fi password, against a scripted NetworkManager.
taos_settings_test(tst_networkpage)
target_include_directories(tst_networkpage PRIVATE ${CMAKE_CURRENT_SOURCE_DIR}/../../tests)
target_compile_definitions(tst_networkpage PRIVATE FAKE_APPS_PY="${CMAKE_CURRENT_SOURCE_DIR}/../../tests/fake_apps_controller.py")
add_test(NAME settings_networkpage COMMAND ${CMAKE_COMMAND} -E env QT_QPA_PLATFORM=offscreen QT_QUICK_BACKEND=software
         XDG_RUNTIME_DIR=${CMAKE_CURRENT_BINARY_DIR}/rt_network $<TARGET_FILE:tst_networkpage>)
set_tests_properties(settings_networkpage PROPERTIES TIMEOUT 200)

# Every pressable has a 44 px touch reach on a phone (../../tests/touchwalk.h).
taos_settings_test(tst_settings_touch)
target_include_directories(tst_settings_touch PRIVATE ${CMAKE_CURRENT_SOURCE_DIR}/../../tests)
target_compile_definitions(tst_settings_touch PRIVATE FAKE_APPS_PY="${CMAKE_CURRENT_SOURCE_DIR}/fake_gpu_controller.py"
                           FAKE_APPGROUPS="${CMAKE_CURRENT_SOURCE_DIR}/fake-taos-appgroups.sh")
add_test(NAME settings_touch COMMAND ${CMAKE_COMMAND} -E env XDG_RUNTIME_DIR=${CMAKE_CURRENT_BINARY_DIR}/rt_touch
         $<TARGET_FILE:tst_settings_touch>)
set_tests_properties(settings_touch PROPERTIES TIMEOUT 300)
