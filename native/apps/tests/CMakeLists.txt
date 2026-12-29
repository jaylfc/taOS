# SPDX-License-Identifier: AGPL-3.0-or-later
find_package(Qt6 6.8 REQUIRED COMPONENTS Qml Quick QuickControls2 Test)
find_program(PYTHON3 python3 REQUIRED)

set(APPS_DIR ${CMAKE_CURRENT_SOURCE_DIR}/..)
set(FAKE_APPS_PY ${CMAKE_CURRENT_SOURCE_DIR}/fake_apps_controller.py)

function(taos_apps_test name)
  set(source ${ARGN})
  if(NOT source)
    set(source ${name}.cpp)
  endif()
  add_executable(${name} ${source})
  target_link_libraries(${name} PRIVATE taosqt Qt6::Test Qt6::Quick Qt6::QuickControls2 Qt6::Qml)
  target_include_directories(${name} PRIVATE ${APPS_DIR}/common)
  target_compile_definitions(${name} PRIVATE FAKE_APPS_PY="${FAKE_APPS_PY}")
  taos_apps_use_common(${name})
  # the apps' own QML, at the same resource prefix the real executables use
  qt_add_resources(${name} "${name}_notifications" PREFIX "/my.taos.notifications" BASE ${APPS_DIR}/notifications
    FILES ${APPS_DIR}/notifications/Main.qml ${APPS_DIR}/notifications/NotificationRow.qml
          ${APPS_DIR}/notifications/FilterMenu.qml ${APPS_DIR}/notifications/EarlierPage.qml)
  qt_add_resources(${name} "${name}_decisions" PREFIX "/my.taos.decisions" BASE ${APPS_DIR}/decisions
    FILES ${APPS_DIR}/decisions/Main.qml ${APPS_DIR}/decisions/OptionRow.qml ${APPS_DIR}/decisions/DecisionCard.qml
          ${APPS_DIR}/decisions/ArchiveCard.qml ${APPS_DIR}/decisions/RequestCards.qml ${APPS_DIR}/decisions/DecisionSide.qml)
  # a private runtime dir: the desktop session file of another app must not be touched
  add_test(NAME apps_${name} COMMAND ${CMAKE_COMMAND} -E env XDG_RUNTIME_DIR=${CMAKE_CURRENT_BINARY_DIR}/rt_${name}
           QT_QPA_PLATFORM=offscreen QT_QUICK_BACKEND=software $<TARGET_FILE:${name}>)
  set_tests_properties(apps_${name} PROPERTIES TIMEOUT 300)
endfunction()

foreach(t tst_apps_logic tst_apps_ui tst_apps_wide tst_apps_real tst_scrollbar tst_taosbutton tst_glyphs tst_kit tst_signinform tst_touch_kit tst_touch_apps tst_text_figures tst_apps_listdetail tst_decisions_look tst_apps_confirmsheet)
  taos_apps_test(${t})
endforeach()
taos_apps_test(tst_notifications_look)
# the shared parts of the look: their tests and the gallery
include(${APPS_DIR}/common/tests/CMakeLists.txt)
# the glyph test reads every app's source for the names it asks for
target_compile_definitions(tst_text_figures PRIVATE APPS_SRC_DIR="${APPS_DIR}")
target_compile_definitions(tst_glyphs PRIVATE APPS_SRC_DIR="${APPS_DIR}")
# the touch walk's own checks, among them that every folder with QML is on its list of apps
target_compile_definitions(tst_touch_kit PRIVATE APPS_SRC_DIR="${APPS_DIR}")
if(TARGET taos_survival_faces)
  target_compile_definitions(tst_touch_kit PRIVATE SURVIVAL_BUILT=1)
endif()

add_executable(taos-apps-seed-session seed_session.cpp)
target_link_libraries(taos-apps-seed-session PRIVATE taosqt)

# install-apps.sh discovers apps from desktop files (adding an app = add its folder).
add_test(NAME apps_registration COMMAND sh ${CMAKE_CURRENT_SOURCE_DIR}/test-app-registration.sh ${CMAKE_CURRENT_SOURCE_DIR}/../install-apps.sh ${CMAKE_CURRENT_SOURCE_DIR}/..)

# An upgrade over the separate Providers app: one launcher entry, nothing of the old app left once Models is there.
add_test(NAME apps_install_providers_upgrade COMMAND sh ${CMAKE_CURRENT_SOURCE_DIR}/test-install-providers-upgrade.sh ${CMAKE_CURRENT_SOURCE_DIR}/../install-apps.sh)
# install-apps.sh --runpath: an installed binary must not point into a build directory.
add_test(NAME install-apps-runpath COMMAND sh ${CMAKE_CURRENT_SOURCE_DIR}/test-install-runpath.sh ${CMAKE_CURRENT_SOURCE_DIR}/../install-apps.sh)
add_test(NAME set-runpath COMMAND sh ${CMAKE_CURRENT_SOURCE_DIR}/test-set-runpath.sh ${CMAKE_CURRENT_SOURCE_DIR}/../../set-runpath.cmake)
add_test(NAME retire-interim-signin COMMAND sh ${CMAKE_CURRENT_SOURCE_DIR}/test-retire-interim.sh ${CMAKE_CURRENT_SOURCE_DIR}/../../retire-interim-signin.sh)
add_test(NAME installer-rollback COMMAND sh ${CMAKE_CURRENT_SOURCE_DIR}/test-installer-rollback.sh ${CMAKE_CURRENT_SOURCE_DIR}/../..)
set_tests_properties(installer-rollback PROPERTIES TIMEOUT 240)
