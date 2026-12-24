# SPDX-License-Identifier: AGPL-3.0-or-later
find_package(Qt6 6.8 REQUIRED COMPONENTS Qml Quick QuickControls2 Gui Test)

# The pure logic: no Qt Quick, linked into the engine, the app and the tests.
add_library(taos_projects_logic OBJECT src/boardlogic.cpp src/boardlogic.h ../messages/chatlogic.cpp ../messages/chatlogic.h)
target_include_directories(taos_projects_logic PUBLIC ${CMAKE_CURRENT_SOURCE_DIR}/src ${CMAKE_CURRENT_SOURCE_DIR}/../messages)
target_link_libraries(taos_projects_logic PUBLIC Qt6::Core)
set_target_properties(taos_projects_logic PROPERTIES POSITION_INDEPENDENT_CODE ON)

add_executable(tst_projects_logic tests/tst_projects_logic.cpp)
target_link_libraries(tst_projects_logic PRIVATE taos_projects_logic Qt6::Test Qt6::Core)
add_test(NAME apps_tst_projects_logic COMMAND tst_projects_logic)
set_tests_properties(apps_tst_projects_logic PROPERTIES TIMEOUT 120)

# ---- the tabs: one folder each --------------------------------------------------------------------
# A tab's <tab>/tab.cmake appends its QML to PROJECTS_QML and its C++ to PROJECTS_TAB_SOURCES (full paths:
# ${CMAKE_CURRENT_LIST_DIR}/src/...), and names its test with taos_projects_tab_test(<name> <source>).
# A tab card therefore never edits this file.
set(PROJECTS_QML Main.qml DesktopLayout.qml PhoneLayout.qml Sidebar.qml Toolbar.qml FilterPanel.qml Board.qml Lanes.qml
    BoardTile.qml AttentionStrip.qml StateCard.qml CardInspector.qml NewCard.qml JumpPalette.qml TrayPanel.qml
    MembersPanel.qml MembersList.qml InviteForm.qml InviteResult.qml TabStrip.qml TabRegistry.qml
    ProjectSheet.qml)
set(PROJECTS_TAB_SOURCES)
# tst_projects_<name>, run as apps_tst_projects_<name>, with the app's QML. <source> is relative to the caller.
# The target is made below, once every tab has added its files.
function(taos_projects_tab_test name source)
  get_filename_component(_src ${source} ABSOLUTE BASE_DIR ${CMAKE_CURRENT_LIST_DIR})
  set_property(GLOBAL APPEND PROPERTY TAOS_PROJECTS_TESTS ${name})
  set_property(GLOBAL PROPERTY TAOS_PROJECTS_TEST_${name} ${_src})
endfunction()
set(PROJECTS_TABS overview messages files canvas lists notes routines decisions activity timeline members settings)
# The folders with a tab.cmake: the tabs, and `create` (the new project form, which is not a tab).
set(PROJECTS_PARTS ${PROJECTS_TABS} create)
foreach(part ${PROJECTS_PARTS})
  include(${part}/tab.cmake)
endforeach()
taos_projects_tab_test(shell tests/tst_projects_shell.cpp)
taos_projects_tab_test(touch tests/tst_projects_touch.cpp)

# The engine, its models and the read cache, linked into the app and into the tests.
add_library(taos_projects_engine OBJECT src/boardmodels.cpp src/boardmodels.h src/boardcache.cpp src/boardcache.h
            src/boardengine.cpp src/boardengine.h src/membersengine.cpp src/membersengine.h
            src/projectcontext.cpp src/projectcontext.h ${PROJECTS_TAB_SOURCES})
target_include_directories(taos_projects_engine PUBLIC ${CMAKE_CURRENT_SOURCE_DIR}/src)
foreach(part ${PROJECTS_PARTS})
  if(IS_DIRECTORY ${CMAKE_CURRENT_SOURCE_DIR}/${part}/src)
    target_include_directories(taos_projects_engine PUBLIC ${CMAKE_CURRENT_SOURCE_DIR}/${part}/src)
  endif()
endforeach()
target_link_libraries(taos_projects_engine PUBLIC taos_projects_logic taosqt Qt6::Core Qt6::Gui Qt6::Qml)
set_target_properties(taos_projects_engine PROPERTIES POSITION_INDEPENDENT_CODE ON)

# The engine against the fake controller.
add_executable(tst_projects_engine tests/tst_projects_engine.cpp)
target_link_libraries(tst_projects_engine PRIVATE taos_projects_engine taos_projects_logic taosqt Qt6::Test Qt6::Quick Qt6::QuickControls2 Qt6::Qml)
target_include_directories(tst_projects_engine PRIVATE ${CMAKE_CURRENT_SOURCE_DIR}/../tests)
target_compile_definitions(tst_projects_engine PRIVATE FAKE_APPS_PY="${CMAKE_CURRENT_SOURCE_DIR}/tests/fake_projects_controller.py")
taos_apps_use_common(tst_projects_engine)
add_test(NAME apps_tst_projects_engine COMMAND ${CMAKE_COMMAND} -E env XDG_RUNTIME_DIR=${CMAKE_CURRENT_BINARY_DIR}/rt_engine
         QT_QPA_PLATFORM=offscreen QT_QUICK_BACKEND=software $<TARGET_FILE:tst_projects_engine>)
set_tests_properties(apps_tst_projects_engine PROPERTIES TIMEOUT 300)

# ---- the app -------------------------------------------------------------------------------------
taos_add_native_app(
  APP_ID my.taos.projects
  DISPLAY_NAME "Projects"
  COMMENT "The live board of your team's work"
  CATEGORIES Office ProjectManagement
  QML_MAIN Main.qml
  QML_FILES ${PROJECTS_QML}
  LIBS Qt6::Quick Qt6::QuickControls2)
taos_apps_use_common(taos-projects)
target_link_libraries(taos-projects PRIVATE taos_projects_engine taos_projects_logic)

# ---- UI tests: the app's QML in an offscreen engine ----------------------------------------------
add_executable(tst_projects_ui tests/tst_projects_ui.cpp)
target_link_libraries(tst_projects_ui PRIVATE taos_projects_engine taos_projects_logic taosqt Qt6::Test Qt6::Quick Qt6::QuickControls2 Qt6::Qml)
target_include_directories(tst_projects_ui PRIVATE ${CMAKE_CURRENT_SOURCE_DIR}/../tests)
target_compile_definitions(tst_projects_ui PRIVATE FAKE_APPS_PY="${CMAKE_CURRENT_SOURCE_DIR}/tests/fake_projects_controller.py"
                           PROJECTS_SRC_DIR="${CMAKE_CURRENT_SOURCE_DIR}" COMMON_QML_DIR="${CMAKE_CURRENT_SOURCE_DIR}/../common/qml/Taos/Apps")
taos_apps_use_common(tst_projects_ui)
set(_abs)
foreach(f ${PROJECTS_QML})
  list(APPEND _abs ${CMAKE_CURRENT_SOURCE_DIR}/${f})
endforeach()
qt_add_resources(tst_projects_ui "tst_projects_ui_qml" PREFIX "/my.taos.projects" BASE ${CMAKE_CURRENT_SOURCE_DIR} FILES ${_abs})
add_test(NAME apps_tst_projects_ui COMMAND ${CMAKE_COMMAND} -E env XDG_RUNTIME_DIR=${CMAKE_CURRENT_BINARY_DIR}/rt_ui
         QT_QPA_PLATFORM=offscreen QT_QUICK_BACKEND=software $<TARGET_FILE:tst_projects_ui>)
set_tests_properties(apps_tst_projects_ui PROPERTIES TIMEOUT 600)

# ---- the Members panel: the app's QML against the fake controller's members and invite routes ----
add_executable(tst_projects_members tests/tst_projects_members.cpp)
target_link_libraries(tst_projects_members PRIVATE taos_projects_engine taos_projects_logic taosqt Qt6::Test Qt6::Quick Qt6::QuickControls2 Qt6::Qml)
target_include_directories(tst_projects_members PRIVATE ${CMAKE_CURRENT_SOURCE_DIR}/../tests)
target_compile_definitions(tst_projects_members PRIVATE FAKE_APPS_PY="${CMAKE_CURRENT_SOURCE_DIR}/tests/fake_projects_controller.py")
taos_apps_use_common(tst_projects_members)
qt_add_resources(tst_projects_members "tst_projects_members_qml" PREFIX "/my.taos.projects" BASE ${CMAKE_CURRENT_SOURCE_DIR} FILES ${_abs})
add_test(NAME apps_tst_projects_members COMMAND ${CMAKE_COMMAND} -E env XDG_RUNTIME_DIR=${CMAKE_CURRENT_BINARY_DIR}/rt_members
         QT_QPA_PLATFORM=offscreen QT_QUICK_BACKEND=software $<TARGET_FILE:tst_projects_members>)
set_tests_properties(apps_tst_projects_members PROPERTIES TIMEOUT 300)

# ---- the shell and tab tests ----------------------------------------------------------------------
get_property(_tests GLOBAL PROPERTY TAOS_PROJECTS_TESTS)
foreach(name ${_tests})
  get_property(_src GLOBAL PROPERTY TAOS_PROJECTS_TEST_${name})
  add_executable(tst_projects_${name} ${_src})
  target_link_libraries(tst_projects_${name} PRIVATE taos_projects_engine taos_projects_logic taosqt Qt6::Test Qt6::Quick Qt6::QuickControls2 Qt6::Qml)
  target_include_directories(tst_projects_${name} PRIVATE ${CMAKE_CURRENT_SOURCE_DIR}/../tests)
  target_compile_definitions(tst_projects_${name} PRIVATE FAKE_APPS_PY="${CMAKE_CURRENT_SOURCE_DIR}/tests/fake_projects_controller.py"
                            FAKE_ACT_PY="${CMAKE_CURRENT_SOURCE_DIR}/tests/fake_activity.py")
  taos_apps_use_common(tst_projects_${name})
  qt_add_resources(tst_projects_${name} "tst_projects_${name}_qml" PREFIX "/my.taos.projects" BASE ${CMAKE_CURRENT_SOURCE_DIR} FILES ${_abs})
  if(name STREQUAL touch)
    continue()
  endif()
  add_test(NAME apps_tst_projects_${name} COMMAND ${CMAKE_COMMAND} -E env XDG_RUNTIME_DIR=${CMAKE_CURRENT_BINARY_DIR}/rt_${name}
           QT_QPA_PLATFORM=offscreen QT_QUICK_BACKEND=software $<TARGET_FILE:tst_projects_${name}>)
  set_tests_properties(apps_tst_projects_${name} PROPERTIES TIMEOUT 600)
endforeach()

# The Activity tab test loads ActivityTab.qml, which imports Taos.Apps / Taos.Style
# from the source tree and instantiates ActivityEngine (registered Taos.Projects 1.0).
target_compile_definitions(tst_projects_activity PRIVATE
  TAOS_APPS_QML_DIR="${CMAKE_CURRENT_SOURCE_DIR}/../common/qml"
  TAOS_QT_STYLE_DIR="${CMAKE_CURRENT_SOURCE_DIR}/../../qt/style")
# The touch walk takes too long for one entry, so its one program runs as two, over separate functions. A new
# function goes into one of these lists; apps_tst_projects_touch_split fails until it does. signed_out ends the
# session, so it stays last.
set(_touch_cards board card nothingUnderTheCardSheetTakesAPress card_edit card_typed card_links)
set(_touch_sheets popups new_card_reaches_apart filter_chips_hold_their_text invite card_menu search other_projects
    tabs new_card_typed signed_out)
foreach(half cards sheets)
  add_test(NAME apps_tst_projects_${half}_touch COMMAND ${CMAKE_COMMAND} -E env XDG_RUNTIME_DIR=${CMAKE_CURRENT_BINARY_DIR}/rt_touch_${half}
           QT_QPA_PLATFORM=offscreen QT_QUICK_BACKEND=software $<TARGET_FILE:tst_projects_touch> ${_touch_${half}})
  set_tests_properties(apps_tst_projects_${half}_touch PROPERTIES TIMEOUT 600)
endforeach()
add_test(NAME apps_tst_projects_touch_split COMMAND ${CMAKE_COMMAND} -DPROGRAM=$<TARGET_FILE:tst_projects_touch>
         "-DNAMES=${_touch_cards};${_touch_sheets}" -P ${CMAKE_CURRENT_SOURCE_DIR}/tests/check_split.cmake)
set_tests_properties(apps_tst_projects_touch_split PROPERTIES TIMEOUT 60)
