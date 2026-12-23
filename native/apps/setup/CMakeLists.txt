# SPDX-License-Identifier: AGPL-3.0-or-later
# taOS Setup: the first-run wizard (first-run setup slice 1). The Qt app (desktop
# and phone layouts) plus a text fallback (taos-setup --tui) for machines with no
# display, both over the controller's /api/setup/first-run/... routes
# (tinyagentos/routes/first_run.py).
find_package(Qt6 6.8 REQUIRED COMPONENTS Qml Quick QuickControls2 Test)

set(SETUP_QML_DIR ${CMAKE_CURRENT_SOURCE_DIR}/qml)
set(SETUP_QML Main.qml WelcomePage.qml SetupPage.qml JoinPage.qml AccountPage.qml DonePage.qml
              StepRail.qml StepRow.qml RoleCard.qml Btn.qml
              TaosMark.qml NewTaosMark.qml JoinMark.qml Txt.qml)

# The app: a custom main (src/main.cpp) dispatches --tui to the text wizard
# (src/taos-setup-tui.cpp) and otherwise runs the QML app. The QML is embedded at
# qrc:/my.taos.setup/ so the generated entry point's URL resolves.
taos_add_native_app(
  APP_ID my.taos.setup
  DISPLAY_NAME "taOS Setup"
  COMMENT "Set up this machine: what it is, who owns it, where it connects"
  SOURCES src/main.cpp src/taos-setup-tui.cpp
  LIBS Qt6::Quick Qt6::QuickControls2 Qt6::Qml)
set(_setup_qml_abs)
foreach(_f ${SETUP_QML})
  list(APPEND _setup_qml_abs ${SETUP_QML_DIR}/${_f})
endforeach()
qt_add_resources(taos-setup "taos-setup_qml" PREFIX "/my.taos.setup" BASE ${SETUP_QML_DIR}
    FILES ${_setup_qml_abs})
taos_apps_use_common(taos-setup)
# The QML dir and file list, for the test that loads the app offscreen.
set(TAOS_SETUP_QML_DIR ${SETUP_QML_DIR} PARENT_SCOPE)
set(TAOS_SETUP_QML ${SETUP_QML} PARENT_SCOPE)

# ---- tests: every page renders offscreen and grabs it (the PR shots come from here)
add_executable(tst_setup tests/tst_setup.cpp)
target_link_libraries(tst_setup PRIVATE taosqt Qt6::Test Qt6::Quick Qt6::QuickControls2 Qt6::Qml)
taos_apps_use_common(tst_setup)
set(_tst_setup_qml_abs)
foreach(_f ${SETUP_QML})
  list(APPEND _tst_setup_qml_abs ${SETUP_QML_DIR}/${_f})
endforeach()
qt_add_resources(tst_setup "tst_setup_qml" PREFIX "/my.taos.setup" BASE ${SETUP_QML_DIR}
    FILES ${_tst_setup_qml_abs})
add_test(NAME setup_logic COMMAND ${CMAKE_COMMAND} -E env
    XDG_RUNTIME_DIR=${CMAKE_CURRENT_BINARY_DIR}/rt_tst_setup
    QT_QPA_PLATFORM=offscreen QT_QUICK_BACKEND=software $<TARGET_FILE:tst_setup>)
set_tests_properties(setup_logic PROPERTIES TIMEOUT 300)
# The password on the account step: gone once handed over, and the step still works when done again.
add_executable(tst_account tests/tst_account.cpp)
target_link_libraries(tst_account PRIVATE taosqt Qt6::Test Qt6::Quick Qt6::QuickControls2 Qt6::Qml Qt6::Network)
taos_apps_use_common(tst_account)
qt_add_resources(tst_account "tst_account_qml" PREFIX "/my.taos.setup" BASE ${SETUP_QML_DIR}
    FILES ${_tst_setup_qml_abs})
add_test(NAME setup_account COMMAND ${CMAKE_COMMAND} -E env
    XDG_RUNTIME_DIR=${CMAKE_CURRENT_BINARY_DIR}/rt_tst_account
    QT_QPA_PLATFORM=offscreen QT_QUICK_BACKEND=software $<TARGET_FILE:tst_account>)
set_tests_properties(setup_account PROPERTIES TIMEOUT 200)

# every pressable has a 44 px touch reach on a phone (../tests/touchwalk.h)
add_executable(tst_setup_touch tests/tst_setup_touch.cpp)
target_link_libraries(tst_setup_touch PRIVATE taosqt Qt6::Test Qt6::Quick Qt6::QuickControls2 Qt6::Qml)
target_include_directories(tst_setup_touch PRIVATE ${CMAKE_CURRENT_SOURCE_DIR}/../tests)
taos_apps_use_common(tst_setup_touch)
qt_add_resources(tst_setup_touch "tst_setup_touch_qml" PREFIX "/my.taos.setup" BASE ${SETUP_QML_DIR}
    FILES ${_tst_setup_qml_abs})
add_test(NAME setup_touch COMMAND ${CMAKE_COMMAND} -E env
    XDG_RUNTIME_DIR=${CMAKE_CURRENT_BINARY_DIR}/rt_touch $<TARGET_FILE:tst_setup_touch>)
set_tests_properties(setup_touch PROPERTIES TIMEOUT 300)
