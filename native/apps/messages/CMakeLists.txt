# SPDX-License-Identifier: AGPL-3.0-or-later
find_package(Qt6 6.8 REQUIRED COMPONENTS Qml Quick QuickControls2 Gui)

set(MESSAGES_QML Main.qml ChannelList.qml ChatRowMenu.qml AgentInfoSheet.qml PinsSheet.qml Conversation.qml MessageRow.qml MessageParts.qml MessageActionSheet.qml SearchBar.qml Composer.qml Switcher.qml MIcon.qml MEmpty.qml)
set(MESSAGES_CPP chatlogic.cpp chatlogic.h chatmodels.cpp chatmodels.h chatengine.cpp chatengine.h
    chatactions.cpp messageactions.cpp messagesearch.cpp chathistory.cpp chatpeople.cpp messagemerge.cpp messages4.cpp)

# The engine and its models, linked into the app and into the tests.
add_library(taos_messages_engine OBJECT ${MESSAGES_CPP})
target_include_directories(taos_messages_engine PUBLIC ${CMAKE_CURRENT_SOURCE_DIR})
target_link_libraries(taos_messages_engine PUBLIC taosqt taos_applaunch Qt6::Core Qt6::Gui Qt6::Qml)
set_target_properties(taos_messages_engine PROPERTIES POSITION_INDEPENDENT_CODE ON)

taos_add_native_app(
  APP_ID my.taos.messages
  DISPLAY_NAME "Messages"
  COMMENT "Chat with your agents and channels"
  CATEGORIES Network InstantMessaging
  QML_MAIN Main.qml
  QML_FILES ChannelList.qml ChatRowMenu.qml AgentInfoSheet.qml PinsSheet.qml Conversation.qml MessageRow.qml MessageParts.qml MessageActionSheet.qml SearchBar.qml Composer.qml Switcher.qml MIcon.qml MEmpty.qml
  LIBS Qt6::Quick Qt6::QuickControls2)
taos_apps_use_common(taos-messages)
target_link_libraries(taos-messages PRIVATE taos_messages_engine)
set(TAOS_MESSAGES_QML ${MESSAGES_QML} PARENT_SCOPE)

# ---- tests -------------------------------------------------------------------------------------
find_package(Qt6 6.8 REQUIRED COMPONENTS Test)
add_executable(tst_messages tests/tst_messages.cpp)
target_link_libraries(tst_messages PRIVATE taos_messages_engine taosqt Qt6::Test Qt6::Quick Qt6::QuickControls2 Qt6::Qml)
target_include_directories(tst_messages PRIVATE ${CMAKE_CURRENT_SOURCE_DIR} ${CMAKE_CURRENT_SOURCE_DIR}/../tests)
target_compile_definitions(tst_messages PRIVATE FAKE_APPS_PY="${CMAKE_CURRENT_SOURCE_DIR}/tests/fake_chat_controller.py")
taos_apps_use_common(tst_messages)
set(_abs)
foreach(f ${MESSAGES_QML})
  list(APPEND _abs ${CMAKE_CURRENT_SOURCE_DIR}/${f})
endforeach()
qt_add_resources(tst_messages "tst_messages_qml" PREFIX "/my.taos.messages" BASE ${CMAKE_CURRENT_SOURCE_DIR} FILES ${_abs})
add_test(NAME apps_tst_messages COMMAND ${CMAKE_COMMAND} -E env XDG_RUNTIME_DIR=${CMAKE_CURRENT_BINARY_DIR}/rt_messages
         XDG_CONFIG_HOME=${CMAKE_CURRENT_BINARY_DIR}/cfg_messages
         QT_QPA_PLATFORM=offscreen QT_QUICK_BACKEND=software $<TARGET_FILE:tst_messages>)
set_tests_properties(apps_tst_messages PROPERTIES TIMEOUT 300)

# Paging and reload overlaps, kept apart from the large tst_messages.cpp.
add_executable(tst_history tests/tst_history.cpp)
target_link_libraries(tst_history PRIVATE taos_messages_engine taosqt Qt6::Test Qt6::Quick)
target_include_directories(tst_history PRIVATE ${CMAKE_CURRENT_SOURCE_DIR} ${CMAKE_CURRENT_SOURCE_DIR}/../tests)
target_compile_definitions(tst_history PRIVATE FAKE_APPS_PY="${CMAKE_CURRENT_SOURCE_DIR}/tests/fake_chat_controller.py")
taos_apps_use_common(tst_history)
add_test(NAME apps_tst_history COMMAND ${CMAKE_COMMAND} -E env XDG_RUNTIME_DIR=${CMAKE_CURRENT_BINARY_DIR}/rt_history
         XDG_CONFIG_HOME=${CMAKE_CURRENT_BINARY_DIR}/cfg_history
         QT_QPA_PLATFORM=offscreen QT_QUICK_BACKEND=software $<TARGET_FILE:tst_history>)
set_tests_properties(apps_tst_history PROPERTIES TIMEOUT 300)

# The side column look: the list itself.
add_executable(tst_side_look tests/tst_side_look.cpp)
target_link_libraries(tst_side_look PRIVATE taos_messages_engine taosqt Qt6::Test Qt6::Quick Qt6::QuickControls2 Qt6::Qml)
target_include_directories(tst_side_look PRIVATE ${CMAKE_CURRENT_SOURCE_DIR} ${CMAKE_CURRENT_SOURCE_DIR}/../tests)
target_compile_definitions(tst_side_look PRIVATE FAKE_APPS_PY="${CMAKE_CURRENT_SOURCE_DIR}/tests/fake_chat_controller.py")
taos_apps_use_common(tst_side_look)
qt_add_resources(tst_side_look "tst_side_look_qml" PREFIX "/my.taos.messages" BASE ${CMAKE_CURRENT_SOURCE_DIR} FILES ${_abs})
add_test(NAME apps_tst_side_look COMMAND ${CMAKE_COMMAND} -E env XDG_RUNTIME_DIR=${CMAKE_CURRENT_BINARY_DIR}/rt_side_look
         XDG_CONFIG_HOME=${CMAKE_CURRENT_BINARY_DIR}/cfg_side_look
         QT_QPA_PLATFORM=offscreen QT_QUICK_BACKEND=software $<TARGET_FILE:tst_side_look>)
set_tests_properties(apps_tst_side_look PROPERTIES TIMEOUT 300)

# What lands while a page is on its way, and what a dropped socket missed.
add_executable(tst_inflight tests/tst_inflight.cpp)
target_link_libraries(tst_inflight PRIVATE taos_messages_engine taosqt Qt6::Test Qt6::Quick)
target_include_directories(tst_inflight PRIVATE ${CMAKE_CURRENT_SOURCE_DIR} ${CMAKE_CURRENT_SOURCE_DIR}/../tests)
target_compile_definitions(tst_inflight PRIVATE FAKE_APPS_PY="${CMAKE_CURRENT_SOURCE_DIR}/tests/fake_chat_controller.py")
taos_apps_use_common(tst_inflight)
add_test(NAME apps_tst_inflight COMMAND ${CMAKE_COMMAND} -E env XDG_RUNTIME_DIR=${CMAKE_CURRENT_BINARY_DIR}/rt_inflight
         XDG_CONFIG_HOME=${CMAKE_CURRENT_BINARY_DIR}/cfg_inflight
         QT_QPA_PLATFORM=offscreen QT_QUICK_BACKEND=software $<TARGET_FILE:tst_inflight>)
set_tests_properties(apps_tst_inflight PROPERTIES TIMEOUT 300)

# The message bubbles: places, widths, heads, tables, copy, on the loaded page.
add_executable(tst_bubble_look tests/tst_bubble_look.cpp)
target_link_libraries(tst_bubble_look PRIVATE taos_messages_engine taosqt Qt6::Test Qt6::Quick Qt6::QuickControls2 Qt6::Qml)
target_include_directories(tst_bubble_look PRIVATE ${CMAKE_CURRENT_SOURCE_DIR} ${CMAKE_CURRENT_SOURCE_DIR}/../tests)
target_compile_definitions(tst_bubble_look PRIVATE FAKE_APPS_PY="${CMAKE_CURRENT_SOURCE_DIR}/tests/fake_chat_controller.py")
taos_apps_use_common(tst_bubble_look)
qt_add_resources(tst_bubble_look "tst_bubble_look_qml" PREFIX "/my.taos.messages" BASE ${CMAKE_CURRENT_SOURCE_DIR} FILES ${_abs})
add_test(NAME apps_tst_bubble_look COMMAND ${CMAKE_COMMAND} -E env XDG_RUNTIME_DIR=${CMAKE_CURRENT_BINARY_DIR}/rt_tst_bubble_look
         XDG_CONFIG_HOME=${CMAKE_CURRENT_BINARY_DIR}/cfg_tst_bubble_look
         QT_QPA_PLATFORM=offscreen QT_QUICK_BACKEND=software $<TARGET_FILE:tst_bubble_look>)
set_tests_properties(apps_tst_bubble_look PROPERTIES TIMEOUT 300)

# Where the reader is after a reload: the QML app, apart from tst_messages.cpp.
add_executable(tst_scroll tests/tst_scroll.cpp)
target_link_libraries(tst_scroll PRIVATE taos_messages_engine taosqt Qt6::Test Qt6::Quick Qt6::QuickControls2 Qt6::Qml)
target_include_directories(tst_scroll PRIVATE ${CMAKE_CURRENT_SOURCE_DIR} ${CMAKE_CURRENT_SOURCE_DIR}/../tests)
target_compile_definitions(tst_scroll PRIVATE FAKE_APPS_PY="${CMAKE_CURRENT_SOURCE_DIR}/tests/fake_chat_controller.py")
taos_apps_use_common(tst_scroll)
qt_add_resources(tst_scroll "tst_scroll_qml" PREFIX "/my.taos.messages" BASE ${CMAKE_CURRENT_SOURCE_DIR} FILES ${_abs})
add_test(NAME apps_tst_scroll COMMAND ${CMAKE_COMMAND} -E env XDG_RUNTIME_DIR=${CMAKE_CURRENT_BINARY_DIR}/rt_scroll
         XDG_CONFIG_HOME=${CMAKE_CURRENT_BINARY_DIR}/cfg_scroll
         QT_QPA_PLATFORM=offscreen QT_QUICK_BACKEND=software $<TARGET_FILE:tst_scroll>)
set_tests_properties(apps_tst_scroll PROPERTIES TIMEOUT 300)

add_executable(tst_messages_touch tests/tst_messages_touch.cpp)
target_link_libraries(tst_messages_touch PRIVATE taos_messages_engine taosqt Qt6::Test Qt6::Quick Qt6::QuickControls2 Qt6::Qml)
target_include_directories(tst_messages_touch PRIVATE ${CMAKE_CURRENT_SOURCE_DIR} ${CMAKE_CURRENT_SOURCE_DIR}/../tests)
target_compile_definitions(tst_messages_touch PRIVATE FAKE_APPS_PY="${CMAKE_CURRENT_SOURCE_DIR}/tests/fake_chat_controller.py")
taos_apps_use_common(tst_messages_touch)
qt_add_resources(tst_messages_touch "tst_messages_touch_qml" PREFIX "/my.taos.messages" BASE ${CMAKE_CURRENT_SOURCE_DIR} FILES ${_abs})
add_test(NAME apps_tst_messages_touch COMMAND ${CMAKE_COMMAND} -E env XDG_RUNTIME_DIR=${CMAKE_CURRENT_BINARY_DIR}/rt_touch
         XDG_CONFIG_HOME=${CMAKE_CURRENT_BINARY_DIR}/cfg_touch
         QT_QPA_PLATFORM=offscreen $<TARGET_FILE:tst_messages_touch>)
set_tests_properties(apps_tst_messages_touch PROPERTIES TIMEOUT 300)

# The header and the text field: what it measures and at which width.
add_executable(tst_field_look tests/tst_field_look.cpp)
target_link_libraries(tst_field_look PRIVATE taos_messages_engine taosqt Qt6::Test Qt6::Quick Qt6::QuickControls2 Qt6::Qml)
target_include_directories(tst_field_look PRIVATE ${CMAKE_CURRENT_SOURCE_DIR} ${CMAKE_CURRENT_SOURCE_DIR}/../tests)
target_compile_definitions(tst_field_look PRIVATE FAKE_APPS_PY="${CMAKE_CURRENT_SOURCE_DIR}/tests/fake_chat_controller.py")
taos_apps_use_common(tst_field_look)
set(_abs)
foreach(f ${MESSAGES_QML})
  list(APPEND _abs ${CMAKE_CURRENT_SOURCE_DIR}/${f})
endforeach()
qt_add_resources(tst_field_look "tst_field_look_qml" PREFIX "/my.taos.messages" BASE ${CMAKE_CURRENT_SOURCE_DIR} FILES ${_abs})
add_test(NAME apps_tst_field_look COMMAND ${CMAKE_COMMAND} -E env XDG_RUNTIME_DIR=${CMAKE_CURRENT_BINARY_DIR}/rt_tst_field_look
         XDG_CONFIG_HOME=${CMAKE_CURRENT_BINARY_DIR}/cfg_tst_field_look
         QT_QPA_PLATFORM=offscreen QT_QUICK_BACKEND=software $<TARGET_FILE:tst_field_look>)
set_tests_properties(apps_tst_field_look PROPERTIES TIMEOUT 300)

# Messages people: search, start a chat, the state file.
add_executable(tst_people tests/tst_people.cpp)
target_link_libraries(tst_people PRIVATE taos_messages_engine taosqt Qt6::Test Qt6::Quick Qt6::Qml)
target_include_directories(tst_people PRIVATE ${CMAKE_CURRENT_SOURCE_DIR} ${CMAKE_CURRENT_SOURCE_DIR}/../tests)
target_compile_definitions(tst_people PRIVATE FAKE_APPS_PY="${CMAKE_CURRENT_SOURCE_DIR}/tests/fake_chat_controller.py")
taos_apps_use_common(tst_people)
add_test(NAME apps_tst_people COMMAND ${CMAKE_COMMAND} -E env XDG_RUNTIME_DIR=${CMAKE_CURRENT_BINARY_DIR}/rt_people
         XDG_CONFIG_HOME=${CMAKE_CURRENT_BINARY_DIR}/cfg_people
         QT_QPA_PLATFORM=offscreen QT_QUICK_BACKEND=software $<TARGET_FILE:tst_people>)
set_tests_properties(apps_tst_people PROPERTIES TIMEOUT 300)

# The menu of a row: every way to open it, what it does, what a refusal says.
add_executable(tst_row_menu tests/tst_row_menu.cpp)
target_link_libraries(tst_row_menu PRIVATE taos_messages_engine taosqt Qt6::Test Qt6::Quick Qt6::QuickControls2 Qt6::Qml)
target_include_directories(tst_row_menu PRIVATE ${CMAKE_CURRENT_SOURCE_DIR} ${CMAKE_CURRENT_SOURCE_DIR}/../tests)
target_compile_definitions(tst_row_menu PRIVATE FAKE_APPS_PY="${CMAKE_CURRENT_SOURCE_DIR}/tests/fake_chat_controller.py")
taos_apps_use_common(tst_row_menu)
qt_add_resources(tst_row_menu "tst_row_menu_qml" PREFIX "/my.taos.messages" BASE ${CMAKE_CURRENT_SOURCE_DIR} FILES ${_abs})
add_test(NAME apps_tst_row_menu COMMAND ${CMAKE_COMMAND} -E env XDG_RUNTIME_DIR=${CMAKE_CURRENT_BINARY_DIR}/rt_row_menu
         XDG_CONFIG_HOME=${CMAKE_CURRENT_BINARY_DIR}/cfg_row_menu
         QT_QPA_PLATFORM=offscreen QT_QUICK_BACKEND=software $<TARGET_FILE:tst_row_menu>)
set_tests_properties(apps_tst_row_menu PROPERTIES TIMEOUT 300)

# Message actions (S2): reactions, reply, edit, delete tombstone, pin/unpin, mark unread.
add_executable(tst_message_actions tests/tst_message_actions.cpp)
target_link_libraries(tst_message_actions PRIVATE taos_messages_engine taosqt Qt6::Test Qt6::Quick Qt6::QuickControls2 Qt6::Qml)
target_include_directories(tst_message_actions PRIVATE ${CMAKE_CURRENT_SOURCE_DIR} ${CMAKE_CURRENT_SOURCE_DIR}/../tests)
target_compile_definitions(tst_message_actions PRIVATE FAKE_APPS_PY="${CMAKE_CURRENT_SOURCE_DIR}/tests/fake_chat_controller.py")
taos_apps_use_common(tst_message_actions)
qt_add_resources(tst_message_actions "tst_message_actions_qml" PREFIX "/my.taos.messages" BASE ${CMAKE_CURRENT_SOURCE_DIR} FILES ${_abs})
add_test(NAME apps_tst_message_actions COMMAND ${CMAKE_COMMAND} -E env XDG_RUNTIME_DIR=${CMAKE_CURRENT_BINARY_DIR}/rt_message_actions
         XDG_CONFIG_HOME=${CMAKE_CURRENT_BINARY_DIR}/cfg_message_actions
         QT_QPA_PLATFORM=offscreen QT_QUICK_BACKEND=software $<TARGET_FILE:tst_message_actions>)
set_tests_properties(apps_tst_message_actions PROPERTIES TIMEOUT 300)

# Message search (S3): in-conversation search, jump-to-message, --message deep link.
add_executable(tst_message_search tests/tst_message_search.cpp)
target_link_libraries(tst_message_search PRIVATE taos_messages_engine taosqt Qt6::Test Qt6::Quick Qt6::QuickControls2 Qt6::Qml)
target_include_directories(tst_message_search PRIVATE ${CMAKE_CURRENT_SOURCE_DIR} ${CMAKE_CURRENT_SOURCE_DIR}/../tests)
target_compile_definitions(tst_message_search PRIVATE FAKE_APPS_PY="${CMAKE_CURRENT_SOURCE_DIR}/tests/fake_chat_controller.py")
taos_apps_use_common(tst_message_search)
qt_add_resources(tst_message_search "tst_message_search_qml" PREFIX "/my.taos.messages" BASE ${CMAKE_CURRENT_SOURCE_DIR} FILES ${_abs})
add_test(NAME apps_tst_message_search COMMAND ${CMAKE_COMMAND} -E env XDG_RUNTIME_DIR=${CMAKE_CURRENT_BINARY_DIR}/rt_message_search
         XDG_CONFIG_HOME=${CMAKE_CURRENT_BINARY_DIR}/cfg_message_search
         QT_QPA_PLATFORM=offscreen QT_QUICK_BACKEND=software $<TARGET_FILE:tst_message_search>)
set_tests_properties(apps_tst_message_search PROPERTIES TIMEOUT 300)

# Messages S4: receipts, model+machine subtitle, live activity elapsed seconds, More menu & Pins sheet.
add_executable(tst_message_s4 tests/tst_message_s4.cpp)
target_link_libraries(tst_message_s4 PRIVATE taos_messages_engine taosqt Qt6::Test Qt6::Quick Qt6::QuickControls2 Qt6::Qml)
target_include_directories(tst_message_s4 PRIVATE ${CMAKE_CURRENT_SOURCE_DIR} ${CMAKE_CURRENT_SOURCE_DIR}/../tests)
target_compile_definitions(tst_message_s4 PRIVATE FAKE_APPS_PY="${CMAKE_CURRENT_SOURCE_DIR}/tests/fake_chat_controller.py")
taos_apps_use_common(tst_message_s4)
qt_add_resources(tst_message_s4 "tst_message_s4_qml" PREFIX "/my.taos.messages" BASE ${CMAKE_CURRENT_SOURCE_DIR} FILES ${_abs})
add_test(NAME apps_tst_message_s4 COMMAND ${CMAKE_COMMAND} -E env XDG_RUNTIME_DIR=${CMAKE_CURRENT_BINARY_DIR}/rt_message_s4
         XDG_CONFIG_HOME=${CMAKE_CURRENT_BINARY_DIR}/cfg_message_s4
         QT_QPA_PLATFORM=offscreen QT_QUICK_BACKEND=software $<TARGET_FILE:tst_message_s4>)
set_tests_properties(apps_tst_message_s4 PROPERTIES TIMEOUT 300)
