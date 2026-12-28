# SPDX-License-Identifier: AGPL-3.0-or-later
set(FAKE_BASE_PY ${CMAKE_CURRENT_SOURCE_DIR}/../../../testing/fake_controller.py)

add_executable(activity-signin signin_tool.cpp)
target_link_libraries(activity-signin PRIVATE taosqt Qt6::Core)

function(activity_test name)
  add_executable(${name} ${name}.cpp)
  target_link_libraries(${name} PRIVATE activity_core Qt6::Test)
  target_compile_definitions(${name} PRIVATE
    FAKE_BASE_PY="${FAKE_BASE_PY}" FAKE_ACT_PY="${CMAKE_CURRENT_SOURCE_DIR}/fake_activity.py"
    FAKE_PASSWORD_TEXT=u"hunter2-secret-pw"_s)
  add_test(NAME activity-${name} COMMAND ${name})
  set_tests_properties(activity-${name} PROPERTIES TIMEOUT 240 ENVIRONMENT "QT_QPA_PLATFORM=offscreen")
endfunction()

activity_test(tst_fmt)
activity_test(tst_engine)
activity_test(tst_signin)
target_link_libraries(tst_signin PRIVATE Qt6::Quick)
target_compile_definitions(tst_signin PRIVATE ACTIVITY_QML_DIR="${CMAKE_CURRENT_SOURCE_DIR}/../qml")

add_executable(tst_activity_real tst_activity_real.cpp)
target_link_libraries(tst_activity_real PRIVATE activity_core Qt6::Test)
add_test(NAME activity-real COMMAND tst_activity_real)
set_tests_properties(activity-real PROPERTIES TIMEOUT 240 ENVIRONMENT "QT_QPA_PLATFORM=offscreen")

add_executable(activity-shots shots.cpp)
target_link_libraries(activity-shots PRIVATE activity_core taos_common Qt6::Quick Qt6::Gui)
target_include_directories(activity-shots PRIVATE ${TAOS_QT_DIR}/../shell/common)

# Every pressable has a 44 px touch reach on a phone (../../tests/touchwalk.h). Activity does not ship the kit: the
# test carries it for the walk's controls and for Look, which says what a phone is.
add_executable(tst_activity_touch tst_activity_touch.cpp)
target_link_libraries(tst_activity_touch PRIVATE activity_core taos_common Qt6::Test Qt6::Quick Qt6::QuickControls2)
target_include_directories(tst_activity_touch PRIVATE ${TAOS_QT_DIR}/../shell/common ${CMAKE_CURRENT_SOURCE_DIR}/../../tests)
target_compile_definitions(tst_activity_touch PRIVATE
  FAKE_BASE_PY="${FAKE_BASE_PY}" FAKE_ACT_PY="${CMAKE_CURRENT_SOURCE_DIR}/fake_activity.py"
  ACTIVITY_QML_DIR="${CMAKE_CURRENT_SOURCE_DIR}/../qml")
set(KIT_DIR ${CMAKE_CURRENT_SOURCE_DIR}/../../common/qml)
file(GLOB KIT_QML CONFIGURE_DEPENDS ${KIT_DIR}/Taos/Apps/*)
qt_add_resources(tst_activity_touch "tst_activity_touch_kit" PREFIX "/taos/qml" BASE ${KIT_DIR} FILES ${KIT_QML})
add_test(NAME activity-touch COMMAND tst_activity_touch)
set_tests_properties(activity-touch PROPERTIES TIMEOUT 300 ENVIRONMENT
  "XDG_RUNTIME_DIR=${CMAKE_CURRENT_BINARY_DIR}/rt_touch;XDG_CONFIG_HOME=${CMAKE_CURRENT_BINARY_DIR}/rt_touch/config")

# The page itself: side rows, meter lines, pages and the phone layout, against the fake controller.
add_executable(tst_activity_page tst_activity_page.cpp)
target_link_libraries(tst_activity_page PRIVATE activity_core taos_common Qt6::Test Qt6::Quick Qt6::QuickControls2)
target_include_directories(tst_activity_page PRIVATE ${TAOS_QT_DIR}/../shell/common)
target_compile_definitions(tst_activity_page PRIVATE
  FAKE_BASE_PY="${FAKE_BASE_PY}" FAKE_ACT_PY="${CMAKE_CURRENT_SOURCE_DIR}/fake_activity.py"
  ACTIVITY_QML_DIR="${CMAKE_CURRENT_SOURCE_DIR}/../qml")
qt_add_resources(tst_activity_page "tst_activity_page_kit" PREFIX "/taos/qml" BASE ${KIT_DIR} FILES ${KIT_QML})
add_test(NAME activity-page COMMAND tst_activity_page)
set_tests_properties(activity-page PROPERTIES TIMEOUT 300 ENVIRONMENT
  "QT_QPA_PLATFORM=offscreen;QT_QUICK_BACKEND=software;XDG_RUNTIME_DIR=${CMAKE_CURRENT_BINARY_DIR}/rt_page;XDG_CONFIG_HOME=${CMAKE_CURRENT_BINARY_DIR}/rt_page/config")
